"""Azuis da tarefa 40 (fase 2): permissão de execução por agente (`agent_run_grants`)."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from server import jobs_core as jc
from server import runner
from server.collectors import iso
from server.db import migrate
from tests.authkit import add_user, local_mode, session_headers  # noqa: F401  (local_mode é fixture)

HIL = {"X-Actor": "hil"}
FREE = {"auto_run": True, "tiers": None, "repos": None, "daily_limit": None, "expires_at": None}


def _script(path, body: str):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    base = tmp_path / "repos"
    (base / "alpha").mkdir(parents=True)
    runlog = tmp_path / "runs.log"
    monkeypatch.setenv("COCKPIT_REPOS_BASE", str(base))
    monkeypatch.setenv("COCKPIT_AGENT_FALLBACK", str(_script(tmp_path / "fb.sh", f"pwd -P >> {runlog}\necho ok\n")))
    return {"base": base, "runlog": runlog}


@pytest.fixture
def hil(client, conn, local_mode):
    add_user(conn)
    return session_headers(client)


def grant(conn, agent="codex", **kw):
    vals = {"auto_run": 1, "tiers": None, "repos": None, "daily_limit": None, "expires_at": None,
            "allow_sensitive": 0, **kw}
    cur = conn.execute(
        "INSERT INTO agent_run_grants (agent, auto_run, tiers_json, repos_json, daily_limit, expires_at, "
        "allow_sensitive, granted_by, granted_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'hil', ?)",
        (agent, vals["auto_run"], None if vals["tiers"] is None else json.dumps(vals["tiers"]),
         None if vals["repos"] is None else json.dumps(vals["repos"]), vals["daily_limit"], vals["expires_at"],
         vals["allow_sensitive"], iso(jc.utcnow())))
    conn.commit()
    return cur.lastrowid


def make_task(client, **extra):
    data = {"scope": "projeto", "project": "alpha", "title": "Corrigir o login"}
    data.update(extra)
    r = client.post("/api/tasks", json=data, headers=HIL)
    assert r.status_code == 201, r.text
    return r.json()


def dispatch(client, task_id, agent="codex", tier="light"):
    r = client.post(f"/api/tasks/{task_id}/dispatch", json={"agent": agent, "tier": tier}, headers=HIL)
    assert r.status_code == 201, r.text
    return r.json()


# ------------------------------------------------------------------ schema

def test_migrate_is_idempotent(conn):
    gid = grant(conn)
    migrate()
    migrate()
    assert conn.execute("SELECT agent FROM agent_run_grants WHERE id = ?", (gid,)).fetchone()["agent"] == "codex"
    cols = {r[1] for r in conn.execute("PRAGMA table_info(agent_grants)")}
    assert {"scope", "actions"} <= cols          # a tabela antiga de concessões continua intacta


def test_one_active_grant_per_agent(conn):
    import sqlite3
    grant(conn)
    with pytest.raises(sqlite3.IntegrityError):
        grant(conn)


# ------------------------------------------------------------------ avaliação no despacho

def test_free_grant_preapproves_and_audits(client, conn, env):
    gid = grant(conn)
    t = make_task(client)
    out = dispatch(client, t["id"])
    job = out["job"]
    assert job["state"] == "approved" and job["approved_by"] == "permissão:codex" and job["approved_at"]
    assert out["approval"] == {"approved": True, "approved_by": "permissão:codex", "grant_id": gid,
                               "reason": "dentro da permissão"}
    ev = conn.execute("SELECT body FROM events WHERE body LIKE ?", (f"job #{job['id']} %",)).fetchone()["body"]
    assert f"permissão #{gid} de codex" in ev and "aprovado" in ev
    tev = json.loads(conn.execute("SELECT detail_json FROM task_events WHERE task_id = ? ORDER BY id DESC",
                                  (t["id"],)).fetchone()[0])
    assert tev["approved_by"] == "permissão:codex" and tev["grant_id"] == gid
    assert runner.run_once(kinds=["run_agent"]) == [{"id": job["id"], "state": "done", "exit_code": 0}]


def test_without_grant_reason_is_reported(client, conn, env):
    out = dispatch(client, make_task(client)["id"])
    assert out["job"]["state"] == "requested"
    assert out["approval"]["approved"] is False and out["approval"]["reason"] == "sem permissão vigente"


def test_limits_inside_preapprove(client, conn, env):
    grant(conn, tiers=["light", "heavy"], repos=["alpha"], daily_limit=5,
          expires_at=iso(jc.utcnow() + timedelta(days=1)))
    assert dispatch(client, make_task(client)["id"], tier="heavy")["job"]["state"] == "approved"


def test_server_task_with_free_repos(client, conn, env):
    grant(conn)
    out = dispatch(client, make_task(client, scope="servidor", project=None)["id"])
    assert out["job"]["state"] == "approved"


def test_sensitive_allowed_when_hil_opts_in(client, conn, env):
    grant(conn, allow_sensitive=1)
    assert dispatch(client, make_task(client, title="Fazer deploy")["id"])["job"]["state"] == "approved"


def test_daily_limit_counts_per_utc_day(client, conn, env, monkeypatch):
    t0 = jc.utcnow().replace(hour=23, minute=59, second=0, microsecond=0)
    monkeypatch.setattr(jc, "utcnow", lambda: t0)
    grant(conn, daily_limit=1)
    assert dispatch(client, make_task(client)["id"])["job"]["state"] == "approved"
    assert dispatch(client, make_task(client)["id"])["job"]["state"] == "requested"
    monkeypatch.setattr(jc, "utcnow", lambda: t0 + timedelta(minutes=2))
    assert dispatch(client, make_task(client)["id"])["job"]["state"] == "approved"


# ------------------------------------------------------------------ rotas

def test_get_default_is_no_auto_run(client, conn):
    r = client.get("/api/agents/codex/run-grant")
    assert r.status_code == 200
    assert r.json()["grant"] is None and r.json()["history"] == [] and r.json()["used_today"] == 0


def test_put_get_delete_cycle(client, conn, env, hil):
    body = {"auto_run": True, "tiers": ["heavy", "light", "light"], "repos": ["alpha", "beta", "alpha"],
            "daily_limit": 3, "expires_at": "2099-01-01T03:00:00-03:00", "allow_sensitive": False}
    r = client.put("/api/agents/codex/run-grant", json=body, headers=hil)
    assert r.status_code == 200, r.text
    g = r.json()["grant"]
    assert g["tiers"] == ["light", "heavy"] and g["repos"] == ["alpha", "beta"]
    assert g["daily_limit"] == 3 and g["expires_at"] == "2099-01-01T06:00:00Z" and g["granted_by"] == "hil"
    first = g["id"]
    # trocar = revoga a anterior e grava outra (histórico)
    r = client.put("/api/agents/codex/run-grant", json=FREE, headers=hil)
    assert r.status_code == 200
    assert r.json()["grant"]["repos"] is None and r.json()["grant"]["allow_sensitive"] is False
    hist = client.get("/api/agents/codex/run-grant").json()["history"]
    assert [h["id"] for h in hist][-1] == first and hist[-1]["revoked_by"] == "hil"
    ev = conn.execute("SELECT body FROM events WHERE body LIKE 'permissão #%' ORDER BY id DESC").fetchone()["body"]
    assert "definida por hil" in ev
    r = client.delete("/api/agents/codex/run-grant", headers=hil)
    assert r.status_code == 200 and r.json()["grant"] is None and r.json()["revoked"] is True
    assert client.delete("/api/agents/codex/run-grant", headers=hil).status_code == 404


def test_put_auto_run_false_disables(client, conn, env, hil):
    client.put("/api/agents/codex/run-grant", json=FREE, headers=hil)
    r = client.put("/api/agents/codex/run-grant", json={**FREE, "auto_run": False}, headers=hil)
    assert r.status_code == 200 and r.json()["grant"]["auto_run"] is False


def test_revoking_agent_without_run_grant_still_works(client, conn):
    from tests.authkit import add_agent
    add_agent(conn, "hermes")
    r = client.delete("/api/agents/hermes", headers=HIL)
    assert r.status_code == 200 and r.json()["jobs_rejected"] == 0
