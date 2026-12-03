"""Interface do provedor de autenticação humana.

Para trocar o método (OIDC, passkeys...): implemente `HumanAuthProvider`, registre com
`server.auth.core.register_provider("nome", Classe)` e escolha com COCKPIT_AUTH_MODE=nome.
Agentes não passam por aqui: eles usam sempre o Bearer zc_ (server/auth/agent.py).
"""

from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from typing import Optional

from fastapi import Request, Response

from server.auth.principal import Principal


class HumanAuthProvider(ABC):
    name: str = ""
    # True quando a identidade vai em cookie: escrita exige a checagem de Origin (CSRF).
    needs_csrf: bool = False

    @abstractmethod
    def authenticate(self, request: Request, conn: Optional[sqlite3.Connection] = None) -> Optional[Principal]:
        """Principal humano do pedido, ou None se não houver credencial válida."""

    @abstractmethod
    def login(self, request: Request, response: Response, credentials: dict) -> Principal:
        """Autentica as credenciais e abre a sessão (define o cookie). Levanta HTTPException se falhar."""

    @abstractmethod
    def logout(self, request: Request, response: Response) -> None:
        """Encerra a sessão do pedido. Idempotente."""
