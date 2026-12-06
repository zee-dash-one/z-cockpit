"""Coletor `ninerouter` (5 min): uso do OpenRouter por conta, vindo do retrato `ninerouter-<provedor>.json`.

O retrato é gravado por `deploy/bin/ninerouter-usage-export.py` (root, lê o banco do 9router; ver .docs/seguranca.md).
Aqui só se lê o JSON: tamanho, esquema e idade são validados e qualquer coisa estranha vira "sem dado"
(arquivo velho = indisponível, o selo stale do coletor cuida do resto).

Gravação em `quotas`, uma linha por conta ATIVA: provider `openrouter-<conta em minúsculas>:requests`, janela `daily`,
`used` = requisições de hoje (dia UTC, o mesmo corte do OpenRouter) e `lim` = limite cadastrado em `quota_contas`
(padrão `DEFAULT_LIMITS`). Conta inativa não gera linha; se já tinha uma, grava-se uma linha "encerrada"
(`used`/`lim` nulos), que os detectores e painéis ignoram. Conta ativada depois entra sozinha.

`sources`: `ninerouter_json` = {provedor: callable que devolve o texto} (só testes).
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
from datetime import datetime, timedelta, timezone

from server.collectors import CollectResult, clip, iso, parse_iso
from server.config import host_snapshot_dir

PROVIDERS = ("openrouter",)           # Hil, 06/12/2026: só OpenRouter; outro provedor = acrescentar aqui e no exportador
DEFAULT_LIMITS = {"openrouter": 1000}  # requisições por dia por conta, quando a conta não está em quota_contas
UNIT = "requests"
WINDOW = "daily"
MAX_BYTES = 65_536
MAX_AGE = timedelta(minutes=15)       # 3x o intervalo do exportador (5 min); mais velho que isso = indisponível
MAX_NUM = 10**9
MAX_ACCOUNTS = 50
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
ACCOUNT_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,23}\Z")     # mesma regra do cadastro (alerts._ACCOUNT)
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\Z")


class BadFormat(Exception):
    pass


def snapshot_name(provider: str) -> str:
    return f"ninerouter-{provider}.json"


def _int_ok(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= MAX_NUM


def parse_usage(text: str, provider: str, now: datetime) -> list[dict]:
    """Valida estrito o JSON do exportador. -> [{name, active, used}] com `used` = hoje (UTC) segundo `now`.

    BadFormat: JSON adulterado/fora do esquema. TimeoutError: retrato velho.
    """
    if len(text.encode("utf-8", errors="replace")) > MAX_BYTES:
        raise BadFormat("retrato grande demais")
    try:
        doc = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise BadFormat("JSON inválido") from exc
    if (not isinstance(doc, dict) or set(doc) != {"v", "generated_at", "provider", "accounts"}
            or doc["v"] != 1 or isinstance(doc["v"], bool) or doc["provider"] != provider
            or not isinstance(doc["generated_at"], str) or not isinstance(doc["accounts"], list)
            or len(doc["accounts"]) > MAX_ACCOUNTS):
        raise BadFormat("formato do retrato do 9router inesperado")
    gen = parse_iso(doc["generated_at"])
    if gen is None:
        raise BadFormat("generated_at inválido")
    if gen - now > timedelta(minutes=2):
        raise BadFormat("generated_at no futuro")
    if now - gen > MAX_AGE:
        raise TimeoutError(f"retrato com {int((now - gen).total_seconds())}s")
    today = now.astimezone(timezone.utc).date()
    gen_day = gen.date().isoformat()
    out = []
    for a in doc["accounts"]:
        if (not isinstance(a, dict) or set(a) != {"name", "active", "today", "days"}
                or not isinstance(a["name"], str) or not NAME_RE.match(a["name"])
                or not isinstance(a["active"], bool) or not _int_ok(a["today"])
                or not isinstance(a["days"], dict) or len(a["days"]) > 14):
            raise BadFormat("conta do retrato fora do esperado")
        for k, v in a["days"].items():
            if not DAY_RE.match(k) or not _int_ok(v):
                raise BadFormat("contagem diária fora do esperado")
        if gen_day in a["days"] and a["days"][gen_day] != a["today"]:
            raise BadFormat("today não confere com days")
        # o dia pode ter virado desde que o exportador rodou: vale a contagem do dia de `now` (ausente = 0)
        out.append({"name": a["name"], "active": a["active"], "used": a["days"].get(today.isoformat(), 0)})
    return out


def _real(provider: str):
    def call() -> str:
        snap = host_snapshot_dir()
        if not snap:
            raise OSError("retrato do host não configurado")
        path = os.path.join(snap, snapshot_name(provider))
        st = os.lstat(path)
        if not stat.S_ISREG(st.st_mode):
            raise OSError("retrato não é arquivo regular")
        if st.st_size > MAX_BYTES:
            raise OSError("retrato grande demais")
        with open(path, "rb") as fh:
            return fh.read(MAX_BYTES + 1).decode("utf-8", errors="replace")
    return call


def configured_limits(conn: sqlite3.Connection, provider: str) -> dict[str, int]:
    """Limite por conta do cadastro `quota_contas` (só se a unidade for requests); o resto usa o padrão."""
    from server import alerts

    spec = alerts.get_settings(conn)["quota_contas"]["provedores"].get(provider)
    if not spec or spec["unidade"] != UNIT:
        return {}
    return {c["nome"]: c["limite"] for c in spec["contas"]}


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    ts = iso(now)
    res = CollectResult()
    active_total = inactive_total = failures = 0
    for provider in PROVIDERS:
        get = (sources.get("ninerouter_json") or {}).get(provider) or _real(provider)
        try:
            accounts = parse_usage(get(), provider, now)
        except BadFormat as exc:
            failures += 1
            res.warnings.append(f"{provider}: {exc}")
            continue
        except (OSError, TimeoutError) as exc:
            failures += 1
            res.warnings.append(f"{provider}: indisponível ({clip(exc, 60) if isinstance(exc, TimeoutError) else type(exc).__name__})")
            continue
        limits = configured_limits(conn, provider)
        used: dict[str, int] = {}
        for a in accounts:
            name = a["name"].lower()
            if not a["active"]:
                inactive_total += 1
                continue
            if not ACCOUNT_RE.match(name):
                res.warnings.append(f"{provider}: nome de conta fora da regra do cadastro ignorado")
                continue
            used[name] = used.get(name, 0) + a["used"]
        live = {f"{provider}-{n}:{UNIT}" for n in used}
        for name, n in sorted(used.items()):
            prov = f"{provider}-{name}:{UNIT}"
            if not conn.execute("SELECT 1 FROM quotas WHERE provider=? AND window=? AND ts=?",
                                (prov, WINDOW, ts)).fetchone():
                conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES (?,?,?,?,?)",
                             (prov, WINDOW, ts, n, limits.get(name, DEFAULT_LIMITS[provider])))
            res.items += 1
            active_total += 1
        # conta que saiu (inativa ou sumiu do banco): linha "encerrada", para o alerta antigo resolver
        for r in conn.execute(
                "SELECT q.provider FROM quotas q JOIN (SELECT provider, MAX(id) mid FROM quotas WHERE window = ? "
                "AND substr(provider, 1, ?) = ? GROUP BY provider) m ON m.mid = q.id WHERE q.used IS NOT NULL",
                (WINDOW, len(provider) + 1, provider + "-")).fetchall():
            if r["provider"] not in live and r["provider"].endswith(f":{UNIT}"):
                conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES (?,?,?,NULL,NULL)",
                             (r["provider"], WINDOW, ts))
    conn.commit()
    res.warnings = res.warnings[:20]
    res.detail = {"ativas": active_total, "inativas": inactive_total}
    if failures == len(PROVIDERS):
        res.status = "unavailable"
        res.error = "; ".join(res.warnings)[:300] or "sem dados"
    return res
