"""Dependências compartilhadas pelas rotas: conexão com o banco e trava de escrita."""

from __future__ import annotations

import sqlite3
from typing import Iterator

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
