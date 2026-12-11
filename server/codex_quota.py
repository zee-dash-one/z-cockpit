"""Cotas oficiais do Codex: leitura recente, última leitura preservada e estado de cada janela."""
import json
from datetime import datetime, timezone
from pathlib import Path

from server.codex_adapter import MAX_AGE_SECONDS, CodexQuotaAdapter
from server.collectors._util import read_snapshot
from server.quota_contract import STAMP, WINDOWS

PLAN_PROVIDER = "codex:plan"
MAX_INTERVAL_MINUTES = 24 * 60


def attempt_status(directory, now):
    """Última tentativa de coleta, gravada por host-snapshot.sh. Sem arquivo legível: cadência de 1 min, sem falha."""
    status = {"attempted_at": None, "ok": None, "interval_minutes": 1}
    try:
        data = json.loads(read_snapshot(Path(directory) / "codex-quota-status.json", now_ts=now, max_age=PAID_MAX_AGE))
        interval, attempted, ok = data["interval_minutes"], data["attempted_at"], data["ok"]
        if type(interval) is int and 0 < interval <= MAX_INTERVAL_MINUTES:
            status["interval_minutes"] = interval
        if type(attempted) is int and 0 < attempted <= 253402300799 and type(ok) is bool:
            status.update(attempted_at=attempted, ok=ok)
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return status


def max_age(directory, now):
    """Uma leitura vale por três ciclos da cadência configurada, nunca menos de 5 minutos."""
    return max(MAX_AGE_SECONDS, 3 * 60 * attempt_status(directory, now)["interval_minutes"])


def account_windows(directory, now):
    if not directory:
        return []
    limit = max_age(directory, now)
    try:
        data = json.loads(read_snapshot(Path(directory) / "codex-quota.json", now_ts=now, max_age=limit))
        stamp = data["sampled_at"]
        if type(stamp) is not int or not 0 <= now - stamp <= limit:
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


LOCAL_WINDOWS = ("daily", "weekly", "monthly")


def codex_local_applies(directory, now) -> bool:
    """Uma regra para o Codex: conta paga usa as janelas da conta (5 h e semanal); sem elas, vale o teto local mensal."""
    return not account_is_paid(directory, now)


def without_local_codex(rows, directory, now):
    """Tira as linhas do teto local (diário/semanal/mensal) do Codex quando a conta é paga. Linhas de outros agentes e as
    janelas de taxa (1 min, 30 min) ficam. `rows` aceita sqlite3.Row ou dict."""
    rows = list(rows)
    if codex_local_applies(directory, now):
        return rows
    return [r for r in rows if not (str(r["provider"]).startswith("codex:") and r["provider"] != PLAN_PROVIDER
                                    and r["window"] in LOCAL_WINDOWS)]


def _epoch(stamp):
    try:
        return datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def snapshot_reading(text, now):
    """Leitura do retrato julgada no instante da própria medição: a idade é avaliada depois, por quem consome.

    Medição com data no futuro é recusada: guardada, ela bloquearia as leituras reais até aquela data."""
    try:
        data = json.loads(text)
        instant = datetime.fromtimestamp(data["sampled_at"], timezone.utc)
        if data["sampled_at"] > now:
            return None
    except (ValueError, TypeError, KeyError, OverflowError, OSError):
        return None
    return CodexQuotaAdapter().adapt(data, instant)


def plan_state(conn, directory, now):
    """Estado de cada janela oficial, juntando o último retrato e o que já foi guardado em `quotas`.

    ok: medição recente e vigente. failed: a última tentativa falhou, ou uma coleta mais nova veio sem a janela.
    stale: medição velha ou janela já renovada. missing: nunca medida. Fora do ok, a última medição é mantida.
    """
    status = attempt_status(directory, now) if directory else {"attempted_at": None, "ok": None, "interval_minutes": 1}
    limit = max(MAX_AGE_SECONDS, 3 * 60 * status["interval_minutes"])
    reading = None
    if directory:
        try:
            reading = snapshot_reading(
                read_snapshot(Path(directory) / "codex-quota.json", now_ts=now, max_age=PAID_MAX_AGE), now)
        except OSError:
            pass
    fresh = {w.id: w for w in reading.valid_windows()} if reading else {}
    windows = []
    for name in WINDOWS:
        row = conn.execute(
            "SELECT ts, used, lim, reset_at FROM quotas WHERE provider=? AND window=? AND used IS NOT NULL "
            "ORDER BY ts DESC, id DESC LIMIT 1", (PLAN_PROVIDER, name)).fetchone()
        last = (row["ts"], 100.0 * row["used"] / row["lim"], row["reset_at"]) if row else None
        if name in fresh and (last is None or fresh[name].sampled_at >= last[0]):
            last = (fresh[name].sampled_at, fresh[name].used_pct, fresh[name].resets_at)
        sampled_at, used_pct, resets_at = last or (None, None, None)
        measured = _epoch(sampled_at)
        failed = status["ok"] is False and (measured is None or status["attempted_at"] >= measured)
        dropped = measured is not None and reading is not None and name not in fresh and _epoch(reading.sampled_at) > measured
        if failed or dropped:
            state = "failed"
        elif measured is None:
            state = "missing"
        elif now - measured > limit or (_epoch(resets_at) or now + 1) <= now:
            state = "stale"
        else:
            state = "ok"
        windows.append({"window": name, "state": state, "used_pct": used_pct, "resets_at": resets_at,
                        "sampled_at": sampled_at})
    attempted = status["attempted_at"]
    return {"interval_minutes": status["interval_minutes"],
            "attempted_at": datetime.fromtimestamp(attempted, timezone.utc).strftime(STAMP) if attempted else None,
            "windows": windows}


def flag_plan_rows(conn, items, directory, now):
    """Marca nas linhas `codex:plan` da API o estado e se a leitura é atual."""
    if any(i["provider"] == PLAN_PROVIDER for i in items):
        state = {w["window"]: w["state"] for w in plan_state(conn, directory, now)["windows"]}
        for item in items:
            if item["provider"] == PLAN_PROVIDER:
                item["state"] = state.get(item["window"], "stale")
                item["available"] = item["state"] == "ok"
    return items
