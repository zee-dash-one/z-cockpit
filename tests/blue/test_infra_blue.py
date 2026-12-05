"""Azuis da tarefa 04 (Infra): coletor infra, faixas de backup/cert/quota, /api/infra, incidentes e load."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from server import collect, derive
from server.collectors import backups, infra, iso, tls
from tests.blue.test_collectors_blue import PUBLIC_DNS, mark_run
from tests.conftest import add_link

GOOD = {"schema": 1, "sampled_at": "2026-12-02T12:00:00+00:00", "cpu_percent": 12.3, "cpu_count": 8,
        "memory": {"total": 100, "used": 40, "percent": 40.0},
        "disks": {"system": {"total": 100, "available": 30, "used": 70, "percent": 70.0}, "docker": None},
        "uptime_seconds": 3600, "services": {"jellyfin": True, "ollama": False}}


def snap(body=None, status=200):
    raw = body if isinstance(body, (bytes, bytearray)) else json.dumps(GOOD if body is None else body).encode()
    return {"infra_fetch": lambda url, timeout: (status, raw), "infra_url": "http://127.0.0.1:9087/snapshot"}


@pytest.fixture
def clock(monkeypatch, now):
    monkeypatch.setattr(derive, "_utcnow", lambda: now)
    return now


# ---- coletor infra --------------------------------------------------------------------------------

def test_infra_collector_stores_sample(conn, now):
    res = infra.run(conn, now=now, sources=snap())
    assert res.ok and res.items == 1 and not res.warnings
    r = conn.execute("SELECT * FROM infra_samples").fetchone()
    assert r["cpu_percent"] == 12.3 and r["mem_percent"] == 40.0 and r["uptime_s"] == 3600 and r["ok"] == 1
    disks = json.loads(r["disks_json"])
    assert disks["system"]["percent"] == 70.0 and disks["docker"] is None
    assert json.loads(r["services_json"]) == {"jellyfin": True, "ollama": False}


def test_infra_default_url_is_zlab_loopback(monkeypatch):
    from server.config import zlab_snapshot_url
    monkeypatch.delenv("COCKPIT_ZLAB_SNAPSHOT_URL", raising=False)
    assert zlab_snapshot_url() == "http://127.0.0.1:9087/snapshot"
    monkeypatch.setenv("COCKPIT_ZLAB_SNAPSHOT_URL", "http://localhost:1/s")
    assert infra.validate_url(zlab_snapshot_url()) == "http://127.0.0.1:1/s"


def test_infra_schema_2_warns_and_stores(conn, now):
    res = infra.run(conn, now=now, sources=snap({**GOOD, "schema": 2}))
    assert res.ok and any("schema" in w for w in res.warnings)
    assert conn.execute("SELECT cpu_percent FROM infra_samples").fetchone()[0] == 12.3


def test_infra_503_records_failed_sample(conn, now):
    res = infra.run(conn, now=now, sources=snap({"error": "metrics_unavailable"}, status=503))
    assert res.status == "unavailable" and "503" in res.error
    r = conn.execute("SELECT ok, error, cpu_percent FROM infra_samples").fetchone()
    assert r["ok"] == 0 and r["cpu_percent"] is None and "503" in r["error"]


def test_infra_registered_in_executor(conn, now):
    from server.collectors import INTERVALS
    assert INTERVALS["infra"] == 60 and INTERVALS["knowledge"] == 3600
    summary = collect.run_cycle(now, only=["infra"], sources=snap())
    assert summary["ran"] == {"infra": "ok"}


def test_infra_retention_30_days(conn, now):
    old, new = now - timedelta(days=31), now - timedelta(days=1)
    for t in (old, new):
        infra.run(conn, now=t, sources=snap())
    assert collect.apply_retention(conn, now)
    assert [r[0] for r in conn.execute("SELECT ts FROM infra_samples")] == [iso(new)]


def test_sync_accepts_new_collectors(client):
    for name in ("infra", "knowledge"):
        assert client.post("/api/sync", json={"collector": name}).status_code == 202


# ---- Verificação 1: idade do backup e validade do cert -------------------------------------------

def backup_level(conn, now, age: timedelta, ok=1):
    conn.execute("DELETE FROM backups")
    conn.execute("INSERT INTO backups (service, ts, path, size, ok) VALUES ('alpha',?,?,?,?)",
                 (iso(now - age), "alpha-20261202.db", 10, ok))
    conn.commit()
    return derive.backup_signal(conn, "alpha", now, derive.collector_states(conn, now))


@pytest.mark.parametrize("age,level", [
    (timedelta(hours=1), "green"), (timedelta(days=3) - timedelta(seconds=1), "green"),
    (timedelta(days=3), "yellow"), (timedelta(days=7), "yellow"),
    (timedelta(days=7, seconds=1), "red"), (timedelta(days=30), "red"),
])
def test_backup_age_bands_and_borders(conn, now, age, level):
    mark_run(conn, "backups", now)
    s = backup_level(conn, now, age)
    assert s["level"] == level
    assert s["value"]["age_days"] == round(age.total_seconds() / 86400, 1)


def test_backup_age_from_collector_mtime(conn, now, tmp_path):
    f = tmp_path / "alpha-20261129.db"
    f.write_bytes(b"x" * 10)
    mt = (now - timedelta(days=4)).timestamp()
    os.utime(f, (mt, mt))
    assert backups.run(conn, now=now, sources={"backup_dir": str(tmp_path)}).ok
    mark_run(conn, "backups", now)
    s = derive.backup_signal(conn, "alpha", now, derive.collector_states(conn, now))
    assert s["level"] == "yellow" and s["value"]["age_days"] == 4.0


def cert_row(conn, now, days):
    conn.execute("DELETE FROM certs")
    na = now + days
    conn.execute("INSERT INTO certs (host, ts, not_after, days_left) VALUES ('alpha.example',?,?,?)",
                 (iso(now), iso(na), int(days.total_seconds() // 86400)))
    conn.commit()


@pytest.mark.parametrize("days,level", [(30, "green"), (15, "green"), (14, "yellow"), (7, "yellow"), (6, "red"), (0, "red")])
def test_cert_days_and_bands_in_api(client, conn, clock, days, level):
    mark_run(conn, "tls", clock)
    cert_row(conn, clock, timedelta(days=days, minutes=5))
    c = client.get("/api/infra").json()["certs"][0]
    assert c["host"] == "alpha.example" and c["days_left"] == days and c["level"] == level


def test_cert_days_from_tls_collector(client, conn, pid, clock):
    add_link(conn, pid["alpha"], "https://alpha.example/")
    res = tls.run(conn, now=clock, sources={"tls_fetch": lambda h, p, ip, t: clock + timedelta(days=20, hours=1),
                                            "dns_resolve": PUBLIC_DNS})
    assert res.ok
    mark_run(conn, "tls", clock)
    c = client.get("/api/infra").json()["certs"][0]
    assert c["days_left"] == 20 and c["level"] == "green"


def test_cert_days_recomputed_with_current_time(client, conn, now, monkeypatch):
    """O days_left gravado envelhece; a visão recalcula a partir de not_after."""
    cert_row(conn, now, timedelta(days=15, minutes=1))
    later = now + timedelta(hours=2)
    monkeypatch.setattr(derive, "_utcnow", lambda: later)
    mark_run(conn, "tls", later)
    c = client.get("/api/infra").json()["certs"][0]
    assert c["days_left"] == 14 and c["level"] == "yellow"


def test_api_backups_by_service(client, conn, clock):
    mark_run(conn, "backups", clock)
    for svc, age in (("alpha", timedelta(days=1)), ("beta", timedelta(days=5)), ("gamma", timedelta(days=9))):
        conn.execute("INSERT INTO backups (service, ts, path, size, ok) VALUES (?,?,?,?,1)", (svc, iso(clock - age), svc, 1))
    conn.commit()
    got = {b["service"]: b["level"] for b in client.get("/api/infra").json()["backups"]}
    assert got == {"alpha": "green", "beta": "yellow", "gamma": "red"}


# ---- Verificação 2: quota amarela a partir de 70% (régua única, padrão 70/90) ---------------------

@pytest.mark.parametrize("used,level", [(50, "green"), (69, "green"), (70, "yellow"), (90, "yellow"), (91, "red"), (150, "red")])
def test_quota_from_70_is_yellow(client, conn, clock, used, level):
    mark_run(conn, "quotas", clock)
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('codex:tokens','monthly',?,?,100)",
                 (iso(clock), used))
    conn.commit()
    q = client.get("/api/infra").json()["quotas"][0]
    assert q["provider"] == "codex:tokens" and q["pct"] == used and q["level"] == level


def test_quota_latest_value_per_provider_and_window(client, conn, clock):
    mark_run(conn, "quotas", clock)
    for ts, used in ((clock - timedelta(hours=2), 95), (clock, 10)):
        conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('g:requests','daily',?,?,100)",
                     (iso(ts), used))
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('g:requests','weekly',?,85,100)", (iso(clock),))
    conn.commit()
    q = {x["window"]: x for x in client.get("/api/infra").json()["quotas"]}
    assert q["daily"]["pct"] == 10 and q["daily"]["level"] == "green" and q["weekly"]["level"] == "yellow"


def test_quota_without_limit_is_unknown(client, conn, clock):
    mark_run(conn, "quotas", clock)
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('x:y','daily',?,5,0)", (iso(clock),))
    conn.commit()
    assert client.get("/api/infra").json()["quotas"][0]["level"] == "unknown"


# ---- /api/infra com snapshot bom ------------------------------------------------------------------

def test_api_infra_with_good_snapshot(client, conn, pid, clock):
    infra.run(conn, now=clock - timedelta(seconds=30), sources=snap())
    mark_run(conn, "infra", clock - timedelta(seconds=30))
    conn.execute("INSERT INTO deploys (project_id, ts, ref, source, ok, note) VALUES (?,?,?,?,1,'ok')",
                 (pid["alpha"], iso(clock), "abc123", "manual"))
    conn.commit()
    mark_run(conn, "docker", clock)
    conn.execute("UPDATE collector_runs SET detail = ? WHERE collector = 'docker'",
                 (json.dumps({"total": 3, "running": 2, "down": ["db"]}),))
    conn.commit()
    body = client.get("/api/infra").json()
    h = body["host"]
    assert h["state"] == "ok" and h["cpu_percent"] == 12.3 and h["mem_percent"] == 40.0
    assert h["age_s"] == 30 and h["stale"] is False and h["disks"]["system"]["percent"] == 70.0
    assert body["services"]["down"] == ["ollama"] and body["services"]["items"]["jellyfin"] is True
    assert body["docker"]["running"] == 2 and body["docker"]["down"] == ["db"]
    assert body["deploys"][0]["project"] == "alpha" and body["deploys"][0]["ok"] is True
    for k in ("free_tiers", "dns", "terminal_web"):
        assert body[k] == {"state": "não monitorado"}
    # cofre agora tem coletor (fase 3 do zvault): sem execução ainda, é "sem dado", nunca verde
    assert body["cofre"]["state"] == "unknown" and body["cofre"]["level"] == "unknown"
    assert body["cofre"]["counts"]["total"] == 0


def test_api_infra_marks_old_sample_stale(client, conn, clock):
    infra.run(conn, now=clock - timedelta(minutes=10), sources=snap())
    mark_run(conn, "infra", clock - timedelta(minutes=10))
    h = client.get("/api/infra").json()["host"]
    assert h["stale"] is True and h["state"] == "stale" and h["age_s"] == 600


def test_api_infra_empty_database(client, clock):
    body = client.get("/api/infra").json()
    assert body["host"]["state"] == "sem dado" and body["backups"] == [] and body["certs"] == []
    assert body["services"]["state"] == "sem dado" and body["docker"]["state"] == "sem dado"


def test_api_infra_failed_sample_is_unavailable(client, conn, clock):
    infra.run(conn, now=clock, sources=snap({"error": "metrics_unavailable"}, status=503))
    h = client.get("/api/infra").json()["host"]
    assert h["state"] == "indisponível" and "503" in h["error"] and "cpu_percent" not in h


# ---- Verificação 4: incidente aberto entra no load e sai ao resolver ----------------------------

def test_open_incident_enters_load_and_leaves_on_resolve(client, conn, pid):
    before = client.get("/api/today").json()["load"]
    r = client.post("/api/events", json={"kind": "incident", "severity": "critical", "body": "disco cheio",
                                        "project": "alpha"})
    assert r.status_code == 201 and r.json()["resolved_at"] is None and r.json()["project"] == "alpha"
    eid = r.json()["id"]
    mid = client.get("/api/today").json()["load"]
    assert mid["parts"]["incidentes"] == before["parts"]["incidentes"] + 1
    assert mid["total"] == before["total"] + 1 and mid["value"] == mid["total"]
    assert [e["id"] for e in client.get("/api/events", params={"open": 1}).json()["events"]] == [eid]
    res = client.post(f"/api/events/{eid}/resolve")
    assert res.status_code == 200 and res.json()["resolved_at"]
    after = client.get("/api/today").json()["load"]
    assert after == before
    assert client.get("/api/events", params={"open": 1}).json()["events"] == []
    assert len(client.get("/api/events").json()["events"]) == 1


def test_load_shape_in_today(client, conn, pid):
    ld = client.get("/api/today").json()["load"]
    assert set(ld["parts"]) == {"ativos", "aprovacoes", "incidentes", "sem_proxima_acao"}
    assert ld["parts"] == {"ativos": 2, "aprovacoes": 0, "incidentes": 0, "sem_proxima_acao": 1}
    assert ld["total"] == 3 == ld["value"]
    # campos antigos continuam
    assert ld["active"] == 2 and ld["pending_approvals"] == 0 and ld["open_incidents"] == 0 and ld["active_without_next"] == 1


def test_non_incident_events_do_not_count_in_load(client, conn):
    for kind in ("note", "decision", "alert"):
        assert client.post("/api/events", json={"kind": kind, "body": "x"}).status_code == 201
    assert client.get("/api/today").json()["load"]["parts"]["incidentes"] == 0


def test_events_filters(client, conn, pid):
    client.post("/api/events", json={"kind": "note", "body": "n", "project": "beta"})
    client.post("/api/events", json={"kind": "incident", "body": "i", "project": "alpha"})
    assert len(client.get("/api/events", params={"project": "beta"}).json()["events"]) == 1
    assert len(client.get("/api/events", params={"kind": "incident"}).json()["events"]) == 1
    assert client.get("/api/events", params={"project": "nao-existe"}).status_code == 404


def test_events_write_blocked_in_readonly(client, monkeypatch):
    monkeypatch.setenv("COCKPIT_READONLY", "1")
    assert client.post("/api/events", json={"kind": "note", "body": "x"}).status_code == 403
    assert client.post("/api/events/1/resolve").status_code == 403
    assert client.get("/api/events").status_code == 200


def test_requested_job_counts_as_approval_in_load(client, conn, pid):
    conn.execute("INSERT INTO jobs (kind, summary, payload_json, state, requested_by) "
                 "VALUES ('backup','b','{}','requested','x')")
    conn.execute("INSERT INTO jobs (kind, summary, payload_json, state, requested_by) "
                 "VALUES ('backup','b','{}','approved','x')")
    conn.commit()
    ld = client.get("/api/today").json()["load"]
    assert ld["parts"]["aprovacoes"] == 1 and ld["total"] == 4
