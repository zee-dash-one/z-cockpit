"""Grok Build como executor: só a pedido do Hil, nunca por rotina ou permissão automática."""

from __future__ import annotations

from server import jobs_core as jc
from server import runner
from tests.blue.test_project_flow_blue import HIL, _script, create, env, tasks_of  # noqa: F401  (env é fixture)


def test_grok_runs_headless_in_the_project_folder_when_hil_asks(client, env, monkeypatch):
    args, pwd = env["tmp"] / "grok-args.txt", env["tmp"] / "grok-pwd.txt"
    path = _script(env["tmp"] / "grok", f'printf "%s\\n" "$@" > {args}\npwd -P > {pwd}\necho feito\n')
    monkeypatch.setenv("COCKPIT_GROK", str(path))
    assert create(client).status_code == 201
    task = tasks_of(client, "bots-discord")[0]
    r = client.post(f"/api/tasks/{task['id']}/dispatch", json={"agent": "grok", "tier": "light"}, headers=HIL)
    assert r.status_code == 201, r.text
    assert r.json()["job"]["state"] == "requested"
    client.post(f"/api/jobs/{r.json()['job']['id']}/approve", headers=HIL)
    assert runner.run_once(kinds=["run_agent"])[0]["state"] == "done"
    sent = args.read_text().splitlines()
    assert sent[:4] == ["--always-approve", "--sandbox", "disabled", "-p"]
    assert "Você foi designado para a tarefa" in sent[4]
    assert pwd.read_text().strip() == str(env["base"] / "bots-discord")


def test_a_task_can_be_assigned_to_grok_and_malice_without_registration(client, env):
    assert create(client).status_code == 201
    task = tasks_of(client, "bots-discord")[0]
    for agent in ("grok", "malice"):
        r = client.patch(f"/api/tasks/{task['id']}", json={"assigned_to": agent}, headers=HIL)
        assert r.status_code == 200, r.text


def test_grok_and_malice_stay_out_of_unattended_execution():
    assert jc.ON_REQUEST_AGENTS == ("malice", "grok")
    assert not set(jc.ON_REQUEST_AGENTS) & set(jc.AGENTS)
