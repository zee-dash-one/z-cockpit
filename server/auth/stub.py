"""Provedor `stub`: SÓ para testes e desenvolvimento. NÃO É AUTENTICAÇÃO.

O principal humano é o que o cliente diz no header X-Actor (padrão 'hil'). Qualquer um que alcance
a porta vira o Hil. Por isso o modo se recusa a iniciar sem COCKPIT_AUTH_STUB_ACK=i-know-this-is-insecure.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Optional

from fastapi import HTTPException, Request, Response

from server.auth.base import HumanAuthProvider
from server.auth.principal import OWNER_ID, Principal

ACTOR_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


class StubProvider(HumanAuthProvider):
    name = "stub"
    needs_csrf = False

    def authenticate(self, request: Request, conn: Optional[sqlite3.Connection] = None) -> Optional[Principal]:
        actor = (request.headers.get("x-actor") or OWNER_ID).strip().lower()
        if not ACTOR_RE.match(actor):
            raise HTTPException(status_code=422, detail="X-Actor inválido (use letras, números e hífen)")
        return Principal(kind="human", id=actor, display=actor, via=self.name)

    def login(self, request: Request, response: Response, credentials: dict) -> Principal:
        raise HTTPException(status_code=400, detail="modo stub: não há login; o autor vem de X-Actor")

    def logout(self, request: Request, response: Response) -> None:
        return None
