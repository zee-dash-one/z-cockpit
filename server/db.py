"""Conexão SQLite (WAL) e migração idempotente do schema.

O caminho do banco vem de COCKPIT_DB. Padrão de produção: /opt/data/z-cockpit/cockpit.db.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "db" / "schema.sql"
DEFAULT_DB = "/opt/data/z-cockpit/cockpit.db"


def db_path() -> str:
    return os.environ.get("COCKPIT_DB", DEFAULT_DB)


def connect(path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or db_path(), timeout=5, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def migrate(path: str | None = None) -> None:
    """Aplica db/schema.sql. Seguro para rodar em toda subida (IF NOT EXISTS)."""
    conn = connect(path)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
