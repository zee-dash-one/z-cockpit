"""Azuis da ação `despachar_tarefas` (plano 09; era o cron da tarefa 40, fase 3): pega tarefas prontas e cria jobs
pelo caminho da permissão. Mesmas regras e asserções do cron antigo."""

from __future__ import annotations

import json

import pytest

from tests.taskcronkit import add_job, add_task, dispatch, jobs, make_grant


@pytest.fixture
def env(tmp_path, monkeypatch):
    base = tmp_path / "repos"
    (base / "alpha").mkdir(parents=True)
    (base / "beta").mkdir()
    monkeypatch.setenv("COCKPIT_REPOS_BASE", str(base))
    return base


def test_ready_task_with_grant_creates_approved_job(conn, env):
    make_grant(conn)
    tid = add_task(conn)
    res = dispatch()
    assert len(res["created"]) == 1
    (row, payload), = jobs(conn, tid)
    assert row["state"] == "approved" and row["approved_by"] == "permissão:codex"
    assert row["requested_by"] == "rotina:despachar_tarefas"
    assert payload["agent"] == "codex" and payload["tier"] == "light" and payload["cwd_project"] == "alpha"
    assert payload["prompt"].startswith("Você foi designado para a tarefa alpha#01")


def test_audit_trail_in_task_events_and_events(conn, env):
    make_grant(conn)
    tid = add_task(conn)
    dispatch()
    ev = conn.execute("SELECT actor, action, detail_json FROM task_events WHERE task_id = ?", (tid,)).fetchall()
    assert len(ev) == 1 and ev[0]["actor"] == "rotina:despachar_tarefas"
    detail = json.loads(ev[0]["detail_json"])
    assert detail["approved_by"] == "permissão:codex" and detail["source"] == "rotina" and detail["job_id"]
    assert conn.execute("SELECT COUNT(*) FROM events WHERE body LIKE '%aprovado pela permissão #%'").fetchone()[0] == 1


def test_assigned_to_stays_and_a_dispatched_task_is_in_progress(conn, env):
    make_grant(conn)
    tid = add_task(conn)
    dispatch()
    t = conn.execute("SELECT status, assigned_to FROM tasks WHERE id = ?", (tid,)).fetchone()
    assert (t["status"], t["assigned_to"]) == ("em_andamento", "codex")     # esperando ou rodando: em andamento


def test_no_grant_creates_nothing(conn, env):
    add_task(conn)
    res = dispatch()
    assert res["created"] == [] and jobs(conn) == []
    assert res["skipped"][0]["reason"] == "sem permissão vigente"


def test_repo_outside_list_creates_requested(conn, env):
    make_grant(conn, repos=["beta"])
    tid = add_task(conn)
    dispatch()
    (row, _), = jobs(conn, tid)
    assert row["state"] == "requested" and row["approved_by"] is None


def test_idempotent(conn, env):
    make_grant(conn)
    tid = add_task(conn)
    dispatch()
    res = dispatch()
    assert res["created"] == [] and len(jobs(conn, tid)) == 1


def test_limit_per_run_then_rest_next_run(conn, env):
    make_grant(conn)
    for _ in range(7):
        add_task(conn)
    assert len(dispatch(max_jobs=5)["created"]) == 5
    assert len(dispatch(max_jobs=5)["created"]) == 2
    assert len(jobs(conn)) == 7


def test_priority_order(conn, env):
    make_grant(conn)
    low = add_task(conn, priority="baixa")
    none = add_task(conn)
    high = add_task(conn, priority="alta")
    res = dispatch(max_jobs=2)
    assert [c["task_id"] for c in res["created"]] == [high, none]
    assert jobs(conn, low) == []


def test_tier_heavy_only_for_high_priority_and_permission(conn, env):
    make_grant(conn)
    alta = add_task(conn, priority="alta")
    media = add_task(conn, priority="media")
    dispatch()
    assert jobs(conn, alta)[0][1]["tier"] == "heavy"
    assert jobs(conn, media)[0][1]["tier"] == "light"


def test_high_priority_falls_back_to_light_when_permission_excludes_heavy(conn, env):
    make_grant(conn, tiers=["light"])
    tid = add_task(conn, priority="alta")
    dispatch()
    (row, payload), = jobs(conn, tid)
    assert payload["tier"] == "light" and row["state"] == "approved"


def test_dependencies_done_ready_not_done_waits(conn, env):
    make_grant(conn)
    add_task(conn, code="01", status="feita", assigned_to=None)
    add_task(conn, code="02", status="aberta", assigned_to=None)
    ok = add_task(conn, code="03", depends_on=["01"])
    blocked = add_task(conn, code="04", depends_on=["01", "02"])
    dispatch()
    assert len(jobs(conn, ok)) == 1 and jobs(conn, blocked) == []


def test_server_task_with_free_repos(conn, env):
    make_grant(conn)
    tid = add_task(conn, project=None)
    dispatch()
    (row, payload), = jobs(conn, tid)
    assert row["state"] == "approved" and "cwd_project" not in payload


def test_pauses_agent_after_three_failures_and_logs(conn, env):
    make_grant(conn)
    old = add_task(conn, status="feita", assigned_to=None)
    for h in (3, 2, 1):
        add_job(conn, old, "failed", ended_ago_hours=h, requested_ago_hours=h + 1)
    tid = add_task(conn)
    res = dispatch()
    assert res["created"] == [] and jobs(conn, tid) == []
    assert res["paused_agents"] == ["codex"]
    assert conn.execute("SELECT COUNT(*) FROM pipeline_events WHERE kind = 'dispatch.agent_paused' AND agent = 'codex'").fetchone()[0] == 1
    dispatch()          # o evento não se repete a cada execução
    assert conn.execute("SELECT COUNT(*) FROM pipeline_events WHERE kind = 'dispatch.agent_paused' AND agent = 'codex'").fetchone()[0] == 1


def test_success_among_last_three_does_not_pause(conn, env):
    make_grant(conn)
    old = add_task(conn, status="feita", assigned_to=None)
    add_job(conn, old, "failed", ended_ago_hours=3, requested_ago_hours=4)
    add_job(conn, old, "failed", ended_ago_hours=2, requested_ago_hours=3)
    add_job(conn, old, "done", ended_ago_hours=1, requested_ago_hours=2)
    tid = add_task(conn)
    assert len(dispatch()["created"]) == 1 and len(jobs(conn, tid)) == 1


def test_failures_of_other_agent_do_not_pause(conn, env):
    make_grant(conn)
    old = add_task(conn, status="feita", assigned_to=None)
    for h in (3, 2, 1):
        add_job(conn, old, "failed", agent="gemini", ended_ago_hours=h, requested_ago_hours=h + 1)
    add_task(conn)
    assert len(dispatch()["created"]) == 1
