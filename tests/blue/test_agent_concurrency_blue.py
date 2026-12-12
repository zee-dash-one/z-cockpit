"""Quem pode rodar junto: agentes diferentes em projetos diferentes, até o limite global. Só segura o mesmo agente
(uma tarefa por vez por agente) ou o mesmo projeto (uma tarefa por vez por projeto; servidor conta como um só)."""

from __future__ import annotations

import json

import pytest

from server import routines, runner
from server.collectors import iso
from server import jobs_core as jc


@pytest.fixture
def pids(conn):
    out = {}
    for slug in ("alpha", "beta", "gama"):
        conn.execute("INSERT OR IGNORE INTO projects (slug, name) VALUES (?, ?)", (slug, slug))
        out[slug] = conn.execute("SELECT id FROM projects WHERE slug = ?", (slug,)).fetchone()[0]
    conn.commit()
    return out


def job(conn, agent, project_id, state="approved", n=[0]):
    n[0] += 1
    now = iso(jc.utcnow())
    cur = conn.execute(
        "INSERT INTO jobs (project_id, kind, summary, payload_json, state, requested_by, requested_at, approved_by, approved_at) "
        "VALUES (?, 'run_agent', ?, ?, ?, 'hil', ?, 'hil', ?)",
        (project_id, f"t{n[0]}", json.dumps({"agent": agent, "tier": "light", "prompt": "x"}), state, now, now))
    conn.commit()
    return cur.lastrowid


def claimed(conn):
    row = runner.claim(conn, ["run_agent"])
    return row["id"] if row else None


def test_different_agent_in_a_different_project_runs_together(conn, pids):
    running = job(conn, "opencode", pids["alpha"], "running")
    other = job(conn, "malice", pids["beta"])
    assert claimed(conn) == other and running


def test_same_project_waits_even_with_another_agent(conn, pids):
    job(conn, "opencode", pids["alpha"], "running")
    same_project = job(conn, "claude", pids["alpha"])
    assert claimed(conn) is None
    conn.execute("UPDATE jobs SET state='done' WHERE state='running'")
    conn.commit()
    assert claimed(conn) == same_project


def test_same_agent_waits_even_in_another_project(conn, pids):
    job(conn, "opencode", pids["alpha"], "running")
    same_agent = job(conn, "opencode", pids["beta"])
    assert claimed(conn) is None
    conn.execute("UPDATE jobs SET state='done' WHERE state='running'")
    conn.commit()
    assert claimed(conn) == same_agent


def test_a_blocked_job_does_not_hold_the_ones_behind_it(conn, pids):
    job(conn, "opencode", pids["alpha"], "running")
    blocked = job(conn, "claude", pids["alpha"])         # mesmo projeto: espera
    free = job(conn, "malice", pids["beta"])             # entrou depois, mas pode rodar
    assert claimed(conn) == free
    assert conn.execute("SELECT state FROM jobs WHERE id=?", (blocked,)).fetchone()[0] == "approved"


def test_server_tasks_without_a_project_run_one_at_a_time(conn, pids):
    job(conn, "opencode", None, "running")
    server_two = job(conn, "claude", None)
    project_job = job(conn, "malice", pids["alpha"])
    assert claimed(conn) == project_job                  # projeto segue livre
    assert claimed(conn) is None                         # segundo de servidor espera
    assert server_two


def test_global_limit_still_applies(conn, pids):
    routines.set_settings(conn, {**routines.get_settings(conn), "max_agent_jobs": 2}, actor="hil")
    job(conn, "opencode", pids["alpha"], "running")
    job(conn, "claude", pids["beta"], "running")
    job(conn, "malice", pids["gama"])
    assert claimed(conn) is None                         # 2 de 2 vagas ocupadas


def test_default_allows_five_agents_at_once(conn):
    assert routines.get_settings(conn)["max_agent_jobs"] == 5


# ------------------------------------------------------------------ motivo de não estar rodando (sempre escrito)

def reason(conn, jid):
    return runner.wait_reason(conn, conn.execute("SELECT * FROM jobs WHERE id = ?", (jid,)).fetchone())


def test_reason_says_why_a_job_is_not_running(conn, pids):
    waiting_approval = job(conn, "codex", pids["alpha"], "requested")
    assert "aprovação" in reason(conn, waiting_approval)
    free = job(conn, "codex", pids["alpha"])
    assert "próximo disparo" in reason(conn, free)                       # nada segura: entra em até 1 minuto
    running = job(conn, "opencode", pids["beta"], "running")
    same_agent = job(conn, "opencode", pids["gama"])
    text = reason(conn, same_agent)
    assert "opencode" in text and "uma tarefa por vez" in text and "agente" in text
    same_project = job(conn, "claude", pids["beta"])
    text = reason(conn, same_project)
    assert "projeto beta" in text and "opencode" in text and "por projeto" in text
    routines.set_settings(conn, {**routines.get_settings(conn), "max_agent_jobs": 1}, actor="hil")
    other = job(conn, "malice", pids["alpha"])
    assert "1 de 1" in reason(conn, other) and running


def test_reason_for_a_scheduled_job_and_non_waiting_states(conn, pids):
    later = job(conn, "codex", pids["alpha"])
    conn.execute("UPDATE jobs SET not_before = '2999-01-01T00:00:00Z' WHERE id = ?", (later,))
    conn.commit()
    assert "Agendada" in reason(conn, later)
    done = job(conn, "codex", pids["alpha"], "done")
    assert reason(conn, done) is None


def test_the_api_carries_the_reason_for_queued_jobs_only(client, conn, pids):
    job(conn, "opencode", pids["alpha"], "running")
    queued = job(conn, "malice", pids["alpha"])
    jobs = {j["id"]: j for j in client.get("/api/jobs").json()["jobs"]}
    assert "projeto alpha" in jobs[queued]["wait_reason"]
    assert all(j["wait_reason"] is None for j in jobs.values() if j["state"] not in ("approved", "requested"))
