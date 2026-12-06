"""Rotas da permissão de execução por agente (tarefa 40). Regras em server/run_grants.py.

- GET    /api/agents/{agent}/run-grant  -> permissão vigente (ou o padrão: não roda sozinho) e histórico
- PUT    /api/agents/{agent}/run-grant  -> troca a permissão (revoga a ativa e grava outra)
- DELETE /api/agents/{agent}/run-grant  -> revoga (efeito imediato; rejeita jobs pré-aprovados não iniciados)

Escrita só do humano `hil` com sessão `local` própria: nem stub, nem sessão emprestada (grant-session),
nem token de agente. Corpo estrito (campos fixos, todos os limites explícitos; null = sem limite), até 16 KB.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from server import jobs_core as jc
from server import run_grants as rg
from server import api_secrets
from server.auth import Principal, require_principal
from server.auth import settings as auth_settings
from server.collectors import iso
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api/agents", tags=["agentes"])

BODY_MAX = 16_384
MAX_REPOS = 200

_MSG = {
    "missing": "campo obrigatório (use null para sem limite)",
    "extra_forbidden": "campo desconhecido",
    "bool_type": "precisa ser true ou false",
    "int_type": "precisa ser um número inteiro",
    "string_type": "precisa ser um texto",
    "list_type": "precisa ser uma lista (ou null)",
    "literal_error": "valor fora da lista permitida",
    "model_type": "precisa ser um objeto JSON",
    "model_attributes_type": "precisa ser um objeto JSON",
    "dict_type": "precisa ser um objeto JSON",
    "too_short": "lista vazia não vale: use null para sem limite",
    "too_long": "lista grande demais",
    "greater_than_equal": "precisa ser pelo menos 1 (para bloquear, use auto_run false)",
    "less_than_equal": "acima do máximo permitido",
}


def _errors_pt(exc: ValidationError) -> list[dict]:
    out = []
    for e in exc.errors(include_input=False, include_url=False):
        field = ".".join(str(p) for p in e["loc"]) or "(corpo)"
        if e["type"] == "value_error":
            msg = str(e.get("msg", "valor inválido")).removeprefix("Value error, ")
        else:
            msg = _MSG.get(e["type"], "valor inválido")
        out.append({"field": field, "message": msg})
    return out[:20]


class RunGrantIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    auto_run: bool
    tiers: Optional[list[Literal["light", "heavy"]]] = Field(min_length=1, max_length=10)
    repos: Optional[list[str]] = Field(min_length=1, max_length=MAX_REPOS)
    daily_limit: Optional[int] = Field(ge=1, le=10_000)
    expires_at: Optional[str] = Field(max_length=40)
    allow_sensitive: bool = False

    @field_validator("repos")
    @classmethod
    def _repos(cls, v: Optional[list[str]]) -> Optional[list[str]]:
        if v is None:
            return v
        for slug in v:
            if not jc.valid_slug(slug):
                raise ValueError(f"slug de repositório inválido: {str(slug)[:80]!r}")
        return sorted(set(v))

    @field_validator("tiers")
    @classmethod
    def _tiers(cls, v: Optional[list[str]]) -> Optional[list[str]]:
        return None if v is None else [t for t in jc.TIERS if t in set(v)]

    @field_validator("expires_at")
    @classmethod
    def _expires(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        try:
            dt = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("data inválida (use ISO 8601 com fuso, ex.: 2026-12-31T23:59:00Z)") from None
        if dt.tzinfo is None:
            raise ValueError("data sem fuso horário (use Z ou ±HH:MM)")
        if dt <= jc.utcnow():
            raise ValueError("validade no passado")
        return iso(dt)


def local_owner_dependency(what: str):
    """Dependência: só o humano `hil` com sessão `local` própria (mesma regra do reveal de segredo).

    Usada pela permissão de execução e pelas rotinas (escrita de rotina, regra e padrões)."""
    def dependency(request: Request, principal: Principal = Depends(require_principal),
                   conn: sqlite3.Connection = Depends(get_conn)) -> Principal:
        if principal.kind != "human" or not principal.is_owner:
            raise HTTPException(status_code=403, detail=f"{what}: só o humano hil altera "
                                                        "(agentes e outros usuários não podem)")
        if auth_settings.mode() != "local" or principal.via != "local":
            raise HTTPException(status_code=403, detail=f"{what} exige autenticação local "
                                                        "(o modo stub não é autenticação)")
        if api_secrets._is_loaned_session(request, conn):
            raise HTTPException(status_code=403, detail=f"sessão emprestada não altera {what}")
        return principal
    return dependency


require_local_owner = local_owner_dependency("permissão de execução")


def _agent(agent: str) -> str:
    if agent not in jc.AGENTS:
        raise HTTPException(status_code=404, detail="agente fora da lista de execução "
                                                    f"({', '.join(jc.AGENTS)})")
    return agent


def _state(conn: sqlite3.Connection, agent: str, history: bool) -> dict:
    row = rg.active_row(conn, agent)
    out: dict = {"agent": agent, "grant": rg.grant_dict(row) if row else None,
                 "default": "não roda sozinho (todo job espera o Hil)",
                 "used_today": rg.used_today(conn, agent, jc.utcnow())}
    if history:
        rows = conn.execute("SELECT * FROM agent_run_grants WHERE agent = ? ORDER BY id DESC LIMIT 50",
                            (agent,)).fetchall()
        out["history"] = [rg.grant_dict(r) for r in rows]
    return out


@router.get("/{agent}/run-grant", summary="Permissão de execução do agente (vigente e histórico)")
def get_run_grant(agent: str, history: bool = True, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return _state(conn, _agent(agent), history)


@router.put("/{agent}/run-grant", dependencies=[Depends(require_write)],
            summary="Definir a permissão de execução (só o hil, sessão local)")
async def put_run_grant(agent: str, request: Request, owner: Principal = Depends(require_local_owner),
                        conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    _agent(agent)
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > BODY_MAX:
        raise HTTPException(status_code=413, detail="corpo grande demais (máximo 16 KB)")
    raw = await request.body()
    if len(raw) > BODY_MAX:
        raise HTTPException(status_code=413, detail="corpo grande demais (máximo 16 KB)")
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError, UnicodeDecodeError):
        raise HTTPException(status_code=422, detail=[{"field": "(corpo)", "message": "JSON inválido"}]) from None
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail=[{"field": "(corpo)", "message": "precisa ser um objeto JSON"}])
    try:
        body = RunGrantIn.model_validate(data)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=_errors_pt(exc)) from None
    if body.repos is not None:
        known = {r["slug"] for r in conn.execute(
            "SELECT slug FROM projects WHERE slug IN (" + ",".join("?" * len(body.repos)) + ")", body.repos)}
        missing = [s for s in body.repos if s not in known]
        if missing:
            raise HTTPException(status_code=422, detail=[{"field": "repos",
                                                          "message": f"projeto não existe: {missing[0]}"}])
    now = jc.utcnow()
    conn.execute("BEGIN IMMEDIATE")
    try:
        _, rejected = rg.revoke(conn, agent, owner.id, now)
        cur = conn.execute(
            "INSERT INTO agent_run_grants (agent, auto_run, tiers_json, repos_json, daily_limit, expires_at, "
            "allow_sensitive, granted_by, granted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (agent, int(body.auto_run), json.dumps(body.tiers) if body.tiers is not None else None,
             json.dumps(body.repos) if body.repos is not None else None, body.daily_limit, body.expires_at,
             int(body.allow_sensitive), owner.id, iso(now)))
        g = rg.grant_dict(conn.execute("SELECT * FROM agent_run_grants WHERE id = ?", (cur.lastrowid,)).fetchone())
        jc.add_event(conn, None, f"{rg.describe(g)} definida por {owner.id}",
                     "warning" if g["auto_run"] else "info")
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return {**_state(conn, agent, history=False), "jobs_rejected": rejected}


@router.delete("/{agent}/run-grant", dependencies=[Depends(require_write)],
               summary="Revogar a permissão de execução (efeito imediato; só o hil, sessão local)")
def delete_run_grant(agent: str, owner: Principal = Depends(require_local_owner),
                     conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    _agent(agent)
    now = jc.utcnow()
    conn.execute("BEGIN IMMEDIATE")
    try:
        n, rejected = rg.revoke(conn, agent, owner.id, now)
        if n == 0:
            conn.rollback()
            raise HTTPException(status_code=404, detail="não há permissão de execução vigente para esse agente")
        jc.add_event(conn, None, f"permissão de execução de {agent} revogada por {owner.id}; "
                     f"{rejected} job(s) pré-aprovado(s) rejeitado(s)", "warning")
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return {**_state(conn, agent, history=False), "revoked": True, "jobs_rejected": rejected}
