"""Azuis da tarefa 32: despacho de tarefa para execução (job run_agent com cwd do projeto)."""

from __future__ import annotations

import json
import os

import pytest

from server import run_report, runner

HIL = {"X-Actor": "hil"}


def _script(path, body: str):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Base de repositórios e agent-fallback.sh falso em tmp_path (o falso grava pwd e argumentos)."""
    base = tmp_path / "repos"
    (base / "alpha").mkdir(parents=True)
    pwd_file = tmp_path / "pwd.txt"
    args_file = tmp_path / "args.txt"
    fallback = _script(tmp_path / "fake-fallback.sh",
                       f'pwd -P > {pwd_file}\nprintf "%s\\n" "$1" "$2" "$3" > {args_file}\necho ok\n')
    monkeypatch.setenv("COCKPIT_REPOS_BASE", str(base))
    monkeypatch.setenv("COCKPIT_AGENT_FALLBACK", str(fallback))
    return {"base": base, "pwd": pwd_file, "args": args_file}


def make_task(client, **extra):
    data = {"scope": "projeto", "project": "alpha", "title": "Corrigir o login", "body": "SEGREDO DO CORPO"}
    data.update(extra)
    r = client.post("/api/tasks", json=data, headers=HIL)
    assert r.status_code == 201, r.text
    return r.json()


def dispatch(client, task_id, agent="codex", tier="light", headers=HIL):
    return client.post(f"/api/tasks/{task_id}/dispatch", json={"agent": agent, "tier": tier}, headers=headers)


def test_dispatch_creates_requested_job_with_expected_payload(client, conn, env):
    t = make_task(client)
    r = dispatch(client, t["id"])
    assert r.status_code == 201, r.text
    job = r.json()["job"]
    assert job["state"] == "requested" and job["kind"] == "run_agent"
    assert job["summary"] == f"Tarefa alpha#{t['code']} → codex"
    assert job["project"] == "alpha" and job["requested_by"] == "hil" and job["template_id"] is None
    p = job["payload"]
    assert set(p) == {"agent", "tier", "prompt", "project", "task_id", "cwd_project"}
    assert (p["agent"], p["tier"], p["project"], p["task_id"], p["cwd_project"]) == \
        ("codex", "light", "alpha", t["id"], "alpha")
    assert p["prompt"] == (
        f"Você foi designado para a tarefa alpha#{t['code']} do cockpit (Corrigir o login). Leia a tarefa em "
        f"GET http://127.0.0.1:9090/api/tasks/{t['id']} e o contexto em "
        "GET http://127.0.0.1:9090/api/agent/context?project=alpha, e siga o AGENTS.md do projeto. "
        f"Trabalhe só em {env['base']}/alpha. Ao terminar, faça commit do que mudou." + run_report.PROMPT_TAIL)
    assert "SEGREDO DO CORPO" not in p["prompt"]
    # responsável preenchido e evento com ator
    assert r.json()["task"]["assigned_to"] == "codex"
    ev = conn.execute("SELECT actor, detail_json FROM task_events WHERE task_id = ? ORDER BY id DESC",
                      (t["id"],)).fetchone()
    assert ev["actor"] == "hil" and f"job #{job['id']}" in ev["detail_json"]


def test_dispatch_keeps_existing_assignee(client, env):
    t = make_task(client, assigned_to="claude")
    r = dispatch(client, t["id"], agent="gemini", tier="heavy")
    assert r.status_code == 201
    assert r.json()["task"]["assigned_to"] == "claude"
    assert r.json()["job"]["payload"]["agent"] == "gemini"


def test_dispatch_em_andamento_is_allowed(client, env):
    t = make_task(client)
    client.patch(f"/api/tasks/{t['id']}", json={"status": "em_andamento"}, headers=HIL)
    assert dispatch(client, t["id"]).status_code == 201


def test_server_task_has_no_cwd(client, env):
    t = make_task(client, scope="servidor", project=None)
    r = dispatch(client, t["id"])
    assert r.status_code == 201, r.text
    p = r.json()["job"]["payload"]
    assert "cwd_project" not in p and p["project"] is None and p["task_id"] == t["id"]
    assert f"servidor#{t['code']}" in p["prompt"]


def test_approve_and_run_uses_project_cwd(client, conn, env):
    t = make_task(client)
    jid = dispatch(client, t["id"]).json()["job"]["id"]
    assert client.post(f"/api/jobs/{jid}/approve", headers=HIL).status_code == 200
    assert runner.run_once(kinds=["run_agent"]) == [{"id": jid, "state": "done", "exit_code": 0}]
    assert env["pwd"].read_text().strip() == os.path.realpath(env["base"] / "alpha")
    run = conn.execute("SELECT * FROM agent_runs WHERE job_id = ?", (jid,)).fetchone()
    assert run["status"] == "success" and run["task"] == f"alpha#{t['code']}"
    assert run["project_id"] is not None
    args = env["args"].read_text().splitlines()
    assert args[0] == "codex-light" and "Corrigir o login" in args[2]


def test_server_task_runs_without_cwd_change(client, conn, env):
    t = make_task(client, scope="servidor", project=None)
    jid = dispatch(client, t["id"]).json()["job"]["id"]
    client.post(f"/api/jobs/{jid}/approve", headers=HIL)
    assert runner.run_once() == [{"id": jid, "state": "done", "exit_code": 0}]
    assert env["pwd"].read_text().strip() == os.path.realpath(os.getcwd())
    run = conn.execute("SELECT task FROM agent_runs WHERE job_id = ?", (jid,)).fetchone()
    assert run["task"] == f"servidor#{t['code']}"


def test_templates_unchanged(client):
    r = client.post("/api/jobs/from-template", json={"template_id": "agent-triage-light"}, headers=HIL)
    assert r.status_code == 201
    assert set(r.json()["payload"]) == {"agent", "tier", "prompt", "project"}
    ids = [t["id"] for t in client.get("/api/job-templates").json()["templates"]]
    assert ids == ["agent-triage-light", "agent-review-heavy", "backup-cockpit", "deploy-cockpit", "restart-cockpit"]


def test_payload_is_stored_sorted_and_parsable(client, conn, env):
    t = make_task(client)
    jid = dispatch(client, t["id"]).json()["job"]["id"]
    raw = conn.execute("SELECT payload_json FROM jobs WHERE id = ?", (jid,)).fetchone()[0]
    assert json.loads(raw)["cwd_project"] == "alpha"


def test_final_report_reaches_the_job_and_the_task(client, conn, env, tmp_path, monkeypatch):
    fake = _script(tmp_path / "report-fallback.sh",
                   "printf 'RELATORIO\\nFEITO:\\n- botao novo\\nNAO FEITO:\\n- tela de config\\nPRECISA DE VOCE:\\n- nada\\nFIM\\n'\n")
    monkeypatch.setenv("COCKPIT_AGENT_FALLBACK", str(fake))
    t = make_task(client)
    jid = dispatch(client, t["id"]).json()["job"]["id"]
    client.post(f"/api/jobs/{jid}/approve", headers=HIL)
    runner.run_once(kinds=["run_agent"])
    rep = client.get(f"/api/jobs/{jid}").json()["report"]
    assert rep["structured"] is True and rep["feito"] == ["botao novo"] and rep["nao_feito"] == ["tela de config"]
    assert rep["attention"] is True                      # sobrou "não feito"
    listed = client.get(f"/api/tasks/{t['id']}/reports").json()["reports"]
    assert [r["job_id"] for r in listed] == [jid] and listed[0]["agent"] == "codex" and listed[0]["report"]["feito"] == ["botao novo"]


def test_a_run_without_the_format_keeps_its_tail_and_asks_for_attention(client, conn, env):
    t = make_task(client)
    jid = dispatch(client, t["id"]).json()["job"]["id"]
    client.post(f"/api/jobs/{jid}/approve", headers=HIL)
    runner.run_once(kinds=["run_agent"])
    rep = client.get(f"/api/jobs/{jid}").json()["report"]
    assert rep["structured"] is False and rep["text"] == "ok" and rep["attention"] is True
