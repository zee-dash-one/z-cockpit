"""Resolução do principal e autorização das rotas de escrita.

Fluxo de `resolve_principal`:
  1. Veio `Authorization: Bearer`? Então SÓ vale o token de agente (inválido = 401, sem cair no cookie).
     Se vier X-Actor diferente do slug do token: 403.
  2. Senão, o provedor humano escolhido por COCKPIT_AUTH_MODE (cookie de sessão, ou X-Actor no stub).
`authorize` decide a ação: humano `hil` pode tudo; agente só com concessão ativa no escopo.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from typing import Callable, Optional

from fastapi import Depends, HTTPException, Request, Response

from server.auth import settings
from server.auth.agent import authenticate_agent_token, bearer_credential
from server.auth.base import HumanAuthProvider
from server.auth.csrf import SAFE_METHODS, check_same_origin
from server.auth.local import LocalProvider, set_session_cookie
from server.auth.oidc import OIDCProvider
from server.auth.principal import Principal
from server.auth.stub import StubProvider
from server.db import connect
from server.deps import get_conn

ALL_ACTIONS = ("criar", "concluir", "editar")
PUBLIC_READS = {"/api/health"}   # monitoramento: nunca exige login
_ACTOR_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")

PROVIDERS: dict[str, Callable[[], HumanAuthProvider]] = {
    "local": LocalProvider,
    "stub": StubProvider,
    "oidc": OIDCProvider,
}


def register_provider(name: str, factory: Callable[[], HumanAuthProvider]) -> None:
    """Ponto de extensão: registra um provedor novo e escolha-o com COCKPIT_AUTH_MODE=<name>."""
    PROVIDERS[name] = factory


def get_provider() -> HumanAuthProvider:
    mode = settings.mode()
    if mode not in PROVIDERS:
        raise RuntimeError(f"COCKPIT_AUTH_MODE inválido: {mode!r} (use {', '.join(PROVIDERS)})")
    if mode == "stub" and not settings.stub_acknowledged():
        raise RuntimeError("COCKPIT_AUTH_MODE=stub não é autenticação: defina "
                           f"COCKPIT_AUTH_STUB_ACK={settings.STUB_ACK_VALUE} para aceitar o risco")
    return PROVIDERS[mode]()


def validate_config() -> None:
    """Chamado na subida: configuração insegura ou inválida impede o serviço de iniciar."""
    provider = get_provider()
    if provider.name == "local":
        from server.auth import passwords
        passwords.dummy_hash()   # aquece o hash descartável: o 1º login com usuário inexistente não destoa no tempo
    if settings.reads() not in ("open", "required"):
        raise RuntimeError(f"COCKPIT_AUTH_READS inválido: {settings.reads()!r} (use open ou required)")


# ---------------------------------------------------------------- resolução

def resolve_principal(request: Request, conn: Optional[sqlite3.Connection] = None) -> Optional[Principal]:
    """Principal autenticado do pedido, ou None. Credencial inválida levanta 401/403/422."""
    cached = getattr(request.state, "principal", None)
    if cached is not None:
        return cached[0]
    own = conn is None
    conn = conn or connect()
    try:
        cred = bearer_credential(request)
        if cred is not None:
            principal = authenticate_agent_token(conn, cred)
            claimed = request.headers.get("x-actor")
            if claimed is not None and claimed.strip().lower() != principal.id:
                raise HTTPException(status_code=403, detail="X-Actor não confere com o dono do token")
        else:
            principal = get_provider().authenticate(request, conn)
    finally:
        if own:
            conn.close()
    request.state.principal = (principal,)
    return principal


def _apply_cookie_refresh(request: Request, response: Response) -> None:
    """Sessão deslizante: quando o servidor estendeu a sessão, o cookie ganha a mesma validade nova."""
    refresh = getattr(request.state, "auth_cookie_refresh", None)
    if refresh:
        set_session_cookie(response, refresh[0], max(refresh[1], 1))


def require_principal(request: Request, response: Response, conn: sqlite3.Connection = Depends(get_conn)) -> Principal:
    """Dependência única das rotas de escrita (e do que exigir login)."""
    principal = resolve_principal(request, conn)
    if principal is None:
        raise HTTPException(status_code=401, detail="autenticação necessária", headers={"WWW-Authenticate": "Bearer"})
    if principal.via != "token" and request.method not in SAFE_METHODS and get_provider().needs_csrf:
        check_same_origin(request)
    _apply_cookie_refresh(request, response)
    return principal


def optional_principal(request: Request, response: Response, conn: sqlite3.Connection = Depends(get_conn)) -> Optional[Principal]:
    """Para leituras que mudam a resposta conforme quem pergunta (contexto do agente)."""
    principal = resolve_principal(request, conn)
    _apply_cookie_refresh(request, response)
    return principal


def reads_gate(request: Request) -> None:
    """Dependência global: com COCKPIT_AUTH_READS=required, GET sem credencial válida dá 401."""
    if request.method not in SAFE_METHODS or settings.reads() != "required" or request.url.path in PUBLIC_READS:
        return
    if resolve_principal(request) is None:
        raise HTTPException(status_code=401, detail="autenticação necessária", headers={"WWW-Authenticate": "Bearer"})


# ---------------------------------------------------------------- autorização

def _deny_message(principal: Principal, action: str, scope: str, project_slug: Optional[str]) -> str:
    where = "servidor" if scope == "servidor" else (f"projetos (projeto '{project_slug}')" if project_slug else "projetos")
    return f"sem permissão: '{principal.id}' precisa da ação '{action}' no escopo {where}"


def _project_slug(conn: sqlite3.Connection, project_id: Optional[int]) -> Optional[str]:
    if project_id is None:
        return None
    row = conn.execute("SELECT slug FROM projects WHERE id = ?", (project_id,)).fetchone()
    return row["slug"] if row else None


def agent_actions(conn: sqlite3.Connection, agent_slug: str, scope: str, project_id: Optional[int]) -> set[str]:
    """Ações do agente (ATIVO) no escopo, lidas do banco a cada chamada: revogar vale no pedido seguinte."""
    agent = conn.execute("SELECT id FROM agents WHERE slug = ? AND revoked_at IS NULL", (agent_slug,)).fetchone()
    if agent is None:
        return set()
    rows = conn.execute("SELECT scope, project_id, actions FROM agent_grants WHERE agent_id = ? AND revoked_at IS NULL",
                        (agent["id"],)).fetchall()
    found: set[str] = set()
    for g in rows:
        if g["scope"] != scope:
            continue
        if scope == "projetos" and g["project_id"] is not None and g["project_id"] != project_id:
            continue
        try:
            found |= {a for a in json.loads(g["actions"] or "[]") if a in ALL_ACTIONS}
        except json.JSONDecodeError:
            pass
    return found


def can(conn: sqlite3.Connection, principal: Principal, action: str, scope: str, project_id: Optional[int] = None) -> bool:
    if principal.is_owner:
        return True
    if principal.kind == "agent":
        return action in agent_actions(conn, principal.id, scope, project_id)
    return False


def authorize(conn: sqlite3.Connection, principal: Principal, action: str, scope: str,
              project_id: Optional[int] = None) -> None:
    """403 com a ação e o escopo que faltam. scope: 'projetos' (com project_id) ou 'servidor'."""
    if scope not in ("projetos", "servidor") or action not in ALL_ACTIONS:
        raise ValueError("ação ou escopo desconhecido")
    if not can(conn, principal, action, scope, project_id):
        raise HTTPException(status_code=403, detail=_deny_message(principal, action, scope, _project_slug(conn, project_id)))


def require_human_owner(principal: Principal = Depends(require_principal)) -> Principal:
    """Rotas só do humano (o Hil): aprovar, administrar agentes e concessões, preferências."""
    if not principal.is_owner:
        raise HTTPException(status_code=403,
                            detail="ação exclusiva do humano hil autenticado (agentes e outros usuários não podem)")
    return principal


def permissions_for(conn: sqlite3.Connection, principal: Optional[Principal], project_id: int) -> dict:
    """Permissões que o principal tem agora no projeto e no servidor (contexto do agente)."""
    if principal is None:
        return {"actor": None, "kind": None, "via": None, "is_owner": False, "known_agent": False,
                "project": {a: False for a in ALL_ACTIONS}, "servidor": {a: False for a in ALL_ACTIONS},
                "enforced": True}
    out = {"actor": principal.id, "kind": principal.kind, "via": principal.via, "is_owner": principal.is_owner,
           "enforced": True}
    if principal.is_owner:
        full = {a: True for a in ALL_ACTIONS}
        return {**out, "known_agent": True, "project": full, "servidor": dict(full)}
    agent = None
    if principal.kind == "agent":
        agent = conn.execute("SELECT * FROM agents WHERE slug = ? AND revoked_at IS NULL", (principal.id,)).fetchone()
    proj = agent_actions(conn, principal.id, "projetos", project_id) if agent else set()
    serv = agent_actions(conn, principal.id, "servidor", None) if agent else set()
    return {**out, "known_agent": agent is not None, "ssh_key_ref": agent["ssh_key_ref"] if agent else None,
            "project": {a: a in proj for a in ALL_ACTIONS}, "servidor": {a: a in serv for a in ALL_ACTIONS}}
