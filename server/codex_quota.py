"""Somente janelas medidas recentemente pelo CLI e ainda vigentes."""
import json
from pathlib import Path

from server.collectors._util import read_snapshot


def account_windows(directory, now):
    if not directory:
        return []
    try:
        data = json.loads(read_snapshot(Path(directory) / "codex-quota.json", now_ts=now))
        stamp = data["sampled_at"]
        if type(stamp) is not int or not 0 <= now - stamp <= 300:
            return []
        rows = []
        for w in data["windows"]:
            minutes, pct, reset = w["minutes"], w["used_pct"], w["resets_at"]
            if (type(minutes) is int and minutes > 0 and type(pct) in (float, int) and 0 <= pct <= 100
                    and type(reset) is int and now < reset <= 253402300799):
                rows.append(dict(minutes=minutes, used_pct=pct, resets_at=reset, sampled_at=stamp))
        return rows
    except (OSError, ValueError, TypeError, KeyError):
        return []


PAID_MAX_AGE = 7 * 86400


def account_is_paid(directory, now):
    """Plano pago: a conta mostra janelas de 5 h e semanal que ainda não venceram. No gratuito só há o limite mensal.

    Vale a última medição que o CLI deu (até 7 dias), mesmo velha: uma janela que ainda não renovou prova o plano,
    e uma falha passageira do coletor não pode trazer de volta limites que não se aplicam.
    """
    if not directory:
        return False
    try:
        data = json.loads(read_snapshot(Path(directory) / "codex-quota.json", now_ts=now, max_age=PAID_MAX_AGE))
        return any(type(w["resets_at"]) is int and now < w["resets_at"] <= 253402300799 and w["minutes"] in (300, 10080)
                   for w in data["windows"])
    except (OSError, ValueError, TypeError, KeyError):
        return False
