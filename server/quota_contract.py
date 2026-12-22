"""Contrato comum de leitura de cotas de conta.

Cada provedor tem um adaptador que traduz a saída do seu coletor para este contrato. Armazenamento e
interface consomem só `QuotaReading` e `QuotaWindow`, sem conhecer o formato de cada fonte.

O catálogo `WINDOWS` define identificador estável e duração em segundos de cada janela. Uma janela nova
entra só acrescentando uma entrada aqui; provedores que já entregam janelas nesse formato continuam iguais.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

STAMP = "%Y-%m-%dT%H:%M:%SZ"
STAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


@dataclass(frozen=True)
class WindowSpec:
    id: str
    duration_seconds: int


WINDOWS: dict[str, WindowSpec] = {
    "5h": WindowSpec("5h", 5 * 60 * 60),
    "weekly": WindowSpec("weekly", 7 * 24 * 60 * 60),
}


@dataclass(frozen=True)
class QuotaWindow:
    id: str
    duration_seconds: int
    used_pct: float
    available_pct: float
    resets_at: str | None
    sampled_at: str
    valid: bool

    def __post_init__(self) -> None:
        if self.id not in WINDOWS or WINDOWS[self.id].duration_seconds != self.duration_seconds:
            raise ValueError("janela fora do catálogo")
        for value in (self.used_pct, self.available_pct):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                    or not 0 <= value <= 100:
                raise ValueError("percentual fora de 0..100")
        if abs(self.used_pct + self.available_pct - 100.0) > 1e-9:
            raise ValueError("utilizado e disponível não somam 100")
        if self.resets_at is not None and (not isinstance(self.resets_at, str) or not STAMP_RE.fullmatch(self.resets_at)):
            raise ValueError("renovação fora do formato UTC")
        if not isinstance(self.sampled_at, str) or not STAMP_RE.fullmatch(self.sampled_at):
            raise ValueError("instante da coleta fora do formato UTC")
        if type(self.valid) is not bool:
            raise ValueError("validade precisa ser booleana")


def make_window(window_id: str, *, used_pct, resets_at: str | None, sampled_at: str, valid: bool) -> QuotaWindow:
    """Constrói uma janela normalizada: deriva o disponível do utilizado uma única vez."""
    spec = WINDOWS.get(window_id)
    if spec is None:
        raise ValueError("janela desconhecida")
    if isinstance(used_pct, bool) or not isinstance(used_pct, (int, float)) or not math.isfinite(used_pct) \
            or not 0 <= used_pct <= 100:
        raise ValueError("percentual utilizado fora de 0..100")
    used = float(used_pct)
    return QuotaWindow(
        id=spec.id,
        duration_seconds=spec.duration_seconds,
        used_pct=used,
        available_pct=100.0 - used,
        resets_at=resets_at,
        sampled_at=sampled_at,
        valid=bool(valid),
    )


@dataclass(frozen=True)
class QuotaReading:
    provider: str
    sampled_at: str
    windows: tuple[QuotaWindow, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.provider, str) or not self.provider:
            raise ValueError("provedor ausente")
        if not isinstance(self.sampled_at, str) or not STAMP_RE.fullmatch(self.sampled_at):
            raise ValueError("instante da coleta fora do formato UTC")
        if not isinstance(self.windows, tuple) or any(not isinstance(w, QuotaWindow) for w in self.windows):
            raise ValueError("janelas precisam ser uma tupla de QuotaWindow")
        ids = [w.id for w in self.windows]
        if len(ids) != len(set(ids)):
            raise ValueError("janela repetida")

    def valid_windows(self) -> tuple[QuotaWindow, ...]:
        return tuple(w for w in self.windows if w.valid)

    @property
    def available(self) -> bool:
        return any(w.valid for w in self.windows)

    def by_id(self) -> dict[str, QuotaWindow]:
        return {w.id: w for w in self.windows}

    def to_dict(self) -> dict:
        return {
            "provider": self.provider,
            "sampled_at": self.sampled_at,
            "available": self.available,
            "windows": [
                {
                    "id": w.id,
                    "duration_seconds": w.duration_seconds,
                    "used_pct": w.used_pct,
                    "available_pct": w.available_pct,
                    "resets_at": w.resets_at,
                    "sampled_at": w.sampled_at,
                    "valid": w.valid,
                }
                for w in self.windows
            ],
        }
