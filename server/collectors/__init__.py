"""Coletores: cada fonte de observação, um módulo, só leitura e idempotentes.

Contrato: `run(conn, *, now, sources) -> CollectResult`.
- `now`: datetime com fuso UTC (injetável nos testes).
- `sources`: dict de substitutos injetáveis (rede, disco, subprocessos); chave ausente = fonte real.
Coletor nunca escreve em repo de projeto nem abre banco alheio em escrita.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

# Intervalo (segundos) de cada coletor. Sem execução ok em 3x o intervalo = stale.
INTERVALS: dict[str, int] = {
    "git": 300,
    "http": 120,
    "tls": 3600,
    "docker": 300,
    "todo": 600,
    "adr": 3600,
    "quotas": 3600,
    "backups": 3600,
    "notificacoes": 60,
    "infra": 60,
    "knowledge": 3600,
    "sqlite": 900,
    "rede": 60,
    "trafego": 60,
    "vault": 900,
    "ninerouter": 300,
}
NAMES = tuple(INTERVALS)
STALE_FACTOR = 3


@dataclass
class CollectResult:
    status: str = "ok"                       # ok | unavailable | failed
    items: int = 0
    warnings: list[str] = field(default_factory=list)
    error: Optional[str] = None
    detail: Optional[dict] = None

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text: Optional[str]) -> Optional[datetime]:
    """ISO 8601 (com Z ou deslocamento) para datetime UTC; None se inválido."""
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = datetime.strptime(text.strip(), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def clip(text: object, limit: int = 300) -> str:
    s = str(text)
    return s if len(s) <= limit else s[: limit - 1] + "…"


def get_collector(name: str):
    if name not in INTERVALS:
        raise KeyError(name)
    return importlib.import_module(f"server.collectors.{name}")
