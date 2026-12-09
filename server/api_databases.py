"""Bancos de dados registrados (ver .docs/bancos.md). Nenhum handler abre banco de projeto, executa comando ou varre disco.

- GET    /api/databases: registro + último db_stats + sinal de cada banco.
- GET    /api/databases/{id}: as últimas 48 amostras e o crescimento em 24h.
- POST   /api/databases: só o dono humano. Valida o caminho e o cabeçalho SQLite no registro.
- DELETE /api/databases/{id}: só o dono humano (não toca no arquivo).
- POST   /api/databases/{id}/check: só grava `collect_requests`; o timer executa. `editar` no projeto do banco,
  ou só o dono se o banco não tem projeto.
"""

from __future__ import annotations

import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from server import derive, thresholds
from server.auth import Principal, authorize, require_human_owner, require_principal
from server.collectors import iso, parse_iso
from server.dbreg import RegError, add_database, remove_database
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api", tags=["bancos"])

HISTORY = 48


class DatabaseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: Optional[str] = Field(default=None, max_length=1024)
    engine: Literal["sqlite", "d1", "convex", "supabase", "postgres", "outro"] = "sqlite"
    label: Optional[str] = Field(default=None, max_length=80)
    project: Optional[str] = Field(default=None, pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$")
    scope: Literal["production", "staging", "local", "dev", "test"] = "local"
    role: Optional[Literal["app", "queue", "cache", "analytics", "auth"]] = None
    critical: bool = False
    budget_mb: Optional[int] = Field(default=None, ge=1, le=10_000_000)
    monitor: Literal["full", "metadata"] = "full"


def _row(conn: sqlite3.Connection, db_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM databases WHERE id = ?", (db_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="banco não encontrado")
    return row


def _items(conn: sqlite3.Connection) -> list[dict]:
    now = derive._utcnow()
    states = derive.collector_states(conn, now)
    return derive.database_items(conn, states, thresholds.load(conn))


@router.get("/databases", summary="Bancos registrados com o último db_stats e o sinal")
def list_databases(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    items = _items(conn)
    worst_item = max((i for i in items if i["level"] in derive.RANK), key=lambda i: derive.RANK[i["level"]], default=None)
    return {"sampled_at": iso(derive._utcnow()), "count": len(items), "worst_id": worst_item["id"] if worst_item else None,
            "databases": items}


@router.get("/databases/{db_id}", summary="Histórico (48 amostras) e crescimento em 24h")
def get_database(db_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    row = _row(conn, db_id)
    item = next(i for i in _items(conn) if i["id"] == row["id"])
    rows = conn.execute(
        "SELECT ts, ok, error, size_bytes, wal_bytes, shm_bytes, page_count, freelist_count, journal_mode, "
        "table_count, open_ms, quick_check_ok FROM db_stats WHERE database_id = ? ORDER BY id DESC LIMIT ?",
        (db_id, HISTORY)).fetchall()
    history = [dict(r) for r in reversed(rows)]
    return {**item, "history": history, "growth_24h": _growth_24h(history)}


def _open_ro(row: sqlite3.Row) -> sqlite3.Connection:
    if row["engine"] != "sqlite" or not row["path"]:
        raise HTTPException(status_code=400, detail="Leitura de tabelas disponível apenas para bancos SQLite.")
    try:
        conn = sqlite3.connect(f"file:{row['path']}?mode=ro", uri=True, timeout=2.0)
        conn.row_factory = sqlite3.Row
        return conn
    except sqlite3.Error as exc:
        raise HTTPException(status_code=503, detail=f"Não foi possível abrir o banco em leitura: {exc}")


@router.get("/databases/{db_id}/tables", summary="Lista tabelas de um banco SQLite em modo leitura")
def list_database_tables(db_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    row = _row(conn, db_id)
    ro = _open_ro(row)
    try:
        tables = [r[0] for r in ro.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()]
        return {"id": db_id, "label": row["label"], "tables": tables}
    finally:
        ro.close()


@router.get("/databases/{db_id}/tables/{table_name}", summary="Lê linhas de uma tabela SQLite em modo leitura")
def read_database_table(db_id: int, table_name: str, limit: int = 200, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    row = _row(conn, db_id)
    ro = _open_ro(row)
    try:
        exists = ro.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name = ? AND name NOT LIKE 'sqlite_%'",
            (table_name,),
        ).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Tabela não encontrada.")
        safe = '"' + table_name.replace('"', '""') + '"'
        cur = ro.execute(f"SELECT * FROM {safe} LIMIT ?", (max(1, min(limit, 500)),))
        cols = [d[0] for d in cur.description] if cur.description else []
        rows = []
        for r in cur.fetchall():
            rows.append({
                c: (f"<blob {len(v)} bytes>" if isinstance(v, (bytes, bytearray)) else v)
                for c, v in zip(cols, r)
            })
        return {"id": db_id, "table": table_name, "columns": cols, "rows": rows}
    finally:
        ro.close()


def _total(r: dict) -> int:
    return (r["size_bytes"] or 0) + (r["wal_bytes"] or 0) + (r["shm_bytes"] or 0)


def _growth_24h(history: list[dict]) -> Optional[dict]:
    """Variação do tamanho total entre a última amostra boa e a mais antiga dentro das 24h anteriores a ela."""
    good = [r for r in history if r["ok"] and r["size_bytes"] is not None and parse_iso(r["ts"])]
    if len(good) < 2:
        return None
    last = good[-1]
    t_last = parse_iso(last["ts"])
    base = next((r for r in good[:-1] if 0 < (t_last - parse_iso(r["ts"])).total_seconds() <= 86400), None)
    if base is None:
        return None
    span = int((t_last - parse_iso(base["ts"])).total_seconds())
    if span < 3600:
        return None
    delta = _total(last) - _total(base)
    return {"bytes": delta, "pct": round(100.0 * delta / _total(base), 2) if _total(base) else None, "span_s": span}


@router.post("/databases", status_code=201, dependencies=[Depends(require_write)],
             summary="Registra um banco (só o dono humano)")
def create_database(body: DatabaseBody, principal: Principal = Depends(require_human_owner),
                    conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    try:
        rec = add_database(conn, path=body.path, engine=body.engine, label=body.label, project=body.project,
                           scope=body.scope, role=body.role, critical=body.critical, budget_mb=body.budget_mb,
                           monitor=body.monitor)
    except RegError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))
    return rec


@router.delete("/databases/{db_id}", dependencies=[Depends(require_write)], summary="Remove do registro (só o dono humano)")
def delete_database(db_id: int, principal: Principal = Depends(require_human_owner),
                    conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    _row(conn, db_id)
    remove_database(conn, db_id)
    return {"id": db_id, "removed": True}


@router.post("/databases/{db_id}/check", status_code=202, dependencies=[Depends(require_write)],
             summary="Pede uma coleta com quick_check desse banco")
def request_check(db_id: int, principal: Principal = Depends(require_principal),
                  conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    row = _row(conn, db_id)
    if row["project_id"] is not None:
        authorize(conn, principal, "editar", "projetos", row["project_id"])
    elif not principal.is_owner:
        raise HTTPException(status_code=403, detail="banco sem projeto: só o dono humano pede check")
    if row["engine"] != "sqlite":
        raise HTTPException(status_code=422, detail="só banco SQLite é monitorado")
    conn.execute("BEGIN IMMEDIATE")
    try:
        dup = conn.execute("SELECT id FROM collect_requests WHERE collector = 'sqlite' AND database_id = ? "
                           "AND state = 'requested' ORDER BY id LIMIT 1", (db_id,)).fetchone()
        if dup is not None:
            conn.rollback()
            return {"id": dup["id"], "database_id": db_id, "state": "requested", "deduped": True}
        cur = conn.execute("INSERT INTO collect_requests (collector, database_id, requested_by) VALUES ('sqlite', ?, ?)",
                           (db_id, principal.id))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return {"id": cur.lastrowid, "database_id": db_id, "state": "requested", "deduped": False}
