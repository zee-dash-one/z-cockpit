"""Rotinas no lugar do cron: script fixo, agente numa tarefa, gatilho por evento e proposta de agente."""

from __future__ import annotations

import json

import pytest

from server import config, routines, runner
from server.collectors import iso
from tests.authkit import add_agent, add_user, bearer, local_mode  # noqa: F401
from tests.routinekit import clock, make_due, make_routine, repos, routine, runs  # noqa: F401
from tests.taskcronkit import add_task, jobs, make_grant


@pytest.fixture
def targets(tmp_path, monkeypatch):
    script = tmp_path / "zerar.sh"
    script.write_text("#!/bin/sh\necho zerado > \"$(dirname \"$0\")/marca\"\n")
    script.chmod(0o755)
    f = tmp_path / "job-targets.json"
    f.write_text(json.dumps({"script": {"zerar": str(script)}}))
    monkeypatch.setenv("COCKPIT_JOB_TARGETS_FILE", str(f))
    return tmp_path


def test_script_routine_runs_the_allowlisted_script_without_agent(conn, clock, targets):
    rid = make_routine(conn, action="script_zcron", params={"script": "zerar"})
    make_due(conn, rid)
    routines.tick()
    (job, payload), = jobs(conn)
    assert (job["kind"], job["state"], payload) == ("script", "approved", {"target": "zerar"})
    out = runner.run_once(kinds=["script"])
    assert out[0]["state"] == "done", jobs(conn)[0][0]["error"]
    assert (targets / "marca").read_text().strip() == "zerado"
    routines.tick()
    assert runs(conn, rid)[0]["state"] == "concluido"


def test_script_limit_grows_with_each_attempt_and_stays_under_the_unit_limit(monkeypatch):
    monkeypatch.setenv("COCKPIT_JOB_TIMEOUT_SCRIPT", "1800")
    assert [config.script_timeout(n) for n in (1, 2, 3, 4)] == [1800, 2700, 3600, 3600]
    monkeypatch.setenv("COCKPIT_JOB_TIMEOUT_SCRIPT", "99999")
    assert config.script_timeout(1) == config.SCRIPT_TIMEOUT_MAX < 3900


def test_script_cut_by_the_limit_runs_again_with_more_time(conn, clock, targets, monkeypatch):
    monkeypatch.setenv("COCKPIT_JOB_TIMEOUT_SCRIPT", "0.4")
    (targets / "zerar.sh").write_text("#!/bin/sh\nexec sleep 20\n")
    rid = make_routine(conn, action="script_zcron", params={"script": "zerar"}, expr="0 0 1 1 *", max_retries=1)
    make_due(conn, rid)
    routines.tick()
    assert runner.run_once(kinds=["script"])[0]["exit_code"] == 124
    routines.tick()
    clock.advance(minutes=2)
    routines.tick()
    assert runner.run_once(kinds=["script"])[0]["exit_code"] == 124
    errors = [r["error"] for r in conn.execute("SELECT error FROM jobs ORDER BY id")]
    assert errors == ["timeout após 0.4s", "timeout após 0.6s"]
    routines.tick()
    assert sorted((r["attempt"], r["state"]) for r in runs(conn, rid)) == [(1, "falhou"), (2, "falhou")]


@pytest.mark.parametrize("code,attempts", [(75, 2), (1, 1)])
def test_only_the_incomplete_exit_code_is_retried(conn, clock, targets, code, attempts):
    (targets / "zerar.sh").write_text(f"#!/bin/sh\necho incompleto\nexit {code}\n")
    rid = make_routine(conn, action="script_zcron", params={"script": "zerar"}, expr="0 0 1 1 *", max_retries=1)
    make_due(conn, rid)
    routines.tick()
    runner.run_once(kinds=["script"])
    routines.tick()
    assert len(runs(conn, rid)) == attempts


def test_script_outside_the_list_fails_without_job(conn, clock, targets):
    rid = make_routine(conn, action="script_zcron", params={"script": "outro"})
    make_due(conn, rid)
    routines.tick()
    assert jobs(conn) == [] and "allowlist" in (routine(conn, rid)["paused_reason"] or runs(conn, rid)[0]["reason"] or
                                                runs(conn, rid)[0]["error"])


def test_agent_routine_dispatches_one_recurring_task_and_it_stays_open(conn, clock, repos):
    make_grant(conn)
    tid = add_task(conn, assigned_to=None)
    conn.execute("UPDATE tasks SET kind = 'recorrente' WHERE id = ?", (tid,))
    conn.commit()
    add_task(conn)                                         # outra tarefa pronta: não pode ser levada junto
    rid = make_routine(conn, action="rodar_agente", params={"agente": "codex", "tier": "light", "tarefa_id": tid})
    make_due(conn, rid)
    routines.tick()
    (job, payload), = jobs(conn)
    assert payload["task_id"] == tid and payload["agent"] == "codex"
    runner._task_status(conn, tid, ("aberta", "em_andamento"), "feita")
    assert conn.execute("SELECT status FROM tasks WHERE id = ?", (tid,)).fetchone()[0] == "aberta"


def test_event_trigger_fires_once_per_event(conn, clock, targets):
    rid = make_routine(conn, trigger="evento", expr="tarefa_aprovada", action="script_zcron",
                       params={"script": "zerar"})
    routines.tick()
    assert runs(conn, rid) == []
    clock.advance(minutes=2)
    conn.execute("INSERT INTO task_events (task_ref, actor, action, ts) VALUES ('alpha#01', 'hil', 'approve', ?)",
                 (iso(clock()),))
    conn.commit()
    routines.tick()
    routines.tick()
    assert len(runs(conn, rid)) == 1


def test_agent_without_edit_permission_can_only_propose_a_disabled_routine(client, conn, local_mode):
    head = bearer(add_agent(conn, "codex"))
    body = {"name": "toda-manha", "owner": "servidor", "enabled": True,
            "trigger": {"kind": "cron", "expr": "0 7 * * *", "timezone": "America/Sao_Paulo"},
            "action": {"kind": "despachar_tarefas", "params": {}}}
    r = client.post("/api/routines/propose", json=body, headers=head)
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    rid = r.json()["id"]
    assert client.post("/api/routines", json={**body, "name": "direta"}, headers=head).status_code == 403
    assert client.patch(f"/api/routines/{rid}", json={"enabled": True}, headers=head).status_code == 403
    assert client.post("/api/routines/propose", json={**body, "name": "sem-token"}).status_code == 401


def test_agent_routine_that_dispatches_nothing_fails_with_the_reason(conn, clock, repos):
    tid = add_task(conn)                                   # sem permissão para o agente
    rid = make_routine(conn, action="rodar_agente", params={"agente": "codex", "tier": "light", "tarefa_id": tid})
    make_due(conn, rid)
    routines.tick()
    run = runs(conn, rid)[0]
    assert jobs(conn) == [] and run["state"] == "falhou", dict(run)
