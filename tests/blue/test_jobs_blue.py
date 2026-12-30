"""Azuis da tarefa 03: jobs, aprovação, runner, wrapper de agente e visão Agentes."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from datetime import timedelta

import pytest

from server import agent_wrapper, runner
from server import jobs_core as jc
from server.collectors import iso

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}
HIL = {"X-Actor": "hil"}


def _script(path, body: str):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Token, allowlist e scripts falsos em tmp_path. Nada real é executado."""
    (tmp_path / "producer.token").write_text(TOKEN + "\n")
    runlog = tmp_path / "runs.log"
    counter = tmp_path / "ctl.count"
    deploy = _script(tmp_path / "deploy.sh", f'echo "deploy ran" >> {runlog}\necho deploying\n')
    backup = _script(tmp_path / "backup.sh", f'echo "backup ran" >> {runlog}\n')
    systemctl = _script(tmp_path / "fake-systemctl", f'echo "systemctl $@" >> {runlog}\n')
    fallback = _script(tmp_path / "fake-fallback.sh", f'echo "fallback $1 $2 [$3]" >> {runlog}\necho "agent output"\n')
    control = _script(tmp_path / "fake-control.sh", f'''C={counter}
n=$(cat $C 2>/dev/null || echo 0); n=$((n+1)); echo $n > $C
echo "=== Status ==="
echo "  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT"
echo "  codex    | monthly | tokens   |     $((n*1000)) |    1000000 |  1%"
''')
    targets = tmp_path / "targets.json"
    targets.write_text(json.dumps({
        "deploy": {"z-cockpit": str(deploy)}, "backup": {"z-cockpit": str(backup)},
        "restart_service": {"z-cockpit": "z-cockpit.service"}}))
    for k, v in {"COCKPIT_PRODUCER_TOKEN_FILE": tmp_path / "producer.token", "COCKPIT_JOB_TARGETS_FILE": targets,
                 "COCKPIT_SYSTEMCTL": systemctl, "COCKPIT_AGENT_FALLBACK": fallback,
                 "COCKPIT_AGENT_CONTROL": control}.items():
        monkeypatch.setenv(k, str(v))
    return {"runlog": runlog, "tmp": tmp_path, "targets": targets, "deploy": deploy, "systemctl": systemctl,
            "fallback": fallback, "control": control, "counter": counter}


def runs_of(env):
    return env["runlog"].read_text().splitlines() if env["runlog"].exists() else []


AGENT_PAYLOAD = {"agent": "codex", "tier": "light", "prompt": "diga olá"}


def create(client, kind="run_agent", payload=None, headers=AUTH, **extra):
    if payload is None:
        payload = AGENT_PAYLOAD if kind == "run_agent" else {"target": "z-cockpit"}
    return client.post("/api/jobs", json={"kind": kind, "payload": payload, **extra}, headers=headers)


def approve(client, job_id, kind="run_agent"):
    r = client.post(f"/api/jobs/{job_id}/approve", headers=HIL)
    if kind in jc.DOUBLE_CONFIRM_KINDS:
        assert r.status_code == 428, r.text
        r = client.post(f"/api/jobs/{job_id}/approve", headers=HIL, json={"confirm_token": r.json()["confirm_token"]})
    assert r.status_code == 200, r.text
    return r.json()


def state_of(conn, job_id):
    return conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()


# ------------------------------------------------------------------ nenhuma rota executa comando

def test_no_http_route_executes_a_command(client, env, conn, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("handler HTTP tentou executar comando")

    for target in ("run", "Popen", "call", "check_call", "check_output"):
        monkeypatch.setattr(subprocess, target, boom)
    for target in ("system", "popen", "execv", "execvp", "posix_spawn", "spawnv", "fork"):
        if hasattr(os, target):
            monkeypatch.setattr(os, target, boom)

    ids = {k: create(client, k).json()["id"] for k in ("run_agent", "deploy", "restart_service", "backup")}
    t = client.post("/api/jobs/from-template", json={"template_id": "backup-cockpit"}, headers=HIL)
    assert t.status_code == 201
    for k, jid in ids.items():
        approve(client, jid, k)
    client.post(f"/api/jobs/{t.json()['id']}/reject", headers=HIL)
    for url in ("/api/jobs", "/api/jobs?state=approved", f"/api/jobs/{ids['deploy']}", "/api/job-templates",
                "/api/agents/runs", "/api/agents/overview"):
        assert client.get(url).status_code == 200
    assert runs_of(env) == []                       # nada executou
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE state='approved'").fetchone()[0] == 4


# ------------------------------------------------------------------ aprovar executa uma vez

def test_approve_runs_once_with_log_path_and_event(client, env, conn):
    jid = create(client, "backup").json()["id"]
    approve(client, jid, "backup")
    assert runner.run_once() == [{"id": jid, "state": "done", "exit_code": 0}]
    assert runner.run_once() == []                   # segunda passada: nada a fazer
    row = state_of(conn, jid)
    assert row["state"] == "done" and row["exit_code"] == 0
    assert runs_of(env) == ["backup ran"]            # exatamente uma execução
    assert os.path.isfile(row["log_path"])
    assert stat.S_IMODE(os.stat(row["log_path"]).st_mode) == 0o600
    ev = conn.execute("SELECT body FROM events WHERE body LIKE ?", (f"job #{jid} backup done%",)).fetchone()
    assert ev and "como voltar" in ev["body"]


def test_unapproved_job_is_never_run(client, env, conn):
    jid = create(client, "backup").json()["id"]
    assert runner.run_once() == []
    assert state_of(conn, jid)["state"] == "requested" and runs_of(env) == []


def test_runner_cli_once(client, env, tmp_path, capsys):
    jid = create(client, "backup").json()["id"]
    approve(client, jid, "backup")
    assert runner.main(["--once"]) == 0
    assert json.loads(capsys.readouterr().out)["ran"][0]["id"] == jid
    with pytest.raises(SystemExit):
        runner.main([])                              # --once é obrigatório


def test_runner_max_jobs(client, env, conn):
    ids = [create(client, "backup").json()["id"] for _ in range(3)]
    for i in ids:
        approve(client, i, "backup")
    assert len(runner.run_once(max_jobs=2)) == 2
    assert len(runner.run_once(max_jobs=5)) == 1


def test_restart_service_uses_systemctl_argv(client, env, conn):
    jid = create(client, "restart_service").json()["id"]
    approve(client, jid, "restart_service")
    runner.run_once()
    assert runs_of(env) == ["systemctl restart z-cockpit.service"]
    assert state_of(conn, jid)["state"] == "done"


def test_deploy_runs_fixed_script_and_logs_output(client, env, conn):
    jid = create(client, "deploy").json()["id"]
    approve(client, jid, "deploy")
    runner.run_once()
    row = state_of(conn, jid)
    assert "deploying" in open(row["log_path"]).read()
    assert runs_of(env) == ["deploy ran"]


# ------------------------------------------------------------------ allowlist e validação

@pytest.mark.parametrize("kind", ["shell", "exec", "run_agent ", "RUN_AGENT", "", "deploy;id", None, 3])
def test_kind_outside_allowlist_is_422(client, env, kind):
    r = client.post("/api/jobs", json={"kind": kind, "payload": {"target": "z-cockpit"}}, headers=AUTH)
    assert r.status_code == 422


@pytest.mark.parametrize("payload", [
    {"agent": "bash", "tier": "light", "prompt": "x"},
    {"agent": "codex", "tier": "medium", "prompt": "x"},
    {"agent": "codex", "tier": "light", "prompt": ""},
    {"agent": "codex", "tier": "light", "prompt": "x" * (jc.MAX_PROMPT + 1)},
    {"agent": "codex", "tier": "light", "prompt": "x", "cmd": "id"},
    {"agent": "codex", "tier": "light"},
    {"agent": "codex", "tier": "light", "prompt": 5},
])
def test_run_agent_payload_validated(client, env, payload):
    assert create(client, "run_agent", payload).status_code == 422


@pytest.mark.parametrize("kind", ["deploy", "restart_service", "backup"])
def test_target_must_be_in_allowlist(client, env, kind):
    assert create(client, kind, {"target": "outro"}).status_code == 422
    assert create(client, kind, {"target": "z-cockpit", "extra": 1}).status_code == 422
    assert create(client, kind, {}).status_code == 422
    assert create(client, kind, {"target": "z-cockpit"}).status_code == 201


def test_prompt_exactly_4000_ok_and_project_slug_checked(client, env, conn, pid):
    ok = create(client, "run_agent", {**AGENT_PAYLOAD, "prompt": "é" * jc.MAX_PROMPT, "project": "alpha"})
    assert ok.status_code == 201 and ok.json()["project"] == "alpha"
    assert create(client, "run_agent", {**AGENT_PAYLOAD, "project": "nao-existe"}).status_code == 422


def test_job_payload_is_immutable_in_db(client, env, conn):
    jid = create(client, "backup").json()["id"]
    with pytest.raises(Exception, match="imutáveis"):
        conn.execute("UPDATE jobs SET payload_json = '{}' WHERE id = ?", (jid,))
    with pytest.raises(Exception, match="imutáveis"):
        conn.execute("UPDATE jobs SET kind = 'deploy' WHERE id = ?", (jid,))
    conn.execute("UPDATE jobs SET state = 'rejected' WHERE id = ?", (jid,))   # estado continua editável
    for method in ("patch", "put", "delete"):
        assert getattr(client, method)(f"/api/jobs/{jid}").status_code in (404, 405)


# ------------------------------------------------------------------ templates

def test_templates_listed_with_availability(client, env):
    t = {x["id"]: x for x in client.get("/api/job-templates").json()["templates"]}
    assert t["backup-cockpit"]["available"] and t["deploy-cockpit"]["needs_double_confirm"]
    assert not t["agent-triage-light"]["needs_double_confirm"]
    env["targets"].write_text("{}")
    t = {x["id"]: x for x in client.get("/api/job-templates").json()["templates"]}
    assert not t["deploy-cockpit"]["available"] and t["agent-triage-light"]["available"]


def test_from_template_creates_requested(client, env, conn):
    r = client.post("/api/jobs/from-template", json={"template_id": "backup-cockpit"}, headers=HIL)
    assert r.status_code == 201
    body = r.json()
    assert body["state"] == "requested" and body["template_id"] == "backup-cockpit"
    assert body["payload"] == {"target": "z-cockpit"} and body["requested_by"] == "hil"


@pytest.mark.parametrize("body", [
    {"template_id": "backup-cockpit", "payload": {"target": "x"}},
    {"template_id": "backup-cockpit", "kind": "deploy"},
    {"template_id": "backup-cockpit", "x": 1},
    {}, [], "backup-cockpit", {"template_id": 5}, {"template_id": None},
])
def test_from_template_any_extra_or_bad_shape_is_400_and_creates_nothing(client, env, conn, body):
    r = client.post("/api/jobs/from-template", json=body, headers=HIL)
    assert r.status_code == 400
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_from_template_extra_field_leaves_prior_job_requested(client, env, conn):
    jid = client.post("/api/jobs/from-template", json={"template_id": "backup-cockpit"}, headers=HIL).json()["id"]
    assert client.post("/api/jobs/from-template", json={"template_id": "backup-cockpit", "a": 1},
                       headers=HIL).status_code == 400
    assert state_of(conn, jid)["state"] == "requested"
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 1


def test_from_template_unknown_and_unavailable(client, env):
    assert client.post("/api/jobs/from-template", json={"template_id": "nada"}, headers=HIL).status_code == 404
    env["targets"].write_text("{}")
    assert client.post("/api/jobs/from-template", json={"template_id": "deploy-cockpit"}, headers=HIL).status_code == 422


# ------------------------------------------------------------------ produtor

def test_create_requires_producer_token(client, env):
    body = {"kind": "backup", "payload": {"target": "z-cockpit"}}
    assert client.post("/api/jobs", json=body).status_code == 401
    assert client.post("/api/jobs", json=body, headers={"Authorization": "Bearer errado"}).status_code == 401
    assert client.post("/api/jobs", json=body, headers=AUTH).status_code == 201


def test_missing_or_short_token_file_fails_closed_503(client, env):
    body = {"kind": "backup", "payload": {"target": "z-cockpit"}}
    os.unlink(env["tmp"] / "producer.token")
    assert client.post("/api/jobs", json=body, headers=AUTH).status_code == 503
    (env["tmp"] / "producer.token").write_text("curto\n")
    assert client.post("/api/jobs", json=body, headers={"Authorization": "Bearer curto"}).status_code == 503


def test_requested_by_marks_producer(client, env):
    r = create(client, "backup", headers={**AUTH, "X-Actor": "claude"})
    assert r.json()["requested_by"] == "producer:claude"
    assert create(client, "backup").json()["requested_by"] == "producer"


# ------------------------------------------------------------------ aprovação, rejeição e dupla confirmação

def test_only_hil_may_approve_or_reject(client, env, conn):
    jid = create(client, "backup").json()["id"]
    for action in ("approve", "reject"):
        r = client.post(f"/api/jobs/{jid}/{action}", headers={"X-Actor": "claude"})
        assert r.status_code == 403 and "exclusiva do humano" in r.json()["detail"]
    assert state_of(conn, jid)["state"] == "requested"


def test_reject_and_state_conflicts(client, env, conn):
    jid = create(client, "backup").json()["id"]
    assert client.post(f"/api/jobs/{jid}/reject", headers=HIL).json()["state"] == "rejected"
    assert client.post(f"/api/jobs/{jid}/approve", headers=HIL).status_code == 409
    assert client.post(f"/api/jobs/{jid}/reject", headers=HIL).status_code == 409
    assert client.post("/api/jobs/99999/approve", headers=HIL).status_code == 404
    j2 = create(client, "backup").json()["id"]
    approve(client, j2, "backup")
    assert client.post(f"/api/jobs/{j2}/approve", headers=HIL).status_code == 409   # duas vezes
    assert runner.run_once() and runs_of(env) == ["backup ran"]


@pytest.mark.parametrize("kind", ["deploy", "restart_service"])
def test_double_confirm_full_flow(client, env, conn, kind):
    jid = create(client, kind).json()["id"]
    r = client.post(f"/api/jobs/{jid}/approve", headers=HIL)
    assert r.status_code == 428
    tok = r.json()["confirm_token"]
    row = state_of(conn, jid)
    assert row["state"] == "requested" and row["confirm_hash"] and tok not in json.dumps(dict(row))   # só hash
    assert runner.run_once() == []                                  # ainda não aprovado
    ok = client.post(f"/api/jobs/{jid}/approve", headers=HIL, json={"confirm_token": tok})
    assert ok.status_code == 200 and ok.json()["state"] == "approved"
    assert state_of(conn, jid)["confirm_hash"] is None              # uso único
    assert client.post(f"/api/jobs/{jid}/approve", headers=HIL, json={"confirm_token": tok}).status_code == 409
    assert runner.run_once()[0]["state"] == "done" and len(runs_of(env)) == 1


def test_non_double_kinds_approve_in_one_step(client, env):
    for k in ("backup", "run_agent"):
        jid = create(client, k).json()["id"]
        assert client.post(f"/api/jobs/{jid}/approve", headers=HIL).json()["state"] == "approved"


# ------------------------------------------------------------------ expiração

def test_requested_expires_after_24h_on_read_and_in_runner(client, env, conn, monkeypatch):
    j1 = create(client, "backup").json()["id"]
    real = jc.utcnow()
    monkeypatch.setattr(jc, "utcnow", lambda: real + timedelta(hours=23, minutes=59))
    assert client.get(f"/api/jobs/{j1}").json()["state"] == "requested"
    monkeypatch.setattr(jc, "utcnow", lambda: real + timedelta(hours=24, minutes=1))
    assert client.get(f"/api/jobs/{j1}").json()["state"] == "expired"        # na leitura
    assert client.post(f"/api/jobs/{j1}/approve", headers=HIL).status_code == 409
    assert conn.execute("SELECT COUNT(*) FROM events WHERE body LIKE '%expirou%'").fetchone()[0] == 1


def test_requested_expires_in_runner_without_any_read(client, env, conn, monkeypatch):
    jid = create(client, "backup").json()["id"]
    real = jc.utcnow()
    monkeypatch.setattr(jc, "utcnow", lambda: real + timedelta(hours=24, minutes=1))
    assert state_of(conn, jid)["state"] == "requested"                       # ninguém leu ainda
    assert runner.run_once() == []
    assert state_of(conn, jid)["state"] == "expired" and runs_of(env) == []


def test_approved_jobs_do_not_expire(client, env, conn, monkeypatch):
    jid = create(client, "backup").json()["id"]
    approve(client, jid, "backup")
    real = jc.utcnow()
    monkeypatch.setattr(jc, "utcnow", lambda: real + timedelta(days=3))
    assert client.get(f"/api/jobs/{jid}").json()["state"] == "approved"


def test_list_filter_by_state(client, env):
    a = create(client, "backup").json()["id"]
    b = create(client, "backup").json()["id"]
    client.post(f"/api/jobs/{b}/reject", headers=HIL)
    assert [j["id"] for j in client.get("/api/jobs?state=requested").json()["jobs"]] == [a]
    assert [j["id"] for j in client.get("/api/jobs?state=rejected").json()["jobs"]] == [b]
    assert client.get("/api/jobs?state=bogus").status_code == 422
    assert client.get("/api/jobs/9999").status_code == 404


def test_write_routes_blocked_when_readonly(client, env, monkeypatch):
    monkeypatch.setenv("COCKPIT_READONLY", "1")
    assert create(client, "backup").status_code == 403
    assert client.post("/api/jobs/from-template", json={"template_id": "backup-cockpit"}).status_code == 403
    assert client.post("/api/jobs/1/approve", headers=HIL).status_code == 403
    assert client.get("/api/jobs").status_code == 200


# ------------------------------------------------------------------ wrapper e agent_runs

def test_agent_runs_records_quota_before_and_after(client, env, conn, pid):
    jid = create(client, "run_agent", {**AGENT_PAYLOAD, "project": "alpha"}).json()["id"]
    approve(client, jid)
    runner.run_once()
    run = conn.execute("SELECT * FROM agent_runs WHERE job_id = ?", (jid,)).fetchone()
    assert run["status"] == "success" and run["agent"] == "codex"
    assert (run["quota_before"], run["quota_after"]) == (1000, 2000)
    assert run["started_at"] and run["ended_at"] and run["project_id"] == pid["alpha"] and run["error"] is None
    assert runs_of(env) == ["fallback codex-light 2000 [diga olá]"]


def test_task_type_mapping():
    assert agent_wrapper.task_type("claude", "heavy") == "claude-heavy"
    assert agent_wrapper.task_type("gemini", "heavy") == "gemini-pro"
    assert agent_wrapper.task_type("gemini", "light") == "gemini-light"
    assert agent_wrapper.task_type("opencode", "heavy") == "opencode"
    assert agent_wrapper.task_type("agy", "light") == "agy-light"


def test_failed_agent_run_is_recorded(client, env, conn):
    _script(env["fallback"], 'echo "boom" >&2\nexit 3\n')
    jid = create(client).json()["id"]
    approve(client, jid)
    assert runner.run_once()[0]["state"] == "failed"
    run = conn.execute("SELECT * FROM agent_runs WHERE job_id = ?", (jid,)).fetchone()
    assert run["status"] == "failed" and "boom" in run["error"]
    assert state_of(conn, jid)["exit_code"] == 3


# ------------------------------------------------------------------ visão Agentes

def test_agents_runs_and_overview(client, env, conn):
    for p in ({**AGENT_PAYLOAD}, {**AGENT_PAYLOAD, "agent": "claude"}):
        approve(client, create(client, "run_agent", p).json()["id"])
    _script(env["fallback"], "exit 1\n")
    runner.run_once(max_jobs=2)
    create(client, "backup")            # fila: 1 requested
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('codex:tokens','monthly','2026-12-02T10:00:00Z',5,10)")
    conn.commit()
    runs = client.get("/api/agents/runs").json()["runs"]
    assert len(runs) == 2 and runs[0]["id"] > runs[1]["id"]
    assert [r["agent"] for r in client.get("/api/agents/runs?agent=claude").json()["runs"]] == ["claude"]
    assert len(client.get("/api/agents/runs?status=failed").json()["runs"]) == 2
    assert len(client.get("/api/agents/runs?limit=1").json()["runs"]) == 1
    assert client.get("/api/agents/runs?limit=0").status_code == 422
    assert client.get("/api/agents/runs?status=zzz").status_code == 422
    ov = client.get("/api/agents/overview").json()
    assert ov["9router"] == "não monitorado" and ov["failures_24h"] == 2
    assert ov["queue"]["requested"] == 1 and len(ov["recent_runs"]) == 2
    assert {"provider": "codex:tokens", "window": "monthly", "ts": "2026-12-02T10:00:00Z", "used": 5, "lim": 10, "reset_at": None, "available": True} in ov["quota"]


def test_agent_slug_route_still_works_and_runs_not_captured(client, env):
    assert client.post("/api/agents", json={"slug": "bot", "name": "Bot"}).status_code == 201
    assert client.get("/api/agents/bot").json()["slug"] == "bot"
    assert "runs" in client.get("/api/agents/runs").json()
    assert "9router" in client.get("/api/agents/overview").json()
    assert client.post("/api/agents", json={"slug": "runs", "name": "Runs"}).status_code == 422
    assert client.post("/api/agents", json={"slug": "overview", "name": "Ov"}).status_code == 422
