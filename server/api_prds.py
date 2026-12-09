"""PRDs por projeto: UMA fonte, os docs do `.docs/` (índice do zk), ver .docs/fonte-unica.md.

Um PRD é um doc que tem a tag `prd` no cabeçalho e cujo pai não tem a tag (as seções de um PRD, que vivem em filhos,
não viram PRDs à parte). Texto e versões são os do doc: ler e editar na tela Conhecimento; o histórico é o do git.
Só leitura aqui; a escrita passa pela gestão de docs (proposta, aprovação, executor `z-cockpit-docs-writer`).
"""

from __future__ import annotations

import json
import sqlite3

from fastapi import APIRouter, Depends

from server.collectors import iso
from server.deps import get_conn, project_row
from server import jobs_core as jc
from server.taskref import doc_url

PRD_TAG = "prd"
router = APIRouter(prefix="/api/projects/{slug}/prds", tags=["prd"])


def _tags(raw) -> list:
    try:
        v = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [t for t in v if isinstance(t, str)] if isinstance(v, list) else []


def tagged_docs(conn: sqlite3.Connection, project_id: int, tag: str) -> list[dict]:
    """Docs do projeto com a tag, sem o corpo e sem as seções: um doc cujo pai tem a tag não entra (é parte do pai).
    Única regra para PRD e para Prompt (e qualquer outra lista de docs por tag)."""
    proj_row = conn.execute("SELECT slug FROM projects WHERE id = ?", (project_id,)).fetchone()
    slug = proj_row["slug"] if proj_row else None
    rows = conn.execute(
        "SELECT doc_id, path, title, summary, status, updated, tokens, tags_json, parent_id FROM knowledge_docs "
        "WHERE project_id = ? AND doc_id IS NOT NULL ORDER BY path", (project_id,)).fetchall()
    tagged = {r["doc_id"] for r in rows if tag in _tags(r["tags_json"])}
    sections: dict[str, int] = {}
    for r in rows:
        if r["parent_id"]:
            sections[r["parent_id"]] = sections.get(r["parent_id"], 0) + 1
    return [{"id": r["doc_id"], "title": r["title"], "summary": r["summary"], "status": r["status"], "updated": r["updated"],
             "tokens": r["tokens"], "path": r["path"], "sections": sections.get(r["doc_id"], 0), "url": doc_url(r["doc_id"], project=slug)}
            for r in rows if r["doc_id"] in tagged and r["parent_id"] not in tagged]


def prd_list(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    """PRDs do projeto: os docs com a tag `prd`."""
    return tagged_docs(conn, project_id, PRD_TAG)


@router.get("", summary="PRDs do projeto (docs com a tag prd no .docs/, sem o corpo)")
def list_prds(slug: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    p = project_row(conn, slug)
    return {"sampled_at": iso(jc.utcnow()), "project": slug, "prds": prd_list(conn, p["id"])}
