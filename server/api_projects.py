"""Projetos pela tela: criar (ou cadastrar uma pasta existente) com a sequência padrão de tarefas.

A pasta não é criada aqui: o processo da API não escreve nos repositórios. O executor de agentes prepara a pasta
(`server.scaffold.ensure_project`) logo antes da primeira execução. A tela mostra o estado com `repo`.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from server import scaffold
from server.api_tasks import _event, _now, _ref
from server.auth import Principal, require_human_owner
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api/projects", tags=["projetos"])

PROJECT_SLUG = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
Category = Literal["saas", "game", "bot", "infra", "devocional", "outro"]

# Sequência padrão de todo projeto novo: ideia -> PRD -> tarefas. As tarefas de construção (código 10 em diante)
# nascem do passo 03, como propostas do agente, e o Hil aprova uma a uma.
SEQUENCE = (
    ("01", "Brainstorming: ideia, público e objetivos",
     "**Objetivo:** registrar a ideia do projeto antes de qualquer código.\n\n"
     "Escreva `.docs/brainstorming.md` (com o cabeçalho de `.docs/INDEX.md`) e ponha o link no INDEX:\n\n"
     "- [ ] O problema e para quem é\n- [ ] Objetivos e o que fica de fora (não-objetivos)\n"
     "- [ ] Duas ou três formas de fazer, com prós e contras, e a recomendada\n- [ ] Riscos e perguntas abertas para o Hil\n"
     "- [ ] Use o que já existir na pasta (README, `.todo/`, `.docs/`) como ponto de partida\n- [ ] Commit"),
    ("02", "PRD: o que o MVP entrega",
     "**Objetivo:** transformar o brainstorming em requisitos.\n\nEscreva `.docs/prd.md` (link no INDEX; ponha a tag `prd` no cabeçalho, é ela que faz o doc aparecer como PRD no cockpit):\n\n"
     "- [ ] Escopo do MVP e critérios de pronto\n- [ ] Requisitos funcionais numerados\n"
     "- [ ] Requisitos de segurança e de dados (sem segredos no repositório)\n- [ ] Arquitetura proposta em poucas linhas\n"
     "- [ ] Decisões que dependem do Hil, separadas\n- [ ] Commit"),
    ("03", "Plano de tarefas a partir do PRD",
     "**Objetivo:** quebrar o PRD em tarefas pequenas (cada uma cabe em uma execução de até 15 minutos).\n\n"
     "- [ ] Leia `.docs/prd.md`\n- [ ] Crie cada tarefa no cockpit com `POST /api/tasks` (ver AGENTS.md), códigos a partir de "
     "`10`, com `depends_on` na ordem certa, objetivo e checklist no corpo\n"
     "- [ ] Primeira tarefa de construção: estrutura do projeto e testes rodando\n"
     "- [ ] Registre a lista em `.docs/plano.md`\n- [ ] Commit"),
)
NEXT_ACTION = "Seguir o painel Próximo passo (executar e aprovar a tarefa da vez)"
TODO_NOTE = ("\n\n**A pasta já tem `.todo/`:** converta cada arquivo de `.todo/` em tarefa do cockpit (mesma ordem e "
             "dependências) em vez de inventar outras, e depois mova `.todo/` para `.todo/.done/`. O cockpit passa a ser a "
             "única lista.")


class ProjectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1, max_length=64)
    name: Optional[str] = Field(default=None, max_length=80)
    category: Category = "outro"
    activate: bool = False
    replaces: Optional[str] = Field(default=None, max_length=80)  # ativo que vai para o parking lot


def create_sequence(conn: sqlite3.Connection, project_id: int, slug: str, actor: str, has_todo: bool) -> None:
    now = _now()
    previous = None
    for code, title, body in SEQUENCE:
        if code == "03" and has_todo:
            body += TODO_NOTE
        cur = conn.execute(
            "INSERT INTO tasks (scope, project_id, code, title, status, priority, body, depends_on, origin, "
            "created_at, updated_at) VALUES ('projeto', ?, ?, ?, 'aberta', 'alta', ?, ?, 'sequencia', ?, ?)",
            (project_id, code, title, f"# {title}\n\n{body}", json.dumps([previous] if previous else []), now, now))
        _event(conn, cur.lastrowid, _ref("projeto", slug, code), actor, "create",
               {"message": "sequência padrão do projeto"})
        previous = code


@router.get("/folders", summary="Pastas na base dos repositórios que ainda não são projeto")
def folders(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    known = {r["slug"] for r in conn.execute("SELECT slug FROM projects")}
    every = scaffold.unregistered_folders(set())
    return {"base": scaffold.repos_base(), "folders": [f for f in every if f not in known],
            "registered": [f for f in every if f in known]}


@router.get("/{slug}/repo", summary="Estado da pasta do projeto (preparada ou não)")
def repo(slug: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    if conn.execute("SELECT 1 FROM projects WHERE slug = ?", (slug,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="projeto não encontrado")
    return scaffold.repo_state(slug)


@router.post("", status_code=201, dependencies=[Depends(require_write)],
             summary="Criar projeto (ou cadastrar pasta existente) com a sequência padrão; só o Hil")
def create_project(body: ProjectIn, principal: Principal = Depends(require_human_owner),
                   conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    slug = body.slug.strip()
    if not PROJECT_SLUG.match(slug):
        raise HTTPException(status_code=422, detail="nome da pasta: minúsculas, números, '.', '_' ou '-'")
    try:
        scaffold.project_dir(slug)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if conn.execute("SELECT 1 FROM projects WHERE slug = ?", (slug,)).fetchone():
        raise HTTPException(status_code=409, detail="já existe um projeto com esse nome")
    if body.replaces and conn.execute("SELECT 1 FROM projects WHERE slug = ? AND is_active = 1",
                                      (body.replaces,)).fetchone() is None:
        raise HTTPException(status_code=422, detail="o projeto que sairia dos ativos não está ativo")
    state = scaffold.repo_state(slug)
    active = 1 if body.activate else 0
    cur = conn.execute(
        "INSERT INTO projects (slug, name, category, is_active, parking_lot, next_action, next_action_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (slug, (body.name or slug).strip() or slug, body.category, active, 1 - active,
         NEXT_ACTION, _now()))
    project_id = cur.lastrowid
    # a pasta é o repositório do projeto: o coletor de git passa a acompanhar commits (saúde "último commit")
    conn.execute("INSERT OR IGNORE INTO project_access (project_id, local_path, is_git) VALUES (?, ?, 1)",
                 (project_id, scaffold.project_dir(slug)))
    if active and body.replaces:
        conn.execute("UPDATE projects SET is_active = 0, parking_lot = 1, updated_at = datetime('now') WHERE slug = ?",
                     (body.replaces,))
    create_sequence(conn, project_id, slug, principal.id, state.get("has_todo", False))
    conn.commit()
    from server.app import _projects_with_rag  # noqa: PLC0415 (evita import circular)

    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return {"project": _projects_with_rag(conn, [row])[0], "repo": state}
