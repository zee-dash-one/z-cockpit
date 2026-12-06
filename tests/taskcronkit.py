"""Apoio dos testes da ação `despachar_tarefas` (era o cron da tarefa 40): permissão, tarefa pronta e jobs."""

from __future__ import annotations

import json

from server import jobs_core as jc
from server.collectors import iso


def make_grant(conn, agent="codex", **kw):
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


def add_task(conn, *, project="alpha", code=None, title="Corrigir o login", body="", status="aberta",
             priority=None, depends_on=None, assigned_to="codex"):
    scope = "projeto" if project else "servidor"
    pid = conn.execute("SELECT id FROM projects WHERE slug = ?", (project,)).fetchone()["id"] if project else None
    if code is None:
        n = conn.execute("SELECT COUNT(*) FROM tasks WHERE scope = ? AND project_id IS ?", (scope, pid)).fetchone()[0]
        code = f"{n + 1:02d}" if project else f"S-{n + 1:02d}"
    cur = conn.execute(
        "INSERT INTO tasks (scope, project_id, code, title, status, priority, body, depends_on, assigned_to) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (scope, pid, code, title, status, priority, body, json.dumps(depends_on) if depends_on else None,
         assigned_to))
    conn.commit()
    return cur.lastrowid


def jobs(conn, task_id=None):
    rows = conn.execute("SELECT * FROM jobs ORDER BY id").fetchall()
    out = []
    for r in rows:
        p = json.loads(r["payload_json"])
        if task_id is None or p.get("task_id") == task_id:
            out.append((r, p))
    return out


def add_job(conn, task_id, state, *, agent="codex", ended_ago_hours=0.0, requested_ago_hours=0.0):
    from datetime import timedelta

    now = jc.utcnow()
    payload = {"agent": agent, "tier": "light", "prompt": "x", "project": "alpha", "task_id": task_id,
               "cwd_project": "alpha"}
    cur = conn.execute(
        "INSERT INTO jobs (kind, summary, payload_json, state, requested_by, requested_at, ended_at) "
        "VALUES ('run_agent', 's', ?, ?, 'hil', ?, ?)",
        (json.dumps(payload), state, iso(now - timedelta(hours=requested_ago_hours)),
         iso(now - timedelta(hours=ended_ago_hours)) if state in ("done", "failed", "rejected", "expired") else None))
    conn.commit()
    return cur.lastrowid


def dispatch(max_jobs=5, **kw):
    """Roda a ação `despachar_tarefas` uma vez, com conexão própria (como o tick)."""
    from server import routine_dispatch
    from server.db import connect

    c = connect()
    try:
        return routine_dispatch.run(c, max_jobs=max_jobs, **kw)
    finally:
        c.close()
