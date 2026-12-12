"""Prompts por projeto: UMA fonte, os docs do `.docs/` com a tag `prompt` (mesma regra dos PRDs, ver api_prds.tagged_docs).

O texto e as versões são os do doc: o Hil lê e edita na tela Conhecimento (editor de documento; o histórico é o do git) e
quem roda (esteira, runner, despacho) lê o próprio doc na hora de usar, por `prompt_store`. Aqui só a lista, sem corpo.
"""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from server import jobs_core as jc
from server.api_prds import tagged_docs
from server.collectors import iso
from server.deps import get_conn

PROMPT_TAG = "prompt"
router = APIRouter(prefix="/api/prompts", tags=["prompt"])


def prompt_groups(conn: sqlite3.Connection) -> list[dict]:
    """[{project, name, prompts: [...]}] só dos projetos que têm prompt, em ordem alfabética do slug."""
    out = []
    for p in conn.execute("SELECT id, slug, name FROM projects ORDER BY slug").fetchall():
        items = tagged_docs(conn, p["id"], PROMPT_TAG)
        if items:
            out.append({"project": p["slug"], "name": p["name"] or p["slug"], "prompts": items})
    return out


@router.get("", summary="Prompts de todos os projetos (docs com a tag prompt no .docs/, sem o corpo)")
def list_prompts(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    groups = prompt_groups(conn)
    return {"sampled_at": iso(jc.utcnow()), "groups": groups, "count": sum(len(g["prompts"]) for g in groups)}
