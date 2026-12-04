"""Coletor de uso do OpenCode: script `opencode-usage.py` contra banco sintético e a fonte em `quotas.py`."""

import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from server.collectors import quotas

SCRIPT = str(Path(__file__).resolve().parents[2] / "deploy" / "bin" / "opencode-usage.py")


def make_db(path, rows):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE session_message (id INTEGER PRIMARY KEY, time_created INTEGER, type TEXT, data TEXT)")
    c.execute("CREATE TABLE account (id TEXT, access_token TEXT, refresh_token TEXT)")
    c.execute("CREATE TABLE credential (id TEXT, value TEXT)")
    c.execute("INSERT INTO account VALUES ('a','SYNTH-TOKEN-123','SYNTH-TOKEN-123')")
    c.execute("INSERT INTO credential VALUES ('c','SYNTH-TOKEN-123')")
    for ts_ms, typ, data in rows:
        c.execute("INSERT INTO session_message (time_created, type, data) VALUES (?,?,?)", (ts_ms, typ, json.dumps(data)))
    c.commit()
    c.close()


def msg(provider, model, tin=10, tout=5, reasoning=0, cost=0.0, err=None, retry=None, text="SEGREDO-DA-CONVERSA"):
    d = {"model": {"providerID": provider, "id": model}, "tokens": {"input": tin, "output": tout, "reasoning": reasoning},
         "cost": cost, "content": text}
    if err:
        d["error"] = {"type": err, "retryAfterMs": retry}
    return d


def ms(dt):
    return int(dt.timestamp() * 1000)


def run_script(db, env_extra=None):
    env = {"PATH": os.environ.get("PATH", ""), "OPENCODE_DB": str(db), "HOME": "/nonexistent"}
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-I", SCRIPT], capture_output=True, text=True, env=env, timeout=30)


def sample_rows():
    now = datetime.now().astimezone()
    return [
        (ms(now - timedelta(seconds=5)), "assistant", msg("opencode", "big-free", 100, 50, 10, 0.5)),
        (ms(now - timedelta(seconds=4)), "assistant", msg("opencode", "big-free", 1, 1, 0, 0, err="provider.free-limit", retry=7000)),
        (ms(now - timedelta(seconds=3)), "assistant", msg("anthropic", "claude-x", 20, 10, 0, 1.234)),
        (ms(now - timedelta(seconds=2)), "user", msg("anthropic", "claude-x", 999, 999)),
        (ms(now - timedelta(days=60)), "assistant", msg("anthropic", "claude-x", 999, 999)),
    ]


def test_script_aggregates_windows(tmp_path):
    db = tmp_path / "o.db"
    make_db(db, sample_rows())
    r = run_script(db)
    assert r.returncode == 0, r.stderr
    doc = json.loads(r.stdout)
    assert doc["v"] == 1 and set(doc["windows"]) == {"daily", "weekly", "monthly"}
    m = doc["windows"]["monthly"]
    assert m["requests"] == 3 and m["free_requests"] == 2 and m["paid_requests"] == 1
    assert m["tokens_in"] == 121 and m["tokens_out"] == 71
    assert m["free_limit_hits"] == 1 and m["retry_after_ms_max"] == 7000 and m["last_free_limit_at"].endswith("Z")
    assert m["cost_usd"] == 1.73
    assert m["top_models"][0] == {"provider": "opencode", "model": "big-free", "requests": 2}
    assert doc["windows"]["weekly"]["requests"] >= 0


def test_old_messages_excluded_from_daily(tmp_path):
    now = datetime.now().astimezone()
    db = tmp_path / "o.db"
    make_db(db, [(ms(now - timedelta(days=3)), "assistant", msg("opencode", "a-free"))])
    doc = json.loads(run_script(db).stdout)
    assert doc["windows"]["daily"]["requests"] == 0


def test_collector_writes_rows_and_discards_agent_control(conn, now, tmp_path):
    db = tmp_path / "o.db"
    make_db(db, sample_rows())
    usage = run_script(db).stdout
    control = ("  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT\n"
               "  opencode | weekly  | tokens   |         99 |       1000 |  9%\n"
               "  codex    | weekly  | tokens   |         50 |       1000 |  5%\n")
    res = quotas.run(conn, now=now, sources={"quotas_agent_control": lambda: control,
                                             "quotas_rate_limiter": lambda: "", "quotas_opencode": lambda: usage})
    rows = {(r["provider"], r["window"]): (r["used"], r["lim"]) for r in conn.execute("SELECT * FROM quotas")}
    assert rows[("opencode:requests", "monthly")] == (3, 999999999)
    assert rows[("opencode:tokens", "monthly")] == (192, 999999999)
    assert rows[("opencode:free_hits", "daily")][1] == 999999999
    assert ("codex:tokens", "weekly") in rows
    assert rows[("opencode:tokens", "weekly")][1] == 999999999  # não é a linha do agent-control
    assert res.status != "unavailable"


def test_agent_control_kept_when_opencode_fails(conn, now):
    control = "  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT\n  opencode | weekly  | tokens   |         99 |       1000 |  9%\n"

    def boom():
        raise OSError("sem retrato")
    quotas.run(conn, now=now, sources={"quotas_agent_control": lambda: control, "quotas_rate_limiter": lambda: "",
                                       "quotas_opencode": boom})
    rows = {(r["provider"], r["window"]): (r["used"], r["lim"]) for r in conn.execute("SELECT * FROM quotas")}
    assert rows[("opencode:tokens", "weekly")] == (99, 1000)
