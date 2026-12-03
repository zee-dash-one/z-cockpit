"""Provedor `oidc`: esqueleto. PONTO DE TROCA para login externo (OIDC, passkeys/WebAuthn).

Como implementar:
  1. Subclasse de `HumanAuthProvider` com `name = "oidc"`.
  2. `login`: redireciona/valida o fluxo (code + PKCE), mapeia a identidade externa para um id
     de usuário do cockpit e abre a mesma tabela `sessions` (reaproveite `LocalProvider._open_session`
     ou a mesma lógica) para manter cookie, expiração e revogação iguais.
  3. `authenticate`: devolve `Principal(kind="human", id=<usuário do cockpit>, via="oidc")`.
  4. Só o usuário mapeado para `hil` tem poder de dono (server/auth/principal.py:OWNER_ID).
Nada fora deste pacote precisa mudar: rotas e autorização só enxergam `Principal`.
"""

from __future__ import annotations

import sqlite3
from typing import Optional

from fastapi import Request, Response

from server.auth.base import HumanAuthProvider
from server.auth.principal import Principal


class OIDCProvider(HumanAuthProvider):
    name = "oidc"
    needs_csrf = True

    def __init__(self) -> None:
        raise NotImplementedError("provedor OIDC ainda não implementado (ver server/auth/oidc.py)")

    def authenticate(self, request: Request, conn: Optional[sqlite3.Connection] = None) -> Optional[Principal]:
        raise NotImplementedError

    def login(self, request: Request, response: Response, credentials: dict) -> Principal:
        raise NotImplementedError

    def logout(self, request: Request, response: Response) -> None:
        raise NotImplementedError
