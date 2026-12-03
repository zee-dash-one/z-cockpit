"""PRDs e especificações por projeto (ver .docs/cerebro.md e .docs/glossario.md).

- PRDs ficam no cockpit e são preservados; os .docs/ dos repos são auxiliares.
- O conteúdo de uma versão não muda: mudar o texto é criar uma nova versão.
- Só uma versão vigente por projeto e tipo. Tornar uma versão vigente marca a anterior
  como 'substituido', apontando para a nova (superseded_by).
"""

from __future__ import annotations

import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from server.auth import Principal, authorize, require_principal
from server.deps import get_conn, project_row, require_write

router = APIRouter(prefix="/api/projects/{slug}/docs", tags=["prd"])

Kind = Literal["prd", "spec"]
Status = Literal["rascunho", "vigente", "substituido"]


class DocIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Kind = "prd"
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=10, max_length=500_000, description="markdown")
    status: Literal["rascunho", "vigente"] = "rascunho"


class DocPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["vigente", "substituido"]


def _doc_dict(row: sqlite3.Row, with_body: bool = True) -> dict:
    d = {
        "id": row["id"],
        "kind": row["kind"],
        "title": row["title"],
        "version": row["version"],
        "status": row["status"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
        "superseded_by": row["superseded_by"],
    }
    if with_body:
        d["body"] = row["body"]
    return d


def _doc_row(conn: sqlite3.Connection, project_id: int, doc_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM project_docs WHERE id = ? AND project_id = ?", (doc_id, project_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="documento não encontrado")
    return row


def _make_current(conn: sqlite3.Connection, project_id: int, kind: str, doc_id: int) -> None:
    conn.execute(
        "UPDATE project_docs SET status = 'substituido', superseded_by = ? "
        "WHERE project_id = ? AND kind = ? AND status = 'vigente' AND id != ?",
        (doc_id, project_id, kind, doc_id),
    )
    conn.execute("UPDATE project_docs SET status = 'vigente', superseded_by = NULL WHERE id = ?", (doc_id,))


def current_docs(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    """Versões vigentes (sem o corpo). Usado pelo contexto do agente."""
    rows = conn.execute(
        "SELECT * FROM project_docs WHERE project_id = ? AND status = 'vigente' ORDER BY kind", (project_id,)
    ).fetchall()
    return [_doc_dict(r, with_body=False) for r in rows]


@router.get("", summary="Listar PRDs e especificações (sem o corpo)")
def list_docs(
    slug: str,
    kind: Optional[Kind] = None,
    status: Optional[Status] = None,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    project = project_row(conn, slug)
    sql, args = "SELECT * FROM project_docs WHERE project_id = ?", [project["id"]]
    if kind:
        sql += " AND kind = ?"
        args.append(kind)
    if status:
        sql += " AND status = ?"
        args.append(status)
    sql += " ORDER BY kind, version DESC"
    return {"project": slug, "docs": [_doc_dict(r, with_body=False) for r in conn.execute(sql, args).fetchall()]}


@router.get("/{doc_id}", summary="Ler uma versão, com o corpo")
def get_doc(slug: str, doc_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    project = project_row(conn, slug)
    return _doc_dict(_doc_row(conn, project["id"], doc_id))


@router.post("", status_code=201, summary="Criar uma nova versão", dependencies=[Depends(require_write)])
def create_doc(
    slug: str,
    body: DocIn,
    principal: Principal = Depends(require_principal),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    actor = principal.id
    project = project_row(conn, slug)
    authorize(conn, principal, "editar", "projetos", project["id"])
    version = conn.execute(
        "SELECT COALESCE(MAX(version), 0) + 1 FROM project_docs WHERE project_id = ? AND kind = ?",
        (project["id"], body.kind),
    ).fetchone()[0]
    cur = conn.execute(
        "INSERT INTO project_docs (project_id, kind, title, version, status, body, created_by) "
        "VALUES (?, ?, ?, ?, 'rascunho', ?, ?)",
        (project["id"], body.kind, body.title, version, body.body, actor),
    )
    if body.status == "vigente":
        _make_current(conn, project["id"], body.kind, cur.lastrowid)
    conn.commit()
    return _doc_dict(_doc_row(conn, project["id"], cur.lastrowid))


@router.patch("/{doc_id}", summary="Mudar o status de uma versão", dependencies=[Depends(require_write)])
def patch_doc(
    slug: str,
    doc_id: int,
    body: DocPatch,
    principal: Principal = Depends(require_principal),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    project = project_row(conn, slug)
    authorize(conn, principal, "editar", "projetos", project["id"])
    row = _doc_row(conn, project["id"], doc_id)
    if body.status == "vigente":
        _make_current(conn, project["id"], row["kind"], doc_id)
    else:
        if row["status"] != "vigente":
            raise HTTPException(status_code=409, detail="só a versão vigente pode ser marcada como substituída")
        conn.execute("UPDATE project_docs SET status = 'substituido' WHERE id = ?", (doc_id,))
    conn.commit()
    return _doc_dict(_doc_row(conn, project["id"], doc_id))
