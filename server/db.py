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


def busy_timeout_ms() -> int:
    try:
        return max(0, min(int(os.environ.get("COCKPIT_BUSY_TIMEOUT_MS", "5000")), 60000))
    except ValueError:
        return 5000


def connect(path: str | None = None) -> sqlite3.Connection:
    busy_ms = busy_timeout_ms()
    conn = sqlite3.connect(path or db_path(), timeout=busy_ms / 1000, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {busy_ms}")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


# Colunas acrescentadas depois que o banco de produção já existia.
# Cada item: (tabela, coluna, definição). Aplicadas antes do schema, porque o schema cria
# índices que dependem delas.
COLUMN_MIGRATIONS = [
    ("agent_grants", "scope", "TEXT NOT NULL DEFAULT 'projetos'"),
    ("agent_grants", "actions", "TEXT NOT NULL DEFAULT '[]'"),
    ("project_links", "internal", "INTEGER NOT NULL DEFAULT 0"),
    ("jobs", "error", "TEXT"),
    ("jobs", "confirm_hash", "TEXT"),
    ("jobs", "confirm_expires_at", "TEXT"),
    ("databases", "monitor", "TEXT NOT NULL DEFAULT 'full'"),
    ("tasks", "assigned_to", "TEXT"),
    ("collect_requests", "net_target_id", "INTEGER REFERENCES net_targets(id) ON DELETE CASCADE"),
    ("secrets", "last_used_at", "TEXT"),
    ("jobs", "routine_run_id", "INTEGER"),
    ("jobs", "heartbeat_at", "TEXT"),
]
DROPPED_INDEXES = ["uq_grant_active"]  # substituído por uq_grant_active_scope


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


# Tabelas descartadas (plano 09, fase 1): o desenho antigo de agendamento (`schedules`, `alerts` com `schedule_id`).
# Só saem se VAZIAS; com dado, ficam para o Hil decidir. `alerts` volta na fase 2 com outro formato (sem
# `schedule_id`), e esta rotina não toca nela.


def _empty(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def _drop_old_tables(conn: sqlite3.Connection) -> None:
    alerts = _columns(conn, "alerts")
    if "schedule_id" in alerts and _empty(conn, "alerts"):
        conn.execute("DROP TABLE alerts")
        alerts = set()
    if _columns(conn, "schedules") and "schedule_id" not in alerts and _empty(conn, "schedules"):
        conn.execute("DROP TABLE schedules")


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
        _drop_old_tables(conn)
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
