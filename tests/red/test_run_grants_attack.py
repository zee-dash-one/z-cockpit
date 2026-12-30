"""Vermelhos da tarefa 40 (fases 1 e 2): permissão de execução por agente (`agent_run_grants`).

Com permissão vigente, o job do despacho nasce `approved` (approved_by = "permissão:<agente>").
Qualquer coisa fora da permissão deixa o job `requested`, esperando o Hil. Só o humano `hil`, com sessão
local própria (não stub, não emprestada), edita permissões.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import timedelta

import pytest

from server import jobs_core as jc
from server import runner
from server.collectors import iso
from tests.authkit import (ALL, ORIGIN, add_agent, add_user, bearer, cookie_header,  # noqa: F401
                           local_mode, session_headers)

HIL = {"X-Actor": "hil"}


def _script(path, body: str):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    base = tmp_path / "repos"
    (base / "alpha").mkdir(parents=True)
    (base / "beta").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    runlog = tmp_path / "runs.log"
    fallback = _script(tmp_path / "fake-fallback.sh", f'pwd -P >> {runlog}\n')
    monkeypatch.setenv("COCKPIT_REPOS_BASE", str(base))
    monkeypatch.setenv("COCKPIT_AGENT_FALLBACK", str(fallback))
    return {"base": base, "outside": outside, "runlog": runlog}


def runs(env):
    return env["runlog"].read_text().splitlines() if env["runlog"].exists() else []


def grant(conn, agent="codex", auto_run=1, tiers=None, repos=None, daily_limit=None, expires_at=None,
          allow_sensitive=0, revoked_at=None):
    cur = conn.execute(
        "INSERT INTO agent_run_grants (agent, auto_run, tiers_json, repos_json, daily_limit, expires_at, "
        "allow_sensitive, granted_by, granted_at, revoked_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'hil', ?, ?)",
        (agent, auto_run, json.dumps(tiers) if tiers is not None else None,
         json.dumps(repos) if repos is not None else None, daily_limit, expires_at, allow_sensitive,
         iso(jc.utcnow()), revoked_at))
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
    return r.json()["job"]


def assert_waits(job):
    assert job["state"] == "requested" and job["approved_by"] is None


def approved_count(conn, agent="codex"):
    return conn.execute("SELECT COUNT(*) FROM jobs WHERE state = 'approved' AND approved_by = ?",
                        ("permissão:" + agent,)).fetchone()[0]


# ------------------------------------------------------------------ fora da permissão: o job espera o Hil

def test_no_grant_waits(client, conn, env):
    assert_waits(dispatch(client, make_task(client)["id"]))


def test_default_grant_auto_run_false_waits(client, conn, env):
    grant(conn, auto_run=0)
    assert_waits(dispatch(client, make_task(client)["id"]))


def test_tier_escalation_waits(client, conn, env):
    grant(conn, tiers=["light"])
    assert_waits(dispatch(client, make_task(client)["id"], tier="heavy"))


def test_repo_outside_list_waits(client, conn, env):
    grant(conn, repos=["beta"])
    assert_waits(dispatch(client, make_task(client)["id"]))


def test_server_task_not_covered_by_repo_list(client, conn, env):
    grant(conn, repos=["alpha"])
    assert_waits(dispatch(client, make_task(client, scope="servidor", project=None)["id"]))


def test_expired_grant_waits(client, conn, env):
    grant(conn, expires_at=iso(jc.utcnow() - timedelta(seconds=1)))
    assert_waits(dispatch(client, make_task(client)["id"]))


def test_revoked_grant_waits(client, conn, env):
    grant(conn, revoked_at=iso(jc.utcnow()))
    assert_waits(dispatch(client, make_task(client)["id"]))


def test_grant_of_other_agent_does_not_cover(client, conn, env):
    grant(conn, agent="claude")
    assert_waits(dispatch(client, make_task(client)["id"], agent="codex"))


def test_revoked_agent_row_disables_grant(client, conn, env):
    add_agent(conn, "codex")
    conn.execute("UPDATE agents SET revoked_at = ? WHERE slug = 'codex'", (iso(jc.utcnow()),))
    conn.commit()
    grant(conn)
    assert_waits(dispatch(client, make_task(client)["id"]))


@pytest.mark.parametrize("title,body", [
    ("Revisar segurança do login", ""), ("Ajustar SEGURANCA", ""), ("Fazer deploy da API", ""),
    ("Rotacionar chave do cofre", ""), ("Integrar zvault", ""), ("Corrigir login", "trocar o token do bot"),
    ("Trocar senha do banco", ""), ("Atualizar secrets", ""), ("Security headers", ""),
])
def test_sensitive_task_waits_by_default(client, conn, env, title, body):
    grant(conn)
    assert_waits(dispatch(client, make_task(client, title=title, body=body)["id"]))


def test_symlink_escaping_base_is_not_preapproved(client, conn, env):
    conn.execute("INSERT INTO projects (slug, name, is_active, parking_lot) VALUES ('evil', 'Evil', 1, 0)")
    conn.commit()
    os.symlink(env["outside"], env["base"] / "evil")
    grant(conn)
    job = dispatch(client, make_task(client, project="evil")["id"])
    assert_waits(job)
    assert runner.run_once() == [] and runs(env) == []


def test_missing_project_dir_is_not_preapproved(client, conn, env):
    grant(conn)
    conn.execute("INSERT INTO projects (slug, name, is_active, parking_lot) VALUES ('nodir', 'X', 1, 0)")
    conn.commit()
    assert_waits(dispatch(client, make_task(client, project="nodir")["id"]))


def test_repos_null_still_bound_to_base_at_run_time(client, conn, env):
    """Liberdade total não tira a revalidação do runner: a pasta virou symlink para fora depois do aceite."""
    grant(conn)
    job = dispatch(client, make_task(client)["id"])
    assert job["state"] == "approved"
    os.rmdir(env["base"] / "alpha")
    os.symlink(env["outside"], env["base"] / "alpha")
    assert runner.run_once()[0]["state"] == "failed"
    assert runs(env) == []


# ------------------------------------------------------------------ limite diário

def test_daily_limit_reached_waits(client, conn, env):
    grant(conn, daily_limit=2)
    states = [dispatch(client, make_task(client)["id"])["state"] for _ in range(3)]
    assert states == ["approved", "approved", "requested"]


def test_daily_limit_not_reset_by_reissuing_grant(client, conn, env):
    """Trocar a permissão (PUT) não zera o uso do dia: a contagem é por agente, não por linha."""
    grant(conn, daily_limit=1)
    t = make_task(client)
    assert dispatch(client, t["id"])["state"] == "approved"
    conn.execute("UPDATE agent_run_grants SET revoked_at = ? WHERE revoked_at IS NULL", (iso(jc.utcnow()),))
    conn.commit()
    grant(conn, daily_limit=1)
    assert_waits(dispatch(client, make_task(client)["id"]))


def test_daily_limit_race_is_atomic(client, conn, env, monkeypatch):
    """Vários criadores ao mesmo tempo (conexões separadas) nunca passam do limite."""
    from server import run_grants
    from server.db import connect

    monkeypatch.setenv("COCKPIT_BUSY_TIMEOUT_MS", "10000")
    grant(conn, daily_limit=3)
    t = make_task(client)
    task_row = conn.execute("SELECT t.*, p.slug AS project_slug FROM tasks t LEFT JOIN projects p "
                            "ON p.id = t.project_id WHERE t.id = ?", (t["id"],)).fetchone()
    task = dict(task_row)
    n = 12
    barrier = threading.Barrier(n)
    errors: list = []

    def worker():
        c = connect()
        try:
            barrier.wait()
            payload = {"agent": "codex", "tier": "light", "prompt": "x", "project": "alpha",
                       "task_id": t["id"], "cwd_project": "alpha"}
            run_grants.create_dispatch_job(c, payload=payload, project_id=task["project_id"], task=task,
                                           summary="x", requested_by="hil")
        except Exception as exc:  # pragma: no cover - aparece no assert
            errors.append(repr(exc))
        finally:
            c.close()

    threads = [threading.Thread(target=worker) for _ in range(n)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert errors == []
    assert approved_count(conn) == 3
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE state = 'requested'").fetchone()[0] == n - 3


# ------------------------------------------------------------------ revogação com efeito imediato

def test_revoke_rejects_preapproved_jobs_not_yet_running(client, conn, env, local_mode):
    add_user(conn)
    grant(conn)
    # em modo local o despacho exige sessão; o job é criado pelo mesmo núcleo que o despacho usa
    from server import run_grants
    t = conn.execute("INSERT INTO tasks (scope, project_id, code, title, status) VALUES "
                     "('projeto', (SELECT id FROM projects WHERE slug='alpha'), '01', 'Corrigir', 'aberta')")
    conn.commit()
    task = dict(conn.execute("SELECT t.*, p.slug AS project_slug FROM tasks t LEFT JOIN projects p "
                             "ON p.id = t.project_id WHERE t.id = ?", (t.lastrowid,)).fetchone())
    payload = {"agent": "codex", "tier": "light", "prompt": "x", "project": "alpha", "task_id": task["id"],
               "cwd_project": "alpha"}
    jid, _ = run_grants.create_dispatch_job(conn, payload=payload, project_id=task["project_id"], task=task,
                                            summary="x", requested_by="hil")
    assert conn.execute("SELECT state FROM jobs WHERE id = ?", (jid,)).fetchone()["state"] == "approved"
    r = client.delete("/api/agents/codex/run-grant", headers=session_headers(client))
    assert r.status_code == 200, r.text
    assert r.json()["jobs_rejected"] == 1
    assert conn.execute("SELECT state FROM jobs WHERE id = ?", (jid,)).fetchone()["state"] == "rejected"
    assert runner.run_once() == [] and runs(env) == []


def test_revoking_agent_revokes_run_grant(client, conn, env):
    add_agent(conn, "codex")
    grant(conn)
    assert client.delete("/api/agents/codex", headers=HIL).status_code == 200
    assert conn.execute("SELECT COUNT(*) FROM agent_run_grants WHERE revoked_at IS NULL").fetchone()[0] == 0
    assert_waits(dispatch(client, make_task(client)["id"]))


# ------------------------------------------------------------------ quem edita a permissão

GOOD = {"auto_run": True, "tiers": None, "repos": None, "daily_limit": None, "expires_at": None}


def test_agent_cannot_edit_own_grant(client, conn, env):
    token = add_agent(conn, "codex", [("projetos", None, ALL), ("servidor", None, ALL)])
    for method in ("put", "delete"):
        kw = {"json": GOOD} if method == "put" else {}
        r = getattr(client, method)("/api/agents/codex/run-grant", headers=bearer(token), **kw)
        assert r.status_code == 403, (method, r.text)
    assert conn.execute("SELECT COUNT(*) FROM agent_run_grants").fetchone()[0] == 0


def test_stub_hil_is_not_a_local_session(client, conn, env):
    r = client.put("/api/agents/codex/run-grant", json=GOOD, headers=HIL)
    assert r.status_code == 403
    assert conn.execute("SELECT COUNT(*) FROM agent_run_grants").fetchone()[0] == 0


def test_no_session_is_401(client, conn, env, local_mode):
    assert client.put("/api/agents/codex/run-grant", json=GOOD, headers=ORIGIN).status_code == 401
    assert client.delete("/api/agents/codex/run-grant", headers=ORIGIN).status_code == 401


def test_other_human_is_403(client, conn, env, local_mode):
    add_user(conn, "maria")
    h = session_headers(client, "maria")
    assert client.put("/api/agents/codex/run-grant", json=GOOD, headers=h).status_code == 403
    assert conn.execute("SELECT COUNT(*) FROM agent_run_grants").fetchone()[0] == 0


def test_agent_token_in_local_mode_is_403(client, conn, env, local_mode):
    token = add_agent(conn, "codex", [("servidor", None, ALL)])
    assert client.put("/api/agents/codex/run-grant", json=GOOD, headers=bearer(token)).status_code == 403


def test_loaned_session_cannot_edit_grant(client, conn, env, local_mode, tmp_path):
    """Sessão emprestada a agente (grant-session) é do hil, mas não concede execução sozinha."""
    from server.auth import cli as auth_cli
    from tests.authkit import PASSWORD

    add_user(conn)
    out = tmp_path / "loan"
    auth_cli.grant_session(conn, "hil", PASSWORD, 5, str(out))
    h = {**cookie_header(out.read_text().strip()), **ORIGIN}
    assert client.put("/api/agents/codex/run-grant", json=GOOD, headers=h).status_code == 403
    assert client.delete("/api/agents/codex/run-grant", headers=h).status_code in (403, 404)
    assert conn.execute("SELECT COUNT(*) FROM agent_run_grants").fetchone()[0] == 0


def test_csrf_other_origin_refused(client, conn, env, local_mode):
    add_user(conn)
    h = session_headers(client)
    h["Origin"] = "http://evil.example"
    assert client.put("/api/agents/codex/run-grant", json=GOOD, headers=h).status_code == 403


# ------------------------------------------------------------------ corpo estrito

@pytest.fixture
def hil_local(client, conn, local_mode):
    add_user(conn)
    return session_headers(client)


@pytest.mark.parametrize("body", [
    {**GOOD, "approved_by": "hil"},
    {**GOOD, "agent": "claude"},
    {**GOOD, "revoked_at": None},
    {**GOOD, "prompt": "rm -rf /"},
    {k: v for k, v in GOOD.items() if k != "tiers"},          # limite tem que vir explícito (null = sem limite)
    {k: v for k, v in GOOD.items() if k != "daily_limit"},
    {**GOOD, "auto_run": "true"},
    {**GOOD, "auto_run": 1},
    {**GOOD, "tiers": ["max"]},
    {**GOOD, "tiers": []},
    {**GOOD, "tiers": "light"},
    {**GOOD, "repos": []},
    {**GOOD, "repos": ["../etc"]},
    {**GOOD, "repos": ["naoexiste"]},
    {**GOOD, "repos": ["/abs"]},
    {**GOOD, "daily_limit": 0},
    {**GOOD, "daily_limit": -1},
    {**GOOD, "daily_limit": True},
    {**GOOD, "daily_limit": "5"},
    {**GOOD, "daily_limit": 1.5},
    {**GOOD, "expires_at": "2020-01-01T00:00:00Z"},
    {**GOOD, "expires_at": "2099-01-01T00:00:00"},           # sem fuso
    {**GOOD, "expires_at": "amanhã"},
    {**GOOD, "allow_sensitive": "yes"},
    [GOOD],
    "auto_run",
])
def test_strict_body_422_in_portuguese(client, conn, env, hil_local, body):
    r = client.put("/api/agents/codex/run-grant", json=body, headers=hil_local)
    assert r.status_code == 422, (body, r.text)
    detail = r.json()["detail"]
    assert isinstance(detail, list) and detail and all("message" in d and "field" in d for d in detail)
    msgs = " ".join(d["message"] for d in detail)
    for english in ("Field required", "Input should", "Extra inputs", "Value error"):
        assert english not in msgs
    assert conn.execute("SELECT COUNT(*) FROM agent_run_grants").fetchone()[0] == 0


def test_body_over_16kb_is_413(client, conn, env, hil_local):
    body = json.dumps({**GOOD, "repos": ["alpha"] * 3000})
    assert len(body) > 16384
    r = client.put("/api/agents/codex/run-grant", content=body,
                   headers={**hil_local, "content-type": "application/json"})
    assert r.status_code == 413
    assert conn.execute("SELECT COUNT(*) FROM agent_run_grants").fetchone()[0] == 0


def test_invalid_json_is_422(client, conn, env, hil_local):
    r = client.put("/api/agents/codex/run-grant", content=b"{nope",
                   headers={**hil_local, "content-type": "application/json"})
    assert r.status_code == 422


@pytest.mark.parametrize("agent", ["hermes", "bash", "HIL", "..", "codex2"])
def test_agent_outside_execution_list_is_404(client, conn, env, hil_local, agent):
    add_agent(conn, "hermes")
    assert client.put(f"/api/agents/{agent}/run-grant", json=GOOD, headers=hil_local).status_code == 404
