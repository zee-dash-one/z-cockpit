"""Contexto do agente: a chamada única que o agente faz antes de editar um projeto.

GET /api/agent/context?project=<slug>

Devolve acesso ao projeto, tarefas abertas (do projeto e do servidor), decisões, PRDs vigentes,
memória de mudanças, saúde do servidor e as permissões do autor (X-Actor).

Permissões ainda não são aplicadas nas rotas de escrita (decisão do Hil: travar depois).
Aqui elas só são informadas, para o agente saber o que pode fazer.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, Header, Query

from server.api_docs import current_docs
from server.api_memory import memory_snapshot
from server.deps import actor_from, get_conn, project_row

router = APIRouter(prefix="/api/agent", tags=["agente"])

OPEN_STATUSES = ("proposta", "aberta", "em_andamento")
ALL_ACTIONS = ["criar", "concluir", "editar"]
MEMORY_IN_CONTEXT = 10

RULES = [
    "Antes de editar qualquer arquivo do projeto, consulte este contexto.",
    "Mudança em segurança, dados, funcionamento de serviços ou acessos precisa de tarefa: "
    "crie se tiver a ação 'criar'; senão, proponha (status 'proposta').",
    "Ajuste pequeno (estilo, texto, planos, testes, documentação auxiliar) não precisa de tarefa.",
    "Depois de merge na main, push relevante, homologação ou produção, registre a mudança em "
    "POST /api/projects/{slug}/changes.",
    "Se a resposta do registro trouxer needs_summary=true, quem concluiu a tarefa escreve o resumo em "
    "POST /api/projects/{slug}/changes/summaries.",
]


def _rag(row: sqlite3.Row) -> str:
    if row["is_active"] and not (row["next_action"] or "").strip():
        return "red"
    if row["parking_lot"]:
        return "yellow"
    return "green"


def _tasks(conn: sqlite3.Connection, project_id: Optional[int]) -> list[dict]:
    marks = ",".join("?" * len(OPEN_STATUSES))
    if project_id is None:
        rows = conn.execute(
            f"SELECT * FROM tasks WHERE scope = 'servidor' AND status IN ({marks}) ORDER BY code", OPEN_STATUSES
        ).fetchall()
    else:
        rows = conn.execute(
            f"SELECT * FROM tasks WHERE scope = 'projeto' AND project_id = ? AND status IN ({marks}) ORDER BY code",
            (project_id, *OPEN_STATUSES),
        ).fetchall()
    return [
        {"id": r["id"], "code": r["code"], "title": r["title"], "status": r["status"], "priority": r["priority"],
         "depends_on": json.loads(r["depends_on"]) if r["depends_on"] else []}
        for r in rows
    ]


def permissions(conn: sqlite3.Connection, actor: str, project_id: int) -> dict:
    """Ações do autor no projeto e no servidor, a partir das concessões ativas."""
    if actor == "hil":
        full = {a: True for a in ALL_ACTIONS}
        return {"actor": actor, "is_owner": True, "known_agent": True,
                "project": full, "servidor": full, "enforced": False}

    agent = conn.execute("SELECT * FROM agents WHERE slug = ? AND revoked_at IS NULL", (actor,)).fetchone()
    project_actions: set[str] = set()
    server_actions: set[str] = set()
    ssh_key_ref = None
    if agent is not None:
        ssh_key_ref = agent["ssh_key_ref"]
        grants = conn.execute(
            "SELECT scope, project_id, actions FROM agent_grants WHERE agent_id = ? AND revoked_at IS NULL",
            (agent["id"],),
        ).fetchall()
        for g in grants:
            try:
                acts = {a for a in json.loads(g["actions"] or "[]") if a in ALL_ACTIONS}
            except json.JSONDecodeError:
                acts = set()
            if g["scope"] == "servidor":
                server_actions |= acts
            elif g["project_id"] is None or g["project_id"] == project_id:
                project_actions |= acts
    return {
        "actor": actor,
        "is_owner": False,
        "known_agent": agent is not None,
        "ssh_key_ref": ssh_key_ref,
        "project": {a: a in project_actions for a in ALL_ACTIONS},
        "servidor": {a: a in server_actions for a in ALL_ACTIONS},
        "enforced": False,
    }


@router.get("/context", summary="Contexto do agente para um projeto")
def agent_context(
    project: str = Query(description="slug do projeto"),
    x_actor: Optional[str] = Header(default=None),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    actor = actor_from(x_actor)
    p = project_row(conn, project)
    access = conn.execute("SELECT * FROM project_access WHERE project_id = ?", (p["id"],)).fetchone()
    decisions = conn.execute(
        "SELECT title, path, decided_at FROM decisions WHERE project_id = ? ORDER BY decided_at DESC", (p["id"],)
    ).fetchall()
    memory = memory_snapshot(conn, p["id"], MEMORY_IN_CONTEXT)
    return {
        "project": {
            "slug": p["slug"], "name": p["name"], "category": p["category"], "stage": p["stage"],
            "is_active": bool(p["is_active"]), "parking_lot": bool(p["parking_lot"]),
            "next_action": p["next_action"], "review_at": p["review_at"], "rag": _rag(p),
        },
        "access": None if access is None else {
            "local_path": access["local_path"], "git_remote": access["git_remote"],
            "default_branch": access["default_branch"], "is_git": bool(access["is_git"]),
        },
        "tasks": {"project": _tasks(conn, p["id"]), "servidor": _tasks(conn, None)},
        "decisions": [dict(d) for d in decisions],
        "docs": current_docs(conn, p["id"]),
        "memory": {
            "latest_summary": memory["summaries"][0] if memory["summaries"] else None,
            "recent_changes": memory["changes"],
            "full_count": memory["full_count"],
            "needs_summary": memory["needs_summary"],
        },
        "server_health": {"state": "sem coleta", "sampled_at": None,
                          "note": "coletores ainda não existem (tarefa 02)"},
        "permissions": permissions(conn, actor, p["id"]),
        "rules": RULES,
    }
