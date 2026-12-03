"""Retrato do host (docker ps e cotas gravados por unidade root) e filtro de tipos do runner."""

import os
import time

import pytest

from server import runner
from server.collectors import docker, quotas
from server.collectors._util import read_snapshot

CONTROL = """=== Status de Cotas ===
  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT
  codex    | monthly | tokens   |     357846 |    1000000 |  35%
"""
RATE = """=== Rate Limits ===
  codex    | requests | 1m:    1/   5 | 30m:    7/ 100
"""


@pytest.fixture
def snap(tmp_path, monkeypatch):
    d = tmp_path / "host"
    d.mkdir()
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(d))
    return d


def test_quotas_read_from_snapshot(conn, now, snap):
    (snap / "agent-control.txt").write_text(CONTROL)
    (snap / "rate-limiter.txt").write_text(RATE)
    res = quotas.run(conn, now=now, sources={})
    assert res.status != "unavailable" and res.items == 3


def test_old_snapshot_is_unavailable_never_green(conn, now, snap):
    for name, text in (("agent-control.txt", CONTROL), ("rate-limiter.txt", RATE)):
        f = snap / name
        f.write_text(text)
        old = time.time() - 3600
        os.utime(f, (old, old))
    res = quotas.run(conn, now=now, sources={})
    assert res.status == "unavailable"


def test_missing_snapshot_is_unavailable(conn, now, snap):
    assert quotas.run(conn, now=now, sources={}).status == "unavailable"
    assert docker.run(conn, now=now, sources={"docker_map": {}}).status == "unavailable"


def test_symlinked_snapshot_refused(tmp_path, snap):
    target = tmp_path / "secret"
    target.write_text("x")
    (snap / "docker-ps.jsonl").symlink_to(target)
    with pytest.raises(OSError):
        read_snapshot(str(snap / "docker-ps.jsonl"))


def test_huge_snapshot_refused(snap):
    f = snap / "docker-ps.jsonl"
    f.write_bytes(b"a" * 300_000)
    with pytest.raises(OSError):
        read_snapshot(str(f))


def test_docker_reads_snapshot(conn, now, snap):
    (snap / "docker-ps.jsonl").write_text('{"Names":"z-app","State":"running","Status":"Up 2 hours"}\n')
    res = docker.run(conn, now=now, sources={"docker_map": {}})
    assert res.status != "unavailable"


def _job(conn, kind, payload):
    return conn.execute(
        "INSERT INTO jobs (kind, summary, payload_json, requested_by, state, approved_by, approved_at) "
        "VALUES (?, 't', ?, 'hil', 'approved', 'hil', datetime('now'))", (kind, payload)).lastrowid


def test_claim_respects_kinds(conn):
    b = _job(conn, "backup", '{"target":"x"}')
    a = _job(conn, "run_agent", '{"agent":"codex","tier":"light","prompt":"oi"}')
    conn.commit()
    row = runner.claim(conn, ["run_agent"])
    assert row["id"] == a
    assert runner.claim(conn, ["run_agent"]) is None
    assert runner.claim(conn)["id"] == b


def test_runner_rejects_unknown_kind():
    assert runner.main(["--once", "--kinds", "rm -rf"]) == 2
