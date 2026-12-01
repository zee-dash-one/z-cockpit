"""Configuração do serviço, lida de variáveis de ambiente (em produção: /etc/z-cockpit/cockpit.env)."""

from __future__ import annotations

import os


def readonly() -> bool:
    """Escrita desligada por padrão até a autenticação de agentes e do Hil existir."""
    return os.environ.get("COCKPIT_READONLY", "1") != "0"
