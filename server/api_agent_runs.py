"""Visão Agentes (leitura): execuções, falhas 24h, fila e última cota por agente.

Registrado ANTES de api_agents no app: `/api/agents/runs` e `/api/agents/overview` precisam ganhar
de `/api/agents/{slug}`. Por isso os slugs `runs` e `overview` são reservados no cadastro de agentes.
"""

from __future__ import annotations

import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query

from server import derive
from server import jobs_core as jc
from server.collectors import iso
from server.codex_quota import account_is_paid, account_windows, flag_plan_rows, plan_state, without_local_codex
from server.config import host_snapshot_dir
from server.deps import get_conn

router = APIRouter(prefix="/api/agents", tags=["agentes"])

RUN_COLS = ("id, project_id, job_id, agent, model, task, status, started_at, ended_at, tokens_in, tokens_out, "
            "quota_before, quota_after, artifact, error")
RunStatus = Literal["queued", "running", "success", "failed", "awaiting_approval"]


@router.get("/runs", summary="Execuções de agentes (mais recentes primeiro)")
def runs(agent: Optional[str] = Query(default=None, pattern=r"^[a-z0-9][a-z0-9_-]{0,31}$"),
         status: Optional[RunStatus] = None, limit: int = Query(default=50, ge=1, le=200),
         conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    where, args = [], []
    if agent:
        where.append("agent = ?")
        args.append(agent)
    if status:
        where.append("status = ?")
        args.append(status)
    sql = f"SELECT {RUN_COLS} FROM agent_runs" + (" WHERE " + " AND ".join(where) if where else "")
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
    return {"sampled_at": iso(jc.utcnow()), "runs": [dict(r) for r in rows]}


_ROUTER_WORDS = {"ok": "ok", "unknown": "não monitorado", "stale": "parado", "failed": "falhou"}


def _router_status(conn: sqlite3.Connection) -> str:
    """Estado do 9router = estado do coletor `ninerouter` (fonte única; nada de palavra fixa)."""
    return _ROUTER_WORDS.get(derive.collector_states(conn)["ninerouter"]["state"], "não monitorado")


@router.get("/overview", summary="Execuções recentes, falhas 24h, fila e cota")
def overview(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    jc.expire_stale(conn)
    now = jc.utcnow()
    since = iso(now - jc.EXPIRE_AFTER)
    recent = conn.execute(f"SELECT {RUN_COLS} FROM agent_runs ORDER BY id DESC LIMIT 10").fetchall()
    failures = conn.execute(
        "SELECT COUNT(*) FROM agent_runs WHERE status = 'failed' AND julianday(started_at) >= julianday(?)",
        (since,)).fetchone()[0]
    queue = {s: conn.execute("SELECT COUNT(*) FROM jobs WHERE state = ?", (s,)).fetchone()[0]
             for s in ("requested", "approved", "running")}
    quota = _overview_quota(conn, now)
    return {"sampled_at": iso(now), "recent_runs": [dict(r) for r in recent], "failures_24h": failures,
            "codex_windows": account_windows(host_snapshot_dir(), now.timestamp()),
            "codex_paid": account_is_paid(host_snapshot_dir(), now.timestamp()),
            "codex_plan": plan_state(conn, host_snapshot_dir(), now.timestamp()),
            "queue": queue, "quota": quota, "9router": _router_status(conn)}


def _overview_quota(conn: sqlite3.Connection, now) -> list[dict]:
    """Latest daily/weekly/monthly rows, plus Claude official 5h. Closed Claude rows keep the last valid reading."""
    latest = conn.execute(
        "SELECT q.provider, q.window, q.ts, q.used, q.lim, q.reset_at FROM quotas q JOIN "
        "(SELECT provider, window, MAX(id) mid FROM quotas "
        "WHERE window IN ('daily','weekly','monthly') OR (provider IN ('claude:plan','codex:plan') AND window = '5h') "
        "GROUP BY provider, window) m ON m.mid = q.id "
        "ORDER BY q.provider, q.window").fetchall()
    rows = []
    for r in latest:
        if r["used"] is not None:
            rows.append((r, True))
            continue
        if r["provider"] != "claude:plan":
            continue
        prev = conn.execute(
            "SELECT provider, window, ts, used, lim, reset_at FROM quotas "
            "WHERE provider=? AND window=? AND used IS NOT NULL ORDER BY id DESC LIMIT 1",
            (r["provider"], r["window"]),
        ).fetchone()
        if prev is not None:
            rows.append((prev, False))
    kept = without_local_codex([r for r, _ in rows], host_snapshot_dir(), now.timestamp())
    kept_ids = {(r["provider"], r["window"], r["ts"], r["used"]) for r in kept}
    out = []
    for r, available in rows:
        if (r["provider"], r["window"], r["ts"], r["used"]) not in kept_ids:
            continue
        item = dict(r)
        item["available"] = available
        out.append(item)
    return flag_plan_rows(conn, out, host_snapshot_dir(), now.timestamp())
