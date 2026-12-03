"""Incidentes, decisões, notas e alertas (`events`). Incidente aberto conta no `load` até ser resolvido.

Escrita exige `require_write` e X-Actor válido. O corpo passa pelo `redact` (sem ANSI, NUL ou segredo).
Resolver duas vezes dá 409; evento inexistente dá 404.
"""

from __future__ import annotations

import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from server import derive
from server.collectors import iso
from server.collectors._util import redact
from server.auth import Principal, authorize, require_principal
from server.deps import get_conn, project_row, require_write

router = APIRouter(prefix="/api", tags=["eventos"])

BODY_MAX = 4000
EventKind = Literal["incident", "decision", "note", "alert"]
Severity = Literal["info", "warning", "critical"]
COLS = "e.id, p.slug project, e.ts, e.kind, e.severity, e.body, e.resolved_at"
FROM = "FROM events e LEFT JOIN projects p ON p.id = e.project_id"


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: EventKind
    severity: Severity = "info"
    body: str = Field(min_length=1, max_length=BODY_MAX)
    project: Optional[str] = Field(default=None, pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$")


def _one(conn: sqlite3.Connection, event_id: int) -> Optional[dict]:
    r = conn.execute(f"SELECT {COLS} {FROM} WHERE e.id = ?", (event_id,)).fetchone()
    return dict(r) if r else None


@router.post("/events", status_code=201, dependencies=[Depends(require_write)], summary="Registra um evento")
def create_event(body: EventIn, principal: Principal = Depends(require_principal),
                 conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    authorize(conn, principal, "editar", "servidor")
    text = redact(body.body).strip()
    if not text:
        raise HTTPException(status_code=422, detail="corpo vazio")
    project_id = project_row(conn, body.project)["id"] if body.project else None
    cur = conn.execute("INSERT INTO events (project_id, ts, kind, severity, body) VALUES (?,?,?,?,?)",
                       (project_id, iso(derive._utcnow()), body.kind, body.severity, text))
    conn.commit()
    return _one(conn, cur.lastrowid)


@router.post("/events/{event_id}/resolve", dependencies=[Depends(require_write)], summary="Resolve um evento")
def resolve_event(event_id: int = Path(ge=1, le=2 ** 62), principal: Principal = Depends(require_principal),
                  conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    authorize(conn, principal, "editar", "servidor")
    cur = conn.execute("UPDATE events SET resolved_at = ? WHERE id = ? AND resolved_at IS NULL",
                       (iso(derive._utcnow()), event_id))
    conn.commit()
    ev = _one(conn, event_id)
    if ev is None:
        raise HTTPException(status_code=404, detail="evento não encontrado")
    if cur.rowcount == 0:
        raise HTTPException(status_code=409, detail="evento já resolvido")
    return ev


@router.get("/events", summary="Eventos (mais recentes primeiro); open=1 só os abertos")
def list_events(open_: bool = Query(default=False, alias="open"), kind: Optional[EventKind] = None,
                project: Optional[str] = Query(default=None, pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$"),
                limit: int = Query(default=100, ge=1, le=500),
                conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    where, args = [], []
    if open_:
        where.append("e.resolved_at IS NULL")
    if kind:
        where.append("e.kind = ?")
        args.append(kind)
    if project:
        where.append("e.project_id = ?")
        args.append(project_row(conn, project)["id"])
    sql = f"SELECT {COLS} {FROM}" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY e.id DESC LIMIT ?"
    rows = conn.execute(sql, (*args, limit)).fetchall()
    return {"sampled_at": iso(derive._utcnow()), "events": [dict(r) for r in rows]}
