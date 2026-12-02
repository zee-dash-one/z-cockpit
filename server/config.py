"""Configuração do serviço, lida de variáveis de ambiente (em produção: /etc/z-cockpit/cockpit.env)."""

from __future__ import annotations

import os


def readonly() -> bool:
    """Escrita desligada por padrão até a autenticação de agentes e do Hil existir."""
    return os.environ.get("COCKPIT_READONLY", "1") != "0"


def env_path(name: str) -> str | None:
    """Caminho vindo do ambiente, ou None se a variável não existir ou estiver vazia."""
    value = os.environ.get(name, "").strip()
    return value or None


# Fontes dos coletores (todas opcionais; sem elas o coletor responde "unavailable").
AGENT_CONTROL_DEFAULT = "/opt/data/MALICE/scripts/agent-control.sh"
RATE_LIMITER_DEFAULT = "/opt/data/MALICE/scripts/rate-limiter.sh"


def agent_control_path() -> str:
    return env_path("COCKPIT_AGENT_CONTROL") or AGENT_CONTROL_DEFAULT


def rate_limiter_path() -> str:
    return env_path("COCKPIT_RATE_LIMITER") or RATE_LIMITER_DEFAULT


def backup_dir() -> str | None:
    return env_path("COCKPIT_BACKUP_DIR")


def notifications_db() -> str | None:
    return env_path("COCKPIT_NOTIFICATIONS_DB")


def docker_map() -> dict[str, str]:
    """Mapa projeto -> container. COCKPIT_DOCKER_MAP='slug=container,...' ou COCKPIT_DOCKER_MAP_FILE (JSON)."""
    import json

    out: dict[str, str] = {}
    f = env_path("COCKPIT_DOCKER_MAP_FILE")
    if f:
        try:
            with open(f, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                out.update({str(k): str(v) for k, v in data.items() if isinstance(v, str)})
        except (OSError, ValueError):
            pass
    for pair in (env_path("COCKPIT_DOCKER_MAP") or "").split(","):
        if "=" in pair:
            k, v = pair.split("=", 1)
            if k.strip() and v.strip():
                out[k.strip()] = v.strip()
    return out
