"""Dependências compartilhadas pelas rotas: conexão com o banco e trava de escrita."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from typing import Iterator, Optional

from fastapi import HTTPException

from server.config import readonly
from server.db import connect


def get_conn() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def require_write() -> None:
    if readonly():
        raise HTTPException(
            status_code=403,
            detail="somente leitura (COCKPIT_READONLY=1)",
        )


ACTOR_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


def actor_from(x_actor: Optional[str]) -> str:
    """Autor declarado no header X-Actor (padrão 'hil'). Ainda não é autenticação."""
    actor = (x_actor or "hil").strip().lower()
    if not ACTOR_RE.match(actor):
        raise HTTPException(status_code=422, detail="X-Actor inválido (use letras, números e hífen)")
    return actor


def project_row(conn: sqlite3.Connection, slug: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM projects WHERE slug = ?", (slug,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="projeto não encontrado")
    return row


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
