"""Adaptador das cotas oficiais do Codex CLI para o contrato do Cockpit.

Entrada: retrato `codex-quota.json` produzido por `deploy/bin/codex-quota.py` a partir de
`account/rateLimits/read`. Saída: `QuotaReading` com as janelas oficiais de cinco horas e semanal
normalizadas no catálogo `WINDOWS`.

A fonte informa percentual utilizado (`used_pct`/`usedPercent`); esse valor é preservado. Quando a
fonte informar restante (`remaining_pct`/`remainingPercent`), o utilizado é calculado uma única vez
como `100 - restante`. Informar utilizado e restante na mesma janela é rejeitado para impedir
conversão dupla. Janelas de contexto e durações fora das oficiais são descartadas.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone

from server.quota_contract import QuotaReading, STAMP, WINDOWS, make_window

PROVIDER = "codex:plan"
MAX_AGE_SECONDS = 5 * 60
MAX_TIMESTAMP = 253402300799
SNAPSHOT_KEYS = {"sampled_at", "windows"}
OFFICIAL_MINUTES = {300: "5h", 10080: "weekly"}
DURATION_KEYS = ("minutes", "windowDurationMins")
RESET_KEYS = ("resets_at", "resetsAt")
USED_KEYS = ("used_pct", "usedPercent")
REMAINING_KEYS = ("remaining_pct", "remainingPercent")
WINDOW_KEYS = set(DURATION_KEYS + RESET_KEYS + USED_KEYS + REMAINING_KEYS)


def _unix_instant(value) -> datetime | None:
    if type(value) is not int or not 0 < value <= MAX_TIMESTAMP:
        return None
    return datetime.fromtimestamp(value, timezone.utc)


def _percent(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or not 0 <= value <= 100:
        return None
    return float(value)


class CodexQuotaAdapter:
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
        sampled = _unix_instant(snapshot["sampled_at"])
        entries = snapshot["windows"]
        if sampled is None or not isinstance(entries, list):
            return None
        sampled_iso = sampled.strftime(STAMP)
        fresh = 0 <= (now_utc - sampled).total_seconds() <= self.max_age_seconds
        accepted = {}
        for entry in entries:
            parsed = self._window(entry, sampled, sampled_iso, now_utc, fresh)
            if parsed is None:
                continue
            name, window = parsed
            if name in accepted:
                return None
            accepted[name] = window
        return QuotaReading(
            provider=self.provider,
            sampled_at=sampled_iso,
            windows=tuple(accepted[name] for name in WINDOWS if name in accepted),
        )

    @staticmethod
    def _window(entry, sampled: datetime, sampled_iso: str, now: datetime, fresh: bool):
        if not isinstance(entry, dict) or not set(entry) <= WINDOW_KEYS:
            return None
        durations = [key for key in DURATION_KEYS if key in entry]
        resets = [key for key in RESET_KEYS if key in entry]
        used_keys = [key for key in USED_KEYS if key in entry]
        remaining_keys = [key for key in REMAINING_KEYS if key in entry]
        if len(durations) != 1 or len(resets) != 1 or len(used_keys) + len(remaining_keys) != 1:
            return None
        minutes = entry[durations[0]]
        if type(minutes) is not int or minutes not in OFFICIAL_MINUTES:
            return None
        name = OFFICIAL_MINUTES[minutes]
        if used_keys:
            used_pct = _percent(entry[used_keys[0]])
        else:
            remaining = _percent(entry[remaining_keys[0]])
            used_pct = None if remaining is None else 100.0 - remaining
        if used_pct is None or not 0 <= used_pct <= 100:
            return None
        value = entry[resets[0]]
        if value is None:
            reset, resets_at, reset_ok = None, None, used_pct == 0.0
        else:
            reset = _unix_instant(value)
            if reset is None:
                resets_at, reset_ok = None, False
            else:
                resets_at, reset_ok = reset.strftime(STAMP), reset > sampled
        valid = fresh and reset_ok and (reset is None or reset > now)
        return name, make_window(
            name, used_pct=used_pct, resets_at=resets_at, sampled_at=sampled_iso, valid=valid
        )
