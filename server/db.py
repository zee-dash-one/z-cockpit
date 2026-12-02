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


# Colunas acrescentadas depois que o banco de produção já existia.
# Cada item: (tabela, coluna, definição). Aplicadas antes do schema, porque o schema cria
# índices que dependem delas.
COLUMN_MIGRATIONS = [
    ("agent_grants", "scope", "TEXT NOT NULL DEFAULT 'projetos'"),
    ("agent_grants", "actions", "TEXT NOT NULL DEFAULT '[]'"),
]
DROPPED_INDEXES = ["uq_grant_active"]  # substituído por uq_grant_active_scope


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def migrate(path: str | None = None) -> None:
    """Aplica as migrações de coluna e depois db/schema.sql. Seguro para rodar em toda subida."""
    conn = connect(path)
    try:
        for table, column, definition in COLUMN_MIGRATIONS:
            existing = _columns(conn, table)
            if existing and column not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        for index in DROPPED_INDEXES:
            conn.execute(f"DROP INDEX IF EXISTS {index}")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
