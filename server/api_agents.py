"""Cadastro de agentes e concessões (ver .docs/cerebro.md).

- Toda permissão é do Hil primeiro. Agentes recebem e perdem concessão.
- O token do agente é gerado aqui, devolvido UMA vez e guardado só como sha256.
- Concessão: scope 'projetos' (um projeto, ou todos com project vazio) ou 'servidor';
  actions: subconjunto de criar, concluir, editar. Sem 'criar', o agente só propõe.
- Revogar não apaga: grava revoked_at, e o histórico fica na tabela.

Toda escrita aqui é só do humano `hil` autenticado (require_human_owner): agente nenhum se concede
nada, nem revoga outro. A leitura segue COCKPIT_AUTH_READS.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from server import jobs_core as jc
from server import run_grants
from server.auth import Principal, require_human_owner
from server.deps import ACTOR_RE, get_conn, now_utc, project_row, require_write

router = APIRouter(tags=["agentes"])

RESERVED_SLUGS = {"hil", "runs", "overview"}  # runs/overview são rotas da visão Agentes
Action = Literal["criar", "concluir", "editar"]


def _new_token() -> tuple[str, str]:
    token = "zc_" + secrets.token_urlsafe(32)
    return token, hashlib.sha256(token.encode()).hexdigest()


class AgentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(description="letras minúsculas, números e hífen; é o X-Actor do agente")
    name: str = Field(min_length=2, max_length=80)
    ssh_key_ref: Optional[str] = Field(default=None, max_length=120, description="nome da chave, nunca o material")
    default_grants: Literal["all", "none"] = Field(
        default="all",
        description="'all' (padrão, decisão do Hil): concessão projetos-todos e servidor, com criar, concluir e editar. "
                    "'none': sem concessões (o agente só propõe). O PADRÃO VAI MUDAR para 'none'.")

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str) -> str:
        v = v.strip().lower()
        if not ACTOR_RE.match(v) or v in RESERVED_SLUGS:
            raise ValueError("slug inválido (letras minúsculas, números e hífen; 'hil', 'runs' e 'overview' são reservados)")
        return v


class AgentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=2, max_length=80)
    ssh_key_ref: Optional[str] = Field(default=None, max_length=120)


class GrantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent: str
    scope: Literal["projetos", "servidor"] = "projetos"
    project: Optional[str] = Field(default=None, description="slug; vazio = todos os projetos (só no escopo projetos)")
    actions: list[Action] = Field(default_factory=list)


class GrantPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actions: list[Action]


def _agent_row(conn: sqlite3.Connection, slug: str, active_only: bool = False) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM agents WHERE slug = ?", (slug,)).fetchone()
    if row is None or (active_only and row["revoked_at"]):
        raise HTTPException(status_code=404, detail="agente não encontrado ou revogado")
    return row


def _grant_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "agent": row["agent_slug"],
        "scope": row["scope"],
        "project": row["project_slug"],
        "actions": json.loads(row["actions"] or "[]"),
        "granted_by": row["granted_by"],
        "granted_at": row["granted_at"],
        "revoked_at": row["revoked_at"],
    }


GRANT_SELECT = (
    "SELECT g.*, a.slug AS agent_slug, p.slug AS project_slug FROM agent_grants g "
    "JOIN agents a ON a.id = g.agent_id LEFT JOIN projects p ON p.id = g.project_id"
)


def _agent_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    grants = conn.execute(GRANT_SELECT + " WHERE g.agent_id = ? AND g.revoked_at IS NULL ORDER BY g.id",
                          (row["id"],)).fetchall()
    return {
        "slug": row["slug"],
        "name": row["name"],
        "ssh_key_ref": row["ssh_key_ref"],
        "created_at": row["created_at"],
        "revoked_at": row["revoked_at"],
        "grants": [_grant_dict(g) for g in grants],
    }


def _dedupe(actions: list[str]) -> str:
    order = ["criar", "concluir", "editar"]
    return json.dumps([a for a in order if a in set(actions)])


# ---------------------------------------------------------------- agentes

@router.get("/api/agents", summary="Listar agentes e concessões ativas")
def list_agents(include_revoked: bool = False, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    sql = "SELECT * FROM agents" + ("" if include_revoked else " WHERE revoked_at IS NULL") + " ORDER BY slug"
    return {"agents": [_agent_dict(conn, r) for r in conn.execute(sql).fetchall()]}


@router.get("/api/agents/{slug}", summary="Ler um agente")
def get_agent(slug: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return _agent_dict(conn, _agent_row(conn, slug))


@router.post("/api/agents", status_code=201, summary="Cadastrar agente (o token aparece só nesta resposta)",
             dependencies=[Depends(require_write)])
def create_agent(body: AgentIn, _owner: Principal = Depends(require_human_owner),
                 conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    actor = _owner.id
    if conn.execute("SELECT 1 FROM users WHERE username = ?", (body.slug,)).fetchone():
        raise HTTPException(status_code=409, detail="já existe usuário humano com esse nome")
    token, digest = _new_token()
    try:
        conn.execute("INSERT INTO agents (slug, name, token_hash, ssh_key_ref) VALUES (?, ?, ?, ?)",
                     (body.slug, body.name, digest, body.ssh_key_ref))
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="já existe agente com esse slug")
    if body.default_grants == "all":
        agent_id = conn.execute("SELECT id FROM agents WHERE slug = ?", (body.slug,)).fetchone()["id"]
        everything = _dedupe(["criar", "concluir", "editar"])
        for scope in ("projetos", "servidor"):
            conn.execute("INSERT INTO agent_grants (agent_id, project_id, granted_by, scope, actions) "
                         "VALUES (?, NULL, ?, ?, ?)", (agent_id, actor, scope, everything))
    conn.commit()
    return {"agent": _agent_dict(conn, _agent_row(conn, body.slug)), "token": token,
            "note": "Guarde o token agora. Ele não é mostrado de novo."}


@router.patch("/api/agents/{slug}", summary="Alterar nome ou chave SSH", dependencies=[Depends(require_write)])
def patch_agent(slug: str, body: AgentPatch, _owner: Principal = Depends(require_human_owner),
                conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    row = _agent_row(conn, slug, active_only=True)
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="nenhum campo para alterar")
    sets = ", ".join(f"{k} = ?" for k in changes)
    conn.execute(f"UPDATE agents SET {sets} WHERE id = ?", (*changes.values(), row["id"]))
    conn.commit()
    return _agent_dict(conn, _agent_row(conn, slug))


@router.post("/api/agents/{slug}/token", summary="Trocar o token (o novo aparece só nesta resposta)",
             dependencies=[Depends(require_write)])
def rotate_token(slug: str, _owner: Principal = Depends(require_human_owner),
                 conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    row = _agent_row(conn, slug, active_only=True)
    token, digest = _new_token()
    conn.execute("UPDATE agents SET token_hash = ? WHERE id = ?", (digest, row["id"]))
    conn.commit()
    return {"agent": slug, "token": token, "note": "O token anterior deixou de valer. Guarde o novo agora."}


@router.delete("/api/agents/{slug}", summary="Revogar agente e todas as concessões dele",
               dependencies=[Depends(require_write)])
def revoke_agent(slug: str, _owner: Principal = Depends(require_human_owner),
                 conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    row = _agent_row(conn, slug, active_only=True)
    now = now_utc()
    conn.execute("UPDATE agents SET revoked_at = ? WHERE id = ?", (now, row["id"]))
    n = conn.execute("UPDATE agent_grants SET revoked_at = ? WHERE agent_id = ? AND revoked_at IS NULL",
                     (now, row["id"])).rowcount
    # permissão de execução (tarefa 40) cai junto, e os jobs pré-aprovados não iniciados são rejeitados
    _, jobs_rejected = run_grants.revoke(conn, slug, _owner.id, jc.utcnow())
    conn.commit()
    return {"agent": slug, "revoked_at": now, "grants_revoked": n, "jobs_rejected": jobs_rejected}


# ---------------------------------------------------------------- concessões

@router.get("/api/grants", summary="Listar concessões")
def list_grants(agent: Optional[str] = None, project: Optional[str] = None, include_revoked: bool = False,
                conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    sql, args = GRANT_SELECT + " WHERE 1=1", []
    if not include_revoked:
        sql += " AND g.revoked_at IS NULL"
    if agent:
        sql += " AND a.slug = ?"
        args.append(agent)
    if project:
        sql += " AND p.slug = ?"
        args.append(project)
    return {"grants": [_grant_dict(r) for r in conn.execute(sql + " ORDER BY g.id", args).fetchall()]}


@router.post("/api/grants", status_code=201, summary="Conceder", dependencies=[Depends(require_write)])
def create_grant(body: GrantIn, _owner: Principal = Depends(require_human_owner),
                 conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    actor = _owner.id
    agent = _agent_row(conn, body.agent, active_only=True)
    if body.scope == "servidor" and body.project:
        raise HTTPException(status_code=422, detail="concessão de servidor não tem projeto")
    project_id = project_row(conn, body.project)["id"] if body.project else None
    try:
        cur = conn.execute(
            "INSERT INTO agent_grants (agent_id, project_id, granted_by, scope, actions) VALUES (?, ?, ?, ?, ?)",
            (agent["id"], project_id, actor, body.scope, _dedupe(body.actions)),
        )
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409,
                            detail="já existe concessão ativa para esse agente, escopo e projeto; use PATCH para mudar as ações")
    conn.commit()
    return _grant_dict(conn.execute(GRANT_SELECT + " WHERE g.id = ?", (cur.lastrowid,)).fetchone())


@router.patch("/api/grants/{grant_id}", summary="Mudar as ações de uma concessão",
              dependencies=[Depends(require_write)])
def patch_grant(grant_id: int, body: GrantPatch, _owner: Principal = Depends(require_human_owner),
                conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    row = conn.execute("SELECT * FROM agent_grants WHERE id = ? AND revoked_at IS NULL", (grant_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="concessão não encontrada ou revogada")
    conn.execute("UPDATE agent_grants SET actions = ? WHERE id = ?", (_dedupe(body.actions), grant_id))
    conn.commit()
    return _grant_dict(conn.execute(GRANT_SELECT + " WHERE g.id = ?", (grant_id,)).fetchone())


@router.delete("/api/grants/{grant_id}", summary="Revogar uma concessão", dependencies=[Depends(require_write)])
def revoke_grant(grant_id: int, _owner: Principal = Depends(require_human_owner),
                 conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    n = conn.execute("UPDATE agent_grants SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                     (now_utc(), grant_id)).rowcount
    if not n:
        raise HTTPException(status_code=404, detail="concessão não encontrada ou já revogada")
    conn.commit()
    return {"grant": grant_id, "revoked": True}
