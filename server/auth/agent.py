"""Autenticação de agente: `Authorization: Bearer zc_...` contra agents.token_hash (sha256).

Vale em qualquer modo de autenticação humana. O autor da escrita é o slug do token.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import sqlite3
from typing import Optional

from fastapi import HTTPException, Request

from server.auth.principal import Principal

TOKEN_RE = re.compile(r"^zc_[A-Za-z0-9_-]{43}$")   # "zc_" + secrets.token_urlsafe(32)


def _unauthorized(detail: str = "token de agente ausente, inválido ou revogado") -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def bearer_credential(request: Request) -> Optional[str]:
    """None se não há Authorization Bearer; senão o texto após 'Bearer ' (pode ser inválido)."""
    header = request.headers.get("authorization")
    if header is None:
        return None
    scheme, _, cred = header.partition(" ")
    if scheme.lower() != "bearer":
        return None
    return cred


def authenticate_agent_token(conn: sqlite3.Connection, cred: str) -> Principal:
    """Valida o token e devolve o agente. Qualquer falha é 401 com a mesma mensagem."""
    if not TOKEN_RE.match(cred):
        raise _unauthorized()
    digest = hashlib.sha256(cred.encode("ascii")).hexdigest()
    row = conn.execute("SELECT slug, name, token_hash, revoked_at FROM agents WHERE token_hash = ?",
                       (digest,)).fetchone()
    if row is None or not hmac.compare_digest(row["token_hash"].encode(), digest.encode()) or row["revoked_at"]:
        raise _unauthorized()
    return Principal(kind="agent", id=row["slug"], display=row["name"], via="token")


def looks_like_agent_token(cred: Optional[str]) -> bool:
    return bool(cred) and cred.startswith("zc_")
