"""Coleta sob demanda e estado dos coletores.

POST /api/sync só grava um pedido em `collect_requests`; quem executa é o timer de coletores
(server/collect.py). Nenhum handler aqui executa comando, abre rede ou lê arquivo de projeto.
"""

from __future__ import annotations

import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict

from server import derive
from server.collectors import iso, parse_iso
from server.auth import Principal, require_principal
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api", tags=["coleta"])

CollectorName = Literal["all", "git", "http", "tls", "docker", "todo", "adr", "quotas", "backups", "notificacoes", "infra", "knowledge", "rede", "trafego", "vault", "ninerouter"]


class SyncBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    collector: CollectorName = "all"


@router.post("/sync", status_code=202, dependencies=[Depends(require_write)], summary="Pede uma coleta")
def sync(body: Optional[SyncBody] = None, principal: Principal = Depends(require_principal),
         conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    body = body or SyncBody()
    actor = principal.id
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT id FROM collect_requests WHERE collector = ? AND state = 'requested' AND database_id IS NULL AND net_target_id IS NULL "
            "ORDER BY id LIMIT 1",
            (body.collector,)).fetchone()
        if row is not None:
            conn.rollback()
            return {"id": row["id"], "collector": body.collector, "state": "requested", "deduped": True}
        cur = conn.execute("INSERT INTO collect_requests (collector, requested_by) VALUES (?, ?)",
                           (body.collector, actor))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return {"id": cur.lastrowid, "collector": body.collector, "state": "requested", "deduped": False}


@router.get("/collect/status", summary="Estado de cada coletor")
def collect_status(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    now = derive._utcnow()
    states = derive.collector_states(conn, now)
    pending = conn.execute(
        "SELECT COUNT(*) n, MIN(requested_at) oldest FROM collect_requests WHERE state IN ('requested', 'running')"
    ).fetchone()
    oldest = parse_iso(pending["oldest"]) if pending["oldest"] else None
    return {
        "sampled_at": iso(now),
        "collectors": list(states.values()),
        "pending_requests": pending["n"],
        "oldest_pending_age_s": None if oldest is None else int(max(0, (now - oldest).total_seconds())),
    }
