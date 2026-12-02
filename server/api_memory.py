"""Memória de mudanças por projeto (ver .docs/cerebro.md).

- Depois de merge na main, push relevante, homologação ou produção, o agente registra a mudança.
- Ficam completos os 30 registros mais recentes. Acima disso, o agente que concluiu a tarefa
  escreve um resumo dos mais antigos; os registros resumidos passam a apontar para o resumo.
- Tudo fica só no cockpit; nada vai para os repos.
"""

from __future__ import annotations

import sqlite3
from typing import Literal, Optional, Union

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from server.auth import Principal, authorize, require_principal
from server.deps import get_conn, now_utc, project_row, require_write

router = APIRouter(prefix="/api/projects/{slug}", tags=["memória"])

FULL_LIMIT = 30  # registros completos mantidos antes do resumo (decisão do Hil)


class ChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    occurred_at: Optional[str] = Field(default=None, description="ISO 8601; padrão: agora (UTC)")
    env: Literal["repo", "homol", "prod"]
    kind: Literal["merge", "push", "deploy", "outro"]
    ref: Optional[str] = Field(default=None, max_length=200, description="commit, tag ou versão")
    what_changed: str = Field(min_length=3, max_length=4000)
    why: Optional[str] = Field(default=None, max_length=4000)
    files: Optional[Union[list[str], str]] = Field(default=None, description="lista ou texto separado por vírgula")
    verification: Optional[str] = Field(default=None, max_length=4000)
    pending: Optional[str] = Field(default=None, max_length=4000)


class SummaryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=10, max_length=20000, description="resumo dos registros mais antigos")


def _change_dict(row: sqlite3.Row) -> dict:
    files = row["files"]
    return {
        "id": row["id"],
        "occurred_at": row["occurred_at"],
        "env": row["env"],
        "kind": row["kind"],
        "ref": row["ref"],
        "what_changed": row["what_changed"],
        "why": row["why"],
        "files": [f.strip() for f in files.split(",") if f.strip()] if files else [],
        "verification": row["verification"],
        "pending": row["pending"],
        "actor": row["actor"],
        "recorded_at": row["recorded_at"],
        "summarized": row["summary_id"] is not None,
    }


def _summary_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "covers_from": row["covers_from"],
        "covers_to": row["covers_to"],
        "covers_count": row["covers_count"],
        "body": row["body"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
    }


def _full_count(conn: sqlite3.Connection, project_id: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM project_changes WHERE project_id = ? AND summary_id IS NULL", (project_id,)
    ).fetchone()[0]


def memory_snapshot(conn: sqlite3.Connection, project_id: int, limit: int = FULL_LIMIT) -> dict:
    """Resumos (mais novo primeiro) e registros completos (mais novo primeiro). Usado também pelo contexto do agente."""
    summaries = conn.execute(
        "SELECT * FROM project_memory_summaries WHERE project_id = ? ORDER BY covers_to DESC, id DESC",
        (project_id,),
    ).fetchall()
    changes = conn.execute(
        "SELECT * FROM project_changes WHERE project_id = ? AND summary_id IS NULL "
        "ORDER BY occurred_at DESC, id DESC LIMIT ?",
        (project_id, limit),
    ).fetchall()
    full = _full_count(conn, project_id)
    return {
        "full_count": full,
        "full_limit": FULL_LIMIT,
        "needs_summary": full > FULL_LIMIT,
        "summaries": [_summary_dict(r) for r in summaries],
        "changes": [_change_dict(r) for r in changes],
    }


@router.get("/changes", summary="Ler a memória de mudanças do projeto")
def list_changes(
    slug: str,
    limit: int = Query(default=FULL_LIMIT, ge=1, le=200),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    project = project_row(conn, slug)
    return {"project": slug, **memory_snapshot(conn, project["id"], limit)}


@router.post("/changes", status_code=201, summary="Registrar uma mudança", dependencies=[Depends(require_write)])
def add_change(
    slug: str,
    body: ChangeIn,
    principal: Principal = Depends(require_principal),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    actor = principal.id
    project = project_row(conn, slug)
    authorize(conn, principal, "editar", "projetos", project["id"])
    files = body.files
    if isinstance(files, list):
        files = ", ".join(f.strip() for f in files if f.strip()) or None
    cur = conn.execute(
        "INSERT INTO project_changes (project_id, occurred_at, env, kind, ref, what_changed, why, files, "
        "verification, pending, actor) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (project["id"], body.occurred_at or now_utc(), body.env, body.kind, body.ref, body.what_changed,
         body.why, files, body.verification, body.pending, actor),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM project_changes WHERE id = ?", (cur.lastrowid,)).fetchone()
    full = _full_count(conn, project["id"])
    return {"change": _change_dict(row), "full_count": full, "needs_summary": full > FULL_LIMIT}


@router.post("/changes/summaries", status_code=201, summary="Resumir os registros mais antigos",
             dependencies=[Depends(require_write)])
def summarize(
    slug: str,
    body: SummaryIn,
    principal: Principal = Depends(require_principal),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    """Resume todos os registros completos que ficam fora dos 30 mais recentes."""
    actor = principal.id
    project = project_row(conn, slug)
    authorize(conn, principal, "editar", "projetos", project["id"])
    old = conn.execute(
        "SELECT id, occurred_at FROM project_changes WHERE project_id = ? AND summary_id IS NULL "
        "ORDER BY occurred_at DESC, id DESC LIMIT -1 OFFSET ?",
        (project["id"], FULL_LIMIT),
    ).fetchall()
    if not old:
        raise HTTPException(status_code=409, detail=f"nada a resumir: o projeto tem até {FULL_LIMIT} registros completos")
    dates = sorted(r["occurred_at"] for r in old)
    cur = conn.execute(
        "INSERT INTO project_memory_summaries (project_id, covers_from, covers_to, covers_count, body, created_by) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (project["id"], dates[0], dates[-1], len(old), body.body, actor),
    )
    sid = cur.lastrowid
    conn.executemany("UPDATE project_changes SET summary_id = ? WHERE id = ?", [(sid, r["id"]) for r in old])
    conn.commit()
    row = conn.execute("SELECT * FROM project_memory_summaries WHERE id = ?", (sid,)).fetchone()
    return {"summary": _summary_dict(row), "full_count": _full_count(conn, project["id"])}
