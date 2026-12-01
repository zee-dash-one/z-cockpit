"""Conexão SQLite (WAL) e migração idempotente do schema.

O caminho do banco vem de COCKPIT_DB. Padrão de produção: /opt/data/z-cockpit/cockpit.db.
"""

from __future__ import annotations

import os
import re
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
    ("tasks", "kind", "TEXT NOT NULL DEFAULT 'tarefa'"),
    ("tasks", "parent_id", "INTEGER REFERENCES tasks(id) ON DELETE CASCADE"),
    ("tasks", "routine_id", "INTEGER REFERENCES routines(id) ON DELETE SET NULL"),
    ("collect_requests", "net_target_id", "INTEGER REFERENCES net_targets(id) ON DELETE CASCADE"),
    ("secrets", "last_used_at", "TEXT"),
    ("jobs", "routine_run_id", "INTEGER"),
    ("jobs", "heartbeat_at", "TEXT"),
    ("jobs", "not_before", "TEXT"),
    ("jobs", "report_json", "TEXT"),                 # relatório final do agente (run_report.py)
    ("deploys", "env", "TEXT"),
    ("deploys", "commit_sha", "TEXT"),
    ("deploys", "job_id", "INTEGER"),
    ("git_state", "main_commit", "TEXT"),
    ("knowledge_docs", "doc_id", "TEXT"),
    ("knowledge_docs", "doc_kind", "TEXT"),
    ("knowledge_docs", "summary", "TEXT"),
    ("knowledge_docs", "tags_json", "TEXT"),
    ("knowledge_docs", "parent_id", "TEXT"),
    ("knowledge_docs", "status", "TEXT"),
    ("knowledge_docs", "updated", "TEXT"),
    ("knowledge_docs", "tokens", "INTEGER"),
    ("knowledge_docs", "sha256", "TEXT"),
    ("knowledge_docs", "issues_json", "TEXT"),
    ("knowledge_docs", "child_order", "INTEGER"),
    ("executors", "tiers_json", "TEXT"),
    ("tasks", "awaiting_mode", "TEXT"),
    ("tasks", "delegated_from_id", "INTEGER REFERENCES tasks(id) ON DELETE SET NULL"),
    ("tasks", "delegated_by_job_id", "INTEGER REFERENCES jobs(id) ON DELETE SET NULL"),
    ("tasks", "unlocked_at", "TEXT"),
    ("alerts", "task_id", "INTEGER"),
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
    # PRDs agora são docs do `.docs/` (fonte única): a tabela das versões antigas sai se estiver vazia; com dado, fica.
    if _columns(conn, "project_docs") and _empty(conn, "project_docs"):
        conn.execute("DROP TABLE project_docs")
    alerts = _columns(conn, "alerts")
    if "schedule_id" in alerts and _empty(conn, "alerts"):
        conn.execute("DROP TABLE alerts")
        alerts = set()
    elif "schedule_id" in alerts:
        # alerts antiga com dado: guarda com outro nome (o Hil decide) e libera o nome para a tabela da fase 2.
        # Os índices antigos vão junto com a tabela renomeada; o nome deles fica livre se colidir.
        for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'alerts' "
                                    "AND sql IS NOT NULL").fetchall():
            conn.execute(f'DROP INDEX IF EXISTS "{name}"')
        conn.execute("ALTER TABLE alerts RENAME TO alerts_legacy_v1")
        return
    if _columns(conn, "schedules") and "schedule_id" not in alerts and _empty(conn, "schedules") \
            and not _columns(conn, "alerts_legacy_v1"):
        conn.execute("DROP TABLE schedules")


def _table_sql(conn: sqlite3.Connection, table: str) -> str:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()
    return row[0] if row and row[0] else ""


def _rebuild_check(conn: sqlite3.Connection, table: str, marker: str) -> None:
    """Uma CHECK não muda com CREATE TABLE IF NOT EXISTS: recria a tabela (mesmos ids e colunas) com a definição do
    schema quando o banco ainda não conhece o valor `marker`. Os índices e triggers da tabela somem com ela e voltam
    no `executescript` do schema, que roda logo depois.

    Usada em `routines.action_kind` (fase 2: `resumo_diario`) e `jobs.kind` (gestão dos docs: `docs_write`).
    """
    old = _table_sql(conn, table)
    if not old or marker in old:
        return
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    m = re.search(rf"CREATE TABLE IF NOT EXISTS {table} \((.*?)\n\);", schema, re.S)
    if m is None:
        raise RuntimeError(f"schema.sql sem a tabela {table}")
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
    collist = ", ".join(cols)
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(f"CREATE TABLE {table}_rebuild ({m.group(1)}\n)")
        conn.execute(f"INSERT INTO {table}_rebuild ({collist}) SELECT {collist} FROM {table}")
        conn.execute(f"DROP TABLE {table}")
        conn.execute(f"ALTER TABLE {table}_rebuild RENAME TO {table}")
        bad = conn.execute("PRAGMA foreign_key_check").fetchall()
        if bad:
            raise RuntimeError(f"chave estrangeira quebrada ao recriar {table}")
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _rebuild_routines_check(conn: sqlite3.Connection) -> None:
    _rebuild_check(conn, "routines", "'resumo_diario'")


def _rebuild_jobs_check(conn: sqlite3.Connection) -> None:
    _rebuild_check(conn, "jobs", "'script'")


def _rebuild_tasks_check(conn: sqlite3.Connection) -> None:
    _rebuild_check(conn, "tasks", "'aguardando'")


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
        _rebuild_routines_check(conn)
        _rebuild_jobs_check(conn)
        _rebuild_tasks_check(conn)
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
