"""OpenCode usage: nada de segredo, SQL restrito, formato estrito, banco hostil."""

import importlib.util
import json
import os
import re
import shutil
import stat
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from server.collectors import quotas
from tests.blue.test_opencode_usage_blue import SCRIPT, make_db, ms, msg, run_script, sample_rows


def load_script():
    spec = importlib.util.spec_from_file_location("ocusage", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def good_doc():
    w = {"requests": 1, "tokens_in": 2, "tokens_out": 3, "free_requests": 1, "paid_requests": 0, "free_limit_hits": 0,
         "last_free_limit_at": None, "retry_after_ms_max": 0, "cost_usd": 0.1, "top_models": []}
    return {"v": 1, "generated_at": "2026-12-04T00:00:00Z", "windows": {k: dict(w) for k in ("daily", "weekly", "monthly")}}


def test_output_has_no_secrets_or_content(tmp_path):
    db = tmp_path / "o.db"
    make_db(db, sample_rows())
    r = run_script(db)
    assert r.returncode == 0
    assert "SYNTH-TOKEN-123" not in r.stdout + r.stderr and "SEGREDO-DA-CONVERSA" not in r.stdout + r.stderr


def test_sql_constant_avoids_sensitive_tables_and_columns():
    q = load_script().QUERY.lower()
    for word in ("account", "credential", "content", "title", "directory", "select *"):
        assert word not in q
    assert q.count("from ") == 1 and "from session_message" in q


def test_symlinked_db_fails_without_stdout(tmp_path):
    db = tmp_path / "o.db"
    make_db(db, sample_rows())
    link = tmp_path / "link.db"
    link.symlink_to(db)
    r = run_script(link)
    assert r.returncode != 0 and r.stdout == ""


def test_missing_db_fails_without_stdout(tmp_path):
    r = run_script(tmp_path / "nao-existe.db")
    assert r.returncode != 0 and r.stdout == ""


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(extra=1),
    lambda d: d.update(v=2),
    lambda d: d["windows"]["daily"].update(requests=-1),
    lambda d: d["windows"]["daily"].update(tokens_in=10**30),
    lambda d: d["windows"]["daily"].update(extra=1),
    lambda d: d["windows"].pop("weekly"),
    lambda d: d["windows"]["daily"].update(requests=True),
    lambda d: d["windows"]["daily"].update(requests=1.5),
])
def test_bad_json_is_badformat(mutate):
    d = good_doc()
    mutate(d)
    with pytest.raises(quotas.BadFormat):
        quotas.parse_opencode_usage(json.dumps(d))


def test_not_json_is_badformat():
    with pytest.raises(quotas.BadFormat):
        quotas.parse_opencode_usage("<html>")
    rows, _ = quotas.parse_opencode_usage(json.dumps(good_doc()))
    assert ("opencode:tokens", "daily", 5, 999999999) in rows


def test_hostile_model_ids_become_outro(tmp_path):
    now = datetime.now().astimezone()
    db = tmp_path / "o.db"
    make_db(db, [(ms(now - timedelta(seconds=1)), "assistant", msg("<script>alert(1)</script>", "x" * 500))])
    r = run_script(db)
    assert r.returncode == 0
    assert "<script>" not in r.stdout
    assert json.loads(r.stdout)["windows"]["monthly"]["top_models"] == [{"provider": "outro", "model": "outro", "requests": 1}]


def test_old_snapshot_unavailable_agent_control_kept(conn, now, tmp_path, monkeypatch):
    snap = tmp_path / "host"
    snap.mkdir()
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(snap))
    (snap / "agent-control.txt").write_text(
        "  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT\n  opencode | weekly  | tokens   |         99 |       1000 |  9%\n")
    (snap / "rate-limiter.txt").write_text("")
    f = snap / "opencode-usage.json"
    f.write_text(json.dumps(good_doc()))
    old = time.time() - 3600
    os.utime(f, (old, old))
    res = quotas.run(conn, now=now, sources={})
    rows = {(r["provider"], r["window"]): (r["used"], r["lim"]) for r in conn.execute("SELECT * FROM quotas")}
    assert rows[("opencode:tokens", "weekly")] == (99, 1000)
    assert any("opencode-usage" in w for w in res.warnings)


@pytest.mark.parametrize("drop_shm", [False, True])
def test_readonly_directory_reads_or_fails_cleanly(tmp_path, drop_shm):
    import sqlite3
    src = tmp_path / "src"
    src.mkdir()
    db = src / "o.db"
    make_db(db, sample_rows())
    keep = sqlite3.connect(db)  # mantém o WAL vivo para existirem -wal e -shm
    keep.execute("PRAGMA journal_mode=WAL")
    keep.execute("INSERT INTO session_message (time_created, type, data) VALUES (?,?,?)",
                 (ms(datetime.now().astimezone()), "assistant", json.dumps(msg("opencode", "z-free"))))
    keep.commit()
    dst = tmp_path / "ro"
    dst.mkdir()
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(str(db) + suffix) and not (drop_shm and suffix == "-shm"):
            shutil.copy(str(db) + suffix, dst / ("o.db" + suffix))
    keep.close()
    dst.chmod(0o555)
    try:
        r = run_script(dst / "o.db")
    finally:
        dst.chmod(0o755)
    if r.returncode == 0:
        assert json.loads(r.stdout)["v"] == 1
    else:
        assert r.stdout == ""
