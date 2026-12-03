"""Rotas de autenticação: POST /api/auth/login, POST /api/auth/logout, GET /api/auth/me."""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from server.auth import settings
from server.auth.core import get_provider, optional_principal
from server.auth.csrf import check_same_origin
from server.auth.principal import Principal

router = APIRouter(prefix="/api/auth", tags=["autenticação"])

MAX_LOGIN_BODY = 32_768


async def _login_body(request: Request) -> dict:
    """Lê o JSON à mão: o 422 padrão do FastAPI devolveria a senha no campo `input`."""
    raw = await request.body()
    if len(raw) > MAX_LOGIN_BODY:
        raise HTTPException(status_code=413, detail="corpo grande demais")
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="JSON inválido") from None
    if not isinstance(data, dict) or set(data) != {"username", "password"} \
            or not isinstance(data["username"], str) or not isinstance(data["password"], str):
        raise HTTPException(status_code=422, detail="envie exatamente {\"username\": \"...\", \"password\": \"...\"}")
    return data


@router.post("/login", summary="Entrar (abre a sessão e define o cookie zc_session)")
async def login(request: Request, response: Response) -> dict:
    provider = get_provider()
    if provider.needs_csrf:
        check_same_origin(request)
    data = await _login_body(request)
    principal = await run_in_threadpool(provider.login, request, response, data)
    return {"principal": principal.public(), "mode": settings.mode()}


@router.post("/logout", summary="Sair (revoga a sessão do cookie). Idempotente.")
def logout(request: Request, response: Response) -> dict:
    provider = get_provider()
    if provider.needs_csrf:
        check_same_origin(request)
    provider.logout(request, response)
    return {"ok": True}


@router.get("/me", summary="Principal atual ou 401")
def me(principal: Optional[Principal] = Depends(optional_principal)) -> dict:
    if principal is None:
        raise HTTPException(status_code=401, detail="não autenticado", headers={"WWW-Authenticate": "Bearer"})
    return {"principal": principal.public(), "mode": settings.mode()}
