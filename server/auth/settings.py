"""Configuração da autenticação, lida do ambiente a cada uso (em produção: /etc/z-cockpit/cockpit.env).

COCKPIT_AUTH_MODE        local (padrão) | stub | oidc
COCKPIT_AUTH_STUB_ACK    i-know-this-is-insecure  (obrigatório para o modo stub)
COCKPIT_AUTH_READS       open (padrão) | required
"""

from __future__ import annotations

import os

MODES = ("local", "stub", "oidc")
STUB_ACK_VALUE = "i-know-this-is-insecure"


def mode() -> str:
    return (os.environ.get("COCKPIT_AUTH_MODE") or "local").strip().lower()


def reads() -> str:
    return (os.environ.get("COCKPIT_AUTH_READS") or "open").strip().lower()


def stub_acknowledged() -> bool:
    return os.environ.get("COCKPIT_AUTH_STUB_ACK", "") == STUB_ACK_VALUE
