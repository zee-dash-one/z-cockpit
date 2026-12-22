"""Adaptador das cotas oficiais do Claude Code para o contrato do Cockpit.

Entrada: retrato `claude-plan.json` v2 produzido por `deploy/bin/claude-plan.py` a partir do `get_usage`.
Saída: `QuotaReading` com uma janela normalizada por entrada reconhecida do catálogo `WINDOWS`.

Cada janela tem seu próprio tempo de renovação e sua própria validade: um reset vencido não invalida a
outra janela. Campos ausentes ou malformados invalidam só a janela afetada; envelope divergente ou
instante da coleta ilegível resulta em `None` (indisponível).
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone

from server.quota_contract import QuotaReading, STAMP, WINDOWS, make_window

PROVIDER = "claude:plan"
MAX_AGE_SECONDS = 20 * 60
SNAPSHOT_VERSION = 2
SNAPSHOT_KEYS = {"v", "sampled_at", "windows"}
WINDOW_KEYS = {"utilization", "resets_at"}


def _parse_instant(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        instant = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError:
        return None
    if instant.tzinfo is None:
        return None
    return instant.astimezone(timezone.utc)


class ClaudeQuotaAdapter:
    def __init__(self, *, max_age_seconds: int = MAX_AGE_SECONDS, provider: str = PROVIDER):
        if type(max_age_seconds) is not int or max_age_seconds <= 0:
            raise ValueError("max_age_seconds inválido")
        if not isinstance(provider, str) or not provider:
            raise ValueError("provider inválido")
        self.max_age_seconds = max_age_seconds
        self.provider = provider

    def adapt(self, snapshot, now: datetime) -> QuotaReading | None:
        if not isinstance(now, datetime) or now.tzinfo is None:
            raise ValueError("now precisa ter fuso")
        now_utc = now.astimezone(timezone.utc)
        if isinstance(snapshot, (str, bytes)):
            try:
                snapshot = json.loads(snapshot)
            except ValueError:
                return None
        if not isinstance(snapshot, dict) or set(snapshot) != SNAPSHOT_KEYS:
            return None
        if type(snapshot["v"]) is not int or snapshot["v"] != SNAPSHOT_VERSION:
            return None
        sampled = _parse_instant(snapshot["sampled_at"])
        windows = snapshot["windows"]
        if sampled is None or not isinstance(windows, dict):
            return None
        if any(name not in WINDOWS for name in windows):
            return None
        sampled_iso = sampled.strftime(STAMP)
        fresh = 0 <= (now_utc - sampled).total_seconds() <= self.max_age_seconds
        entries = []
        for name in WINDOWS:
            if name not in windows:
                continue
            window = self._window(name, windows[name], sampled, sampled_iso, now_utc, fresh)
            if window is not None:
                entries.append(window)
        return QuotaReading(provider=self.provider, sampled_at=sampled_iso, windows=tuple(entries))

    @staticmethod
    def _window(name, entry, sampled: datetime, sampled_iso: str, now: datetime, fresh: bool):
        if not isinstance(entry, dict) or set(entry) != WINDOW_KEYS:
            return None
        utilization = entry["utilization"]
        if (isinstance(utilization, bool) or not isinstance(utilization, (int, float))
                or not math.isfinite(utilization) or not 0 <= utilization <= 100):
            return None
        value = entry["resets_at"]
        reset = _parse_instant(value)
        if value is None:
            resets_at, reset_ok = None, utilization == 0
        elif reset is None:
            resets_at, reset_ok = None, False
        else:
            resets_at, reset_ok = reset.strftime(STAMP), reset > sampled
        valid = fresh and reset_ok and (reset is None or reset > now)
        return make_window(name, used_pct=utilization, resets_at=resets_at, sampled_at=sampled_iso, valid=valid)
