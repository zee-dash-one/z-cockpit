"""Azuis: régua única de faixas (padrões de fábrica, PUT, DELETE, evento, bordas)."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from server import derive, thresholds
from server.collectors import iso
from tests.blue.test_collectors_blue import mark_run
from tests.conftest import add_access, add_link

URL = "/api/settings/thresholds"


@pytest.fixture
def clock(monkeypatch, now):
    monkeypatch.setattr(derive, "_utcnow", lambda: now)
    return now


def put(client, body, **kw):
    return client.put(URL, json=body, **kw)


def rag(conn, slug, now):
    p = conn.execute("SELECT * FROM projects WHERE slug = ?", (slug,)).fetchone()
    return derive.derive_project(conn, p, now)


def seed_quota(conn, now, used, lim=100):
    mark_run(conn, "quotas", now)
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('codex:tokens','monthly',?,?,?)",
                 (iso(now), used, lim))
    conn.commit()


def seed_commit(conn, pid, now, days):
    mark_run(conn, "git", now)
    add_access(conn, pid["alpha"], "/x")
    conn.execute("INSERT INTO git_state (project_id, ts, ok, last_commit_at) VALUES (?,?,1,?)",
                 (pid["alpha"], iso(now), iso(now - timedelta(days=days))))
    conn.commit()


def seed_cert(conn, pid, now, days):
    mark_run(conn, "tls", now)
    add_link(conn, pid["alpha"], "https://alpha.example/")
    conn.execute("INSERT INTO certs (host, ts, not_after, days_left) VALUES ('alpha.example',?,?,?)",
                 (iso(now), iso(now + timedelta(days=days, minutes=1)), days))
    conn.commit()


def signal(conn, now, axis, name):
    return rag(conn, "alpha", now)[axis]["signals"][name]


# ---- padrões de fábrica ------------------------------------------------------------------------

def test_get_shape_and_factory_defaults(client):
    body = client.get(URL).json()
    assert set(body) == {"effective", "defaults", "overrides", "units"}
    assert body["overrides"] == {} and body["effective"] == body["defaults"]
    d = body["defaults"]
    assert d["quota"] == {"enabled": True, "warn_pct": 70, "danger_pct": 90}
    assert (d["commit"]["warn_days"], d["commit"]["danger_days"]) == (7, 14)
    assert (d["backup"]["warn_days"], d["backup"]["danger_days"]) == (3, 7)
    assert (d["cert"]["warn_days_left"], d["cert"]["danger_days_left"]) == (14, 7)
    assert (d["uptime"]["warn_failures"], d["uptime"]["danger_failures"]) == (1, 3)
    assert d["deploy"]["warn_days_without"] == 7
    assert (d["database"]["warn_budget_pct"], d["database"]["danger_budget_pct"]) == (80, 100)
    assert (d["secrets_rotation"]["warn_pct"], d["secrets_rotation"]["danger_pct"]) == (80, 100)
    assert all(v["enabled"] is True for v in d.values())
    assert body["units"]["quota"]["warn_pct"] == "%" and body["units"]["cert"]["warn_days_left"] == "dias"


@pytest.mark.parametrize("used,level", [(69, "green"), (70, "yellow"), (90, "yellow"), (91, "red")])
def test_default_quota_edges_in_rag_match_old_behaviour(conn, pid, clock, used, level):
    seed_quota(conn, clock, used)
    assert signal(conn, clock, "operation", "quota")["level"] == level


@pytest.mark.parametrize("days,level", [(6, "green"), (7, "yellow"), (14, "yellow"), (15, "red")])
def test_default_commit_edges(conn, pid, clock, days, level):
    seed_commit(conn, pid, clock, days)
    assert signal(conn, clock, "momentum", "commit")["level"] == level


@pytest.mark.parametrize("days,level", [(15, "green"), (14, "yellow"), (7, "yellow"), (6, "red"), (-1, "red")])
def test_default_cert_edges(conn, pid, clock, days, level):
    seed_cert(conn, pid, clock, days)
    assert signal(conn, clock, "operation", "cert")["level"] == level


# ---- PUT muda RAG e Infra juntos ---------------------------------------------------------------

def test_put_quota_changes_rag_and_infra_together(client, conn, pid, clock):
    seed_quota(conn, clock, 55)
    assert signal(conn, clock, "operation", "quota")["level"] == "green"
    assert client.get("/api/infra").json()["quotas"][0]["level"] == "green"
    r = put(client, {"quota": {"warn_pct": 50, "danger_pct": 60}})
    assert r.status_code == 200
    assert r.json()["effective"]["quota"] == {"enabled": True, "warn_pct": 50, "danger_pct": 60}
    assert r.json()["overrides"] == {"quota": {"warn_pct": 50, "danger_pct": 60}}
    rg = signal(conn, clock, "operation", "quota")
    assert rg["level"] == "yellow" and "aviso a partir de 50%" in rg["reason"]
    q = client.get("/api/infra").json()["quotas"][0]
    assert q["level"] == "yellow" and "aviso a partir de 50%" in q["reason"]
    seed_quota(conn, clock, 61)
    assert signal(conn, clock, "operation", "quota")["level"] == "red"
    assert client.get("/api/infra").json()["quotas"][0]["level"] == "red"


def test_reason_names_the_band_used(conn, pid, clock):
    seed_quota(conn, clock, 92)
    assert "92% do limite (perigo acima de 90%)" in signal(conn, clock, "operation", "quota")["reason"]


def test_put_is_partial_and_merges(client):
    put(client, {"quota": {"warn_pct": 50}})
    r = put(client, {"commit": {"warn_days": 3, "danger_days": 5}})
    assert r.json()["overrides"] == {"quota": {"warn_pct": 50}, "commit": {"warn_days": 3, "danger_days": 5}}
    r = put(client, {"quota": {"warn_pct": 70}})          # voltou ao padrão: sai dos overrides
    assert "quota" not in r.json()["overrides"] and "commit" in r.json()["overrides"]


def test_put_validates_against_existing_overrides(client):
    assert put(client, {"quota": {"warn_pct": 30, "danger_pct": 60}}).status_code == 200
    r = put(client, {"quota": {"warn_pct": 65}})          # 65 >= 60 salvo
    assert r.status_code == 422


def test_commit_3_5_changes_signal(client, conn, pid, clock):
    seed_commit(conn, pid, clock, 4)
    assert signal(conn, clock, "momentum", "commit")["level"] == "green"
    put(client, {"commit": {"warn_days": 3, "danger_days": 5}})
    s = signal(conn, clock, "momentum", "commit")
    assert s["level"] == "yellow" and "aviso a partir de 3 dias" in s["reason"]
    conn.execute("UPDATE git_state SET last_commit_at = ?", (iso(clock - timedelta(days=6)),))
    conn.commit()
    assert signal(conn, clock, "momentum", "commit")["level"] == "red"


def test_cert_inverted(client, conn, pid, clock):
    seed_cert(conn, pid, clock, 20)
    assert signal(conn, clock, "operation", "cert")["level"] == "green"
    put(client, {"cert": {"warn_days_left": 30, "danger_days_left": 15}})
    assert signal(conn, clock, "operation", "cert")["level"] == "yellow"      # 20 dias: abaixo do aviso
    put(client, {"cert": {"warn_days_left": 30, "danger_days_left": 25}})
    s = signal(conn, clock, "operation", "cert")
    assert s["level"] == "red" and "perigo abaixo de 25 dias" in s["reason"]
    infra = client.get("/api/infra").json()["certs"][0]
    assert infra["level"] == "red"


def test_cert_exact_edges_with_custom_band(client, conn, pid, clock):
    put(client, {"cert": {"warn_days_left": 30, "danger_days_left": 10}})
    for days, level in ((31, "green"), (30, "yellow"), (10, "yellow"), (9, "red")):
        conn.execute("DELETE FROM certs")
        conn.commit()
        seed_cert(conn, pid, clock, days)
        assert signal(conn, clock, "operation", "cert")["level"] == level, days


def test_uptime_custom_failures(client, conn, pid, clock):
    lid = add_link(conn, pid["alpha"], "https://alpha.example/")
    mark_run(conn, "http", clock)
    for ok in (0, 0):
        conn.execute("INSERT INTO checks (project_id, link_id, ts, ok) VALUES (?,?,?,?)", (pid["alpha"], lid, iso(clock), ok))
    conn.commit()
    assert signal(conn, clock, "operation", "uptime")["level"] == "yellow"
    put(client, {"uptime": {"warn_failures": 1, "danger_failures": 2}})
    assert signal(conn, clock, "operation", "uptime")["level"] == "red"
    put(client, {"uptime": {"warn_failures": 3, "danger_failures": 4}})
    assert signal(conn, clock, "operation", "uptime")["level"] == "green"


def test_deploy_threshold(client, conn, pid, clock):
    conn.execute("INSERT INTO deploys (project_id, ts, ok) VALUES (?,?,1)", (pid["alpha"], iso(clock - timedelta(days=10))))
    conn.commit()
    assert signal(conn, clock, "operation", "deploy")["level"] == "yellow"
    put(client, {"deploy": {"warn_days_without": 30}})
    assert signal(conn, clock, "operation", "deploy")["level"] == "green"


def test_backup_threshold_shared_with_infra(client, conn, pid, clock):
    mark_run(conn, "backups", clock)
    conn.execute("INSERT INTO backups (service, ts, path, size, ok) VALUES ('alpha',?,?,?,1)",
                 (iso(clock - timedelta(days=2)), "a.db", 1))
    conn.commit()
    assert client.get("/api/infra").json()["backups"][0]["level"] == "green"
    put(client, {"backup": {"warn_days": 1, "danger_days": 2}})
    assert client.get("/api/infra").json()["backups"][0]["level"] == "yellow"
    assert signal(conn, clock, "operation", "backup")["level"] == "yellow"


# ---- liga e desliga ----------------------------------------------------------------------------

def test_disabled_signal_leaves_rag_and_says_desligado(client, conn, pid, clock):
    seed_commit(conn, pid, clock, 30)
    r = rag(conn, "alpha", clock)
    assert r["level"] == "red" and "commit" in r["momentum"]["signals"]
    assert put(client, {"commit": {"enabled": False}}).status_code == 200
    r = rag(conn, "alpha", clock)
    assert "commit" not in r["momentum"]["signals"] and "desligado: commit" in r["reason"]
    assert r["disabled"] == ["commit"] and r["level"] == "green"


def test_disabled_quota_and_infra_rows(client, conn, pid, clock):
    seed_quota(conn, clock, 99)
    assert rag(conn, "alpha", clock)["level"] == "red"
    put(client, {"quota": {"enabled": False}})
    r = rag(conn, "alpha", clock)
    assert "quota" not in r["operation"]["signals"] and "desligado: quota" in r["reason"] and r["level"] != "red"
    q = client.get("/api/infra").json()["quotas"][0]
    assert q["level"] == "unknown" and q["reason"] == "desligado"


def test_disabled_cert_in_infra(client, conn, pid, clock):
    seed_cert(conn, pid, clock, 2)
    put(client, {"cert": {"enabled": False}})
    c = client.get("/api/infra").json()["certs"][0]
    assert c["level"] == "unknown" and c["reason"] == "desligado"


# ---- DELETE e evento ---------------------------------------------------------------------------

def test_delete_returns_to_factory(client, conn, pid, clock):
    seed_quota(conn, clock, 55)
    put(client, {"quota": {"warn_pct": 50, "danger_pct": 60}})
    assert signal(conn, clock, "operation", "quota")["level"] == "yellow"
    r = client.delete(URL)
    assert r.status_code == 200 and r.json()["overrides"] == {} and r.json()["effective"] == r.json()["defaults"]
    assert signal(conn, clock, "operation", "quota")["level"] == "green"
    assert conn.execute("SELECT COUNT(*) FROM ui_settings WHERE key = 'signal_thresholds'").fetchone()[0] == 0


def test_only_differences_are_stored(client, conn):
    put(client, {"quota": {"warn_pct": 50, "danger_pct": 90}, "commit": {"warn_days": 7}})
    raw = json.loads(conn.execute("SELECT value_json FROM ui_settings WHERE key = 'signal_thresholds'").fetchone()[0])
    assert raw == {"quota": {"warn_pct": 50}}


def test_event_recorded_with_actor_before_and_after(client, conn):
    put(client, {"quota": {"warn_pct": 50, "danger_pct": 60}}, headers={"X-Actor": "hil"})
    row = conn.execute("SELECT kind, severity, body, project_id FROM events ORDER BY id DESC").fetchone()
    assert row["kind"] == "note" and row["project_id"] is None
    assert "hil" in row["body"] and "quota.warn_pct: 70 -> 50" in row["body"] and "quota.danger_pct: 90 -> 60" in row["body"]
    client.delete(URL)
    row = conn.execute("SELECT body FROM events ORDER BY id DESC").fetchone()
    assert "restauradas" in row["body"] and "quota.warn_pct: 50 -> 70" in row["body"]


def test_noop_put_writes_no_event(client, conn):
    put(client, {"quota": {"warn_pct": 70}})
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0


def test_units_field_accepted_when_equal(client):
    assert put(client, {"quota": {"unit": "%", "warn_pct": 60}}).status_code == 200


def test_effective_read_is_per_request_no_global_cache(client, conn):
    put(client, {"quota": {"warn_pct": 50}})
    assert thresholds.load(conn).quota.warn_pct == 50
    client.delete(URL)
    assert thresholds.load(conn).quota.warn_pct == 70
