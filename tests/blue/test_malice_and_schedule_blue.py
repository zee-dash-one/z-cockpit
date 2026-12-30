"""Pedir a um agente: executar a MALICE (container, SSH, veredito) e agendar uma execução para data e hora."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from server import api_tasks, jobs_core, run_report, runner
from tests.blue.test_project_flow_blue import HIL, _script, create, env, tasks_of  # noqa: F401  (env é fixture)


def stamp(delta: timedelta) -> str:
    return (datetime.now(timezone.utc) + delta).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def docker(env, monkeypatch):
    """`docker` falso: grava os argumentos e imprime o que o teste mandar."""
    args, out = env["tmp"] / "docker-args.txt", env["tmp"] / "docker-out.txt"
    out.write_text("feito\nRESULTADO: OK\n\nsession_id: local-1\n")
    path = _script(env["tmp"] / "docker", f'printf "%s\\n" "$@" > {args}\ncat {out}\n')
    monkeypatch.setenv("COCKPIT_DOCKER", str(path))
    return {"args": args, "out": out}


def task01(client):
    assert create(client).status_code == 201
    return tasks_of(client, "bots-discord")[0]


def dispatch(client, task_id, **body):
    data = {"agent": "malice", "tier": "light"}
    data.update(body)
    return client.post(f"/api/tasks/{task_id}/dispatch", json=data, headers=HIL)


def status_of(client, task_id):
    return client.get(f"/api/tasks/{task_id}").json()["status"]


def test_malice_runs_in_her_container_with_the_task_and_the_rules_in_the_prompt(client, env, docker):
    t = task01(client)
    job = dispatch(client, t["id"]).json()["job"]
    client.post(f"/api/jobs/{job['id']}/approve", headers=HIL)
    assert runner.run_once(kinds=["run_agent"])[0]["state"] == "done"
    argv = docker["args"].read_text()
    assert argv.startswith("exec\nmalice-hermes\ntimeout\n870\n/opt/hermes/.venv/bin/hermes\nchat\n-q\n")
    assert argv.rstrip().endswith("--oneshot\n-Q\n-t\nfile,terminal")
    for piece in ("ssh -o BatchMode=yes usuario@servidor.local", str(env["base"] / "bots-discord"),
                  "git push", "Nunca reinicie", "RESULTADO: OK", t["body"].splitlines()[0]):
        assert piece in argv, piece
    assert "127.0.0.1:9090" not in argv
    assert status_of(client, t["id"]) == "feita"


@pytest.mark.parametrize("output", ["fiz quase tudo\n", "RESULTADO: FALHOU sem acesso ao repositório\n\nsession_id: x\n",
                                    "RESULTADO: OK\nmudei de ideia\nRESULTADO: FALHOU não deu\n"])
def test_malice_without_a_clean_verdict_is_a_failure(client, conn, env, docker, output):
    docker["out"].write_text(output)
    t = task01(client)
    job = dispatch(client, t["id"]).json()["job"]
    client.post(f"/api/jobs/{job['id']}/approve", headers=HIL)
    assert runner.run_once(kinds=["run_agent"])[0]["state"] == "failed"
    error = client.get(f"/api/jobs/{job['id']}").json()["error"]
    assert "RESULTADO" in error
    assert status_of(client, t["id"]) == "aberta"


def test_a_long_task_text_still_fits_the_prompt_limit(client, env, docker):
    task01(client)
    made = client.post("/api/tasks", json={"scope": "projeto", "project": "bots-discord", "title": "grande",
                                           "body": "x" * 40000, "status": "aberta"}, headers=HIL).json()
    res = dispatch(client, made["id"])
    assert res.status_code == 201, res.text
    assert len(res.json()["job"]["payload"]["prompt"]) <= jobs_core.MAX_PROMPT
    assert "[texto cortado]\nTAREFA>>>" in res.json()["job"]["payload"]["prompt"]
    assert "RESULTADO: OK" in res.json()["job"]["payload"]["prompt"]


def failed_once(client, docker, body):
    """Tarefa do servidor que já falhou uma vez, com um relatório longo."""
    made = client.post("/api/tasks", json={"scope": "servidor", "title": "grande", "body": body, "status": "aberta"},
                       headers=HIL).json()
    docker["out"].write_text("RELATORIO\nFEITO:\n- nada\nNAO FEITO:\n" + "- credencial\n" * 60 +
                             "PRECISA DE VOCE:\n- token\nFIM\nRESULTADO: FALHOU sem token\n")
    first = dispatch(client, made["id"]).json()["job"]["id"]
    client.post(f"/api/jobs/{first}/approve", headers=HIL)
    runner.run_once(kinds=["run_agent"])
    return made["id"]


def body_of(prompt):
    return prompt.split("<<<TAREFA\n", 1)[1].split("\nTAREFA>>>", 1)[0]


@pytest.mark.parametrize("size", [6000, 12000])
def test_a_retry_sends_the_whole_task_the_report_and_the_instruction(client, env, docker, size):
    """A maior tarefa real tem 11.734 caracteres: repetir não pode encurtar o pedido nem calar o corte."""
    task_id = failed_once(client, docker, "x" * size)
    res = dispatch(client, task_id, tier="padrao", instruction="y" * 800)
    assert res.status_code == 201, res.text
    prompt = res.json()["job"]["payload"]["prompt"]
    assert body_of(prompt) == "x" * size
    assert "y" * 800 in prompt and "PRECISA DE VOCÊ:\n- token" in prompt
    assert "[texto cortado]" not in prompt and len(prompt) <= jobs_core.MAX_PROMPT
    assert prompt.endswith(api_tasks.MALICE_END)


def test_a_retry_with_a_huge_body_marks_the_cut(client, env, docker):
    task_id = failed_once(client, docker, "x" * 60000)
    prompt = dispatch(client, task_id, instruction="y" * 800).json()["job"]["payload"]["prompt"]
    assert len(prompt) <= jobs_core.MAX_PROMPT
    assert body_of(prompt).endswith("[texto cortado]") and body_of(prompt).count("x") >= api_tasks.BODY_RESERVE


def test_the_previous_report_is_summarized_before_the_task_is_cut(client, conn, env, docker, monkeypatch):
    task_id = failed_once(client, docker, "x" * 1500)
    whole = dispatch(client, task_id).json()["job"]
    client.post(f"/api/jobs/{whole['id']}/reject", headers=HIL)
    limit = len(whole["payload"]["prompt"]) - 200
    monkeypatch.setattr(jobs_core, "MAX_PROMPT", limit)
    prompt = dispatch(client, task_id).json()["job"]["payload"]["prompt"]
    assert body_of(prompt) == "x" * 1500 and len(prompt) <= limit
    assert run_report.SUMMARY_MARK in prompt.split("<<<REPETICAO", 1)[1] and "- token" in prompt
    assert "[texto cortado]" not in prompt
    messages = [json.loads(r[0]).get("message", "") for r in
                conn.execute("SELECT detail_json FROM task_events WHERE task_id = ? ORDER BY id", (task_id,))]
    assert ["resumido" in m for m in messages if "despachada" in m] == [False, False, True]
    jobs = [client.get(f"/api/jobs/{whole['id'] + i}").json()["previous_summarized"] for i in (0, 1)]
    assert jobs == [False, True]


def test_a_task_that_talks_about_the_notice_is_not_mistaken_for_a_summary(client, env, docker):
    task_id = failed_once(client, docker, "texto com " + run_report.SUMMARY_MARK)
    assert not api_tasks.previous_summarized(dispatch(client, task_id).json()["job"]["payload"])


def test_a_task_that_does_not_fit_is_refused_instead_of_sent_empty(client, env, docker, monkeypatch):
    task_id = failed_once(client, docker, "x" * 1500)
    monkeypatch.setattr(jobs_core, "MAX_PROMPT", 3600)
    res = dispatch(client, task_id)
    assert res.status_code == 422 and "não cabe" in res.text


def test_the_prompt_limit_fits_one_process_argument():
    """O agente recebe o prompt como um argumento só; o Linux aceita até 128 KiB, com até 4 bytes por caractere."""
    assert jobs_core.MAX_PROMPT * 4 < 128 * 1024


def test_scheduled_run_waits_for_its_time(client, conn, env, docker):
    t = task01(client)
    when = stamp(timedelta(hours=2))
    job = dispatch(client, t["id"], not_before=when).json()["job"]
    assert job["not_before"] == when
    client.post(f"/api/jobs/{job['id']}/approve", headers=HIL)
    assert runner.run_once(kinds=["run_agent"]) == []
    conn.execute("UPDATE jobs SET not_before = ? WHERE id = ?", (stamp(timedelta(minutes=-1)), job["id"]))
    conn.commit()
    assert runner.run_once(kinds=["run_agent"])[0]["state"] == "done"


def test_a_scheduled_run_can_be_cancelled_after_approval(client, env, docker):
    t = task01(client)
    job = dispatch(client, t["id"], not_before=stamp(timedelta(hours=2))).json()["job"]
    client.post(f"/api/jobs/{job['id']}/approve", headers=HIL)
    res = client.post(f"/api/jobs/{job['id']}/reject", headers=HIL)
    assert res.status_code == 200, res.text
    assert res.json()["state"] == "rejected"


def test_an_approved_run_without_schedule_cannot_be_rejected(client, env, docker):
    t = task01(client)
    job = dispatch(client, t["id"]).json()["job"]
    client.post(f"/api/jobs/{job['id']}/approve", headers=HIL)
    assert client.post(f"/api/jobs/{job['id']}/reject", headers=HIL).status_code == 409


@pytest.mark.parametrize("when", ["ontem", stamp(timedelta(hours=-1)), stamp(timedelta(days=91))])
def test_schedule_must_be_a_future_instant_within_ninety_days(client, env, docker, when):
    t = task01(client)
    assert dispatch(client, t["id"], not_before=when).status_code == 422


def test_malice_never_gets_automatic_approval_nor_a_routine(client, env, docker):
    from server import jobs_core as jc, routines

    assert "malice" not in jc.AGENTS
    assert "malice" not in routines.OWNERS
    t = task01(client)
    assert dispatch(client, t["id"]).json()["job"]["state"] == "requested"


def test_the_verdict_is_read_even_after_a_very_long_output(client, env, docker):
    docker["out"].write_text("linha de saida\n" * 100_000 + "RESULTADO: OK\n\nsession_id: x\n")   # passa de 1 MB
    t = task01(client)
    job = dispatch(client, t["id"]).json()["job"]
    client.post(f"/api/jobs/{job['id']}/approve", headers=HIL)
    assert runner.run_once(kinds=["run_agent"])[0]["state"] == "done"
