"""Uso real do Claude Code: `claude-usage.py` lê os transcritos locais e `quotas.py` troca o contador do agent-control."""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from server.collectors import quotas

SCRIPT = str(Path(__file__).resolve().parents[2] / "deploy" / "bin" / "claude-usage.py")


def line(when, mid, inp=10, out=5, cc=100, cr=1000, model="claude-sonnet-5-5", typ="assistant"):
    return json.dumps({"type": typ, "timestamp": when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                       "message": {"id": mid, "model": model, "content": "SEGREDO-DA-CONVERSA",
                                   "usage": {"input_tokens": inp, "output_tokens": out,
                                             "cache_creation_input_tokens": cc, "cache_read_input_tokens": cr}}})


def make_tree(root, now):
    proj = root / "-data-x"
    (proj / "sess" / "subagents").mkdir(parents=True)
    (proj / "a.jsonl").write_text("\n".join([
        line(now - timedelta(seconds=5), "m1"),
        line(now - timedelta(seconds=4), "m1"),           # mesmo id (um bloco por linha): conta uma vez
        line(now - timedelta(seconds=3), "m2", 20, 10, 0, 0, model="claude-opus-5-5"),
        line(now - timedelta(seconds=2), "m3", typ="user"),
        line(now - timedelta(days=90), "old"),
        "{quebrado",
    ]) + "\n")
    (proj / "sess" / "subagents" / "b.jsonl").write_text(line(now - timedelta(seconds=1), "m4") + "\n")


def run_script(root):
    env = {"PATH": os.environ.get("PATH", ""), "CLAUDE_PROJECTS_DIR": str(root), "HOME": "/nonexistent"}
    return subprocess.run([sys.executable, "-I", SCRIPT], capture_output=True, text=True, env=env, timeout=30)


def test_script_counts_unique_requests_and_tokens(tmp_path):
    make_tree(tmp_path, datetime.now().astimezone())
    r = run_script(tmp_path)
    assert r.returncode == 0, r.stderr
    doc = json.loads(r.stdout)
    assert doc["v"] == 1 and set(doc["windows"]) == {"daily", "weekly", "monthly"}
    m = doc["windows"]["monthly"]
    assert m["requests"] == 3
    assert m["tokens_in"] == 10 + 100 + 20 + 10 + 100       # entrada + criação de cache; leitura de cache fora
    assert m["tokens_out"] == 5 + 10 + 5
    assert m["top_models"][0] == {"model": "claude-sonnet-5-5", "requests": 2}
    assert "SEGREDO" not in r.stdout
    assert doc["windows"]["daily"]["requests"] <= 3


def test_script_fails_without_directory(tmp_path):
    assert run_script(tmp_path / "nao-existe").returncode != 0


CONTROL = ("  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT\n"
           "  claude   | weekly  | tokens   |          0 |     500000 |  0%\n"
           "  claude   | weekly  | requests |          0 |       1000 |  0%\n")


def collect(conn, now, usage):
    return quotas.run(conn, now=now, sources={"quotas_agent_control": lambda: CONTROL, "quotas_rate_limiter": lambda: "",
                                              "quotas_claude": usage})


def rows(conn):
    return {(r["provider"], r["window"]): (r["used"], r["lim"]) for r in conn.execute("SELECT * FROM quotas")}


def test_collector_uses_measured_use_and_keeps_local_ceiling(conn, now, tmp_path):
    make_tree(tmp_path, datetime.now().astimezone())
    usage = run_script(tmp_path).stdout
    collect(conn, now, lambda: usage)
    got = rows(conn)
    assert got[("claude:requests", "weekly")] == (3, 1000)       # uso medido, teto do limits.conf
    assert got[("claude:tokens", "weekly")] == (240 + 20, 500000)
    assert got[("claude:requests", "monthly")][1] == quotas.NO_CEILING


def test_agent_control_kept_when_claude_snapshot_fails(conn, now):
    def boom():
        raise OSError("sem retrato")
    collect(conn, now, boom)
    assert rows(conn)[("claude:tokens", "weekly")] == (0, 500000)


def test_malformed_claude_snapshot_is_rejected():
    for bad in ("nao-json", '{"v":1}', '{"v":2,"generated_at":"x","windows":{}}'):
        try:
            quotas.parse_claude_usage(bad)
        except quotas.BadFormat:
            continue
        raise AssertionError(bad)
