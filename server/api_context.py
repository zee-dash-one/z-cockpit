"""Contexto do agente: a chamada única que o agente faz antes de editar um projeto.

GET /api/agent/context?project=<slug>

Devolve acesso ao projeto, tarefas abertas (do projeto e do servidor), decisões, PRDs vigentes,
memória de mudanças, saúde do servidor e as permissões de quem pergunta.

Quem pergunta: `Authorization: Bearer zc_...` (agente) ou a sessão/provedor humano. As permissões são
as mesmas que as rotas de escrita aplicam (`enforced: true`); sem credencial, tudo falso.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, Query

from server import derive
from server.api_prds import prd_list
from server.api_memory import memory_snapshot
from server.auth import Principal, optional_principal
from server.auth.core import permissions_for
from server.taskref import task_ref, task_url
from server.deps import get_conn, project_row

router = APIRouter(prefix="/api/agent", tags=["agente"])

OPEN_STATUSES = ("proposta", "aberta", "aguardando", "em_andamento")
ALL_ACTIONS = ["criar", "concluir", "editar"]
MEMORY_IN_CONTEXT = 10

RULES = [
    "Antes de editar qualquer arquivo do projeto, consulte este contexto.",
    "Mudança em segurança, dados, funcionamento de serviços ou acessos precisa de tarefa: "
    "crie se tiver a ação 'criar'; senão, proponha (status 'proposta').",
    "Ajuste pequeno (estilo, texto, planos, testes, documentação auxiliar) não precisa de tarefa.",
    "Resolva tudo que couber no próprio projeto. Se o objetivo exigir mudança em OUTRO repositório (ou em tarefa de servidor), "
    "commite o seu e declare no relatório uma linha por destino: `DELEGAR:` seguida de "
    "`- projeto: <slug|servidor> | modo: handoff|retomar|paralelo | titulo: ... | detalhe: ...`. O cockpit cria a tarefa lá "
    "e deixa esta `aguardando` (handoff: fecha sozinha quando a delegada terminar; retomar: volta a rodar com o resultado), "
    "exceto em `paralelo`, que não segura esta. "
    "Delegar para o mesmo projeto é recusado; não peça ao Hil para criar tarefa.",
    "Depois de merge na main, push relevante, homologação ou produção, registre a mudança em "
    "POST /api/projects/{slug}/changes.",
    "Ao citar tarefa para o Hil, escreva o campo `ref` completo (ex.: devotio#05) e o `url` dela; nunca só o `code` "
    "(existe em todo projeto) nem o `id` (é interno da API).",
    "Se a resposta do registro trouxer needs_summary=true, quem concluiu a tarefa escreve o resumo em "
    "POST /api/projects/{slug}/changes/summaries.",
    "Skill mora no repositório z-skills (fonte única; aparece em Agentes · Skills). Skill nova ou mudada é feita lá, "
    "com commit e push, não na pasta do agente.",
    "Nada de crontab: agendamento é rotina do cockpit. Para sugerir uma, POST /api/routines/propose (nasce desligada; "
    "o Hil liga na tela Rotinas).",
]


def _tasks(conn: sqlite3.Connection, project_id: Optional[int], assigned_to: Optional[str] = None,
           slug: Optional[str] = None) -> list[dict]:
    marks = ",".join("?" * len(OPEN_STATUSES))
    extra, extra_args = ("", ())
    if assigned_to is not None:
        extra, extra_args = (" AND assigned_to = ?", (assigned_to,))
    if project_id is None:
        rows = conn.execute(
            f"SELECT * FROM tasks WHERE scope = 'servidor' AND status IN ({marks}){extra} ORDER BY code",
            (*OPEN_STATUSES, *extra_args),
        ).fetchall()
    else:
        rows = conn.execute(
            f"SELECT * FROM tasks WHERE scope = 'projeto' AND project_id = ? AND status IN ({marks}){extra} "
            "ORDER BY code",
            (project_id, *OPEN_STATUSES, *extra_args),
        ).fetchall()
    return [
        {"id": r["id"], "ref": task_ref(r["scope"], slug, r["code"]), "url": task_url(task_ref(r["scope"], slug, r["code"])),
         "code": r["code"], "title": r["title"], "status": r["status"], "priority": r["priority"],
         "depends_on": json.loads(r["depends_on"]) if r["depends_on"] else [],
         "assigned_to": r["assigned_to"]}
        for r in rows
    ]


@router.get("/context", summary="Contexto do agente para um projeto")
def agent_context(
    project: str = Query(description="slug do projeto"),
    principal: Optional[Principal] = Depends(optional_principal),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict:
    p = project_row(conn, project)
    access = conn.execute("SELECT * FROM project_access WHERE project_id = ?", (p["id"],)).fetchone()
    decisions = conn.execute(
        "SELECT title, path, decided_at FROM decisions WHERE project_id = ? ORDER BY decided_at DESC", (p["id"],)
    ).fetchall()
    memory = memory_snapshot(conn, p["id"], MEMORY_IN_CONTEXT)
    rag = derive.derive_projects(conn, [p])[0]
    out = {
        "project": {
            "slug": p["slug"], "name": p["name"], "category": p["category"], "stage": p["stage"],
            "is_active": bool(p["is_active"]), "parking_lot": bool(p["parking_lot"]),
            "next_action": p["next_action"], "review_at": p["review_at"], "rag": rag["level"], "rag_detail": rag,
        },
        "access": None if access is None else {
            "local_path": access["local_path"], "git_remote": access["git_remote"],
            "default_branch": access["default_branch"], "is_git": bool(access["is_git"]),
        },
        "tasks": {"project": _tasks(conn, p["id"], slug=p["slug"]), "servidor": _tasks(conn, None)},
        "decisions": [dict(d) for d in decisions],
        "prds": prd_list(conn, p["id"]),   # PRDs = docs do .docs/ com a tag `prd` (fonte única)
        "memory": {
            "latest_summary": memory["summaries"][0] if memory["summaries"] else None,
            "recent_changes": memory["changes"],
            "full_count": memory["full_count"],
            "needs_summary": memory["needs_summary"],
        },
        "server_health": derive.server_health(conn),
        "permissions": permissions_for(conn, principal, p["id"]),
        "rules": RULES,
    }
    if principal is not None and principal.kind == "agent":
        out["assigned_to_me"] = _tasks(conn, p["id"], principal.id, p["slug"]) + _tasks(conn, None, principal.id)
    return out
