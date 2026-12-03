"""Quem está fazendo o pedido: humano (provedor plugável) ou agente (token zc_)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

OWNER_ID = "hil"  # o único humano com poder total (ver .docs/seguranca.md)


@dataclass(frozen=True)
class Principal:
    kind: Literal["human", "agent"]
    id: str          # slug: usuário humano ou slug do agente (é o autor registrado nas escritas)
    display: str
    via: str         # provedor: local | stub | oidc | token

    @property
    def is_owner(self) -> bool:
        return self.kind == "human" and self.id == OWNER_ID

    def public(self) -> dict:
        return {"kind": self.kind, "id": self.id, "display": self.display, "via": self.via,
                "is_owner": self.is_owner}
