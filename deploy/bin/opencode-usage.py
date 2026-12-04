#!/usr/bin/python3 -I
"""Agregado de uso do OpenCode para o retrato do host do z-cockpit.

Lê SÓ a tabela `session_message` do banco local do OpenCode, com uma consulta fixa e colunas explícitas.
Nunca toca `account` nem `credential` (tokens), nunca lê conteúdo de mensagem, título ou diretório.
Imprime apenas o JSON agregado em stdout; qualquer erro sai com código != 0 e sem stdout.
"""

import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

# Consulta única e fixa. Não acrescentar colunas sem rever .docs/seguranca.md.
QUERY = (
    "SELECT time_created, "
    "json_extract(data,'$.model.providerID'), "
    "json_extract(data,'$.model.id'), "
    "json_extract(data,'$.tokens.input'), "
    "json_extract(data,'$.tokens.output'), "
    "json_extract(data,'$.tokens.reasoning'), "
    "json_extract(data,'$.cost'), "
    "json_extract(data,'$.error.type'), "
    "json_extract(data,'$.error.retryAfterMs') "
    "FROM session_message WHERE type='assistant' AND time_created >= ?"
)
MODEL_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,80}$")
FREE_PROVIDERS = ("opencode", "opencode-go")
FREE_LIMIT = "provider.free-limit"
BIG = 10**15


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return 0
    if v != v or v < 0:
        return 0
    return int(min(v, BIG))


def _cost(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v < 0:
        return 0.0
    return float(min(v, BIG))


def _ident(v):
    return v if isinstance(v, str) and MODEL_RE.match(v) else "outro"


def window_starts(now):
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return {"daily": day, "weekly": day - timedelta(days=day.weekday()), "monthly": day.replace(day=1)}


def empty():
    return {"requests": 0, "tokens_in": 0, "tokens_out": 0, "free_requests": 0, "paid_requests": 0,
            "free_limit_hits": 0, "last_free_limit_at": None, "retry_after_ms_max": 0, "cost": 0.0, "models": {}}


def aggregate(rows, now):
    starts = window_starts(now)
    acc = {k: empty() for k in starts}
    for (t, prov, mid, tin, tout, treas, cost, etype, retry) in rows:
        if isinstance(t, bool) or not isinstance(t, (int, float)):
            continue
        when = datetime.fromtimestamp(t / 1000, tz=now.tzinfo)
        provider, model = _ident(prov), _ident(mid)
        free = prov in FREE_PROVIDERS and isinstance(mid, str) and mid.endswith("-free")
        for name, start in starts.items():
            if when < start:
                continue
            w = acc[name]
            w["requests"] += 1
            w["tokens_in"] += _num(tin)
            w["tokens_out"] += _num(tout) + _num(treas)
            w["free_requests" if free else "paid_requests"] += 1
            w["cost"] += _cost(cost)
            if etype == FREE_LIMIT:
                w["free_limit_hits"] += 1
                iso = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                if w["last_free_limit_at"] is None or iso > w["last_free_limit_at"]:
                    w["last_free_limit_at"] = iso
            w["retry_after_ms_max"] = max(w["retry_after_ms_max"], _num(retry))
            key = (provider, model)
            w["models"][key] = w["models"].get(key, 0) + 1
    out = {}
    for name, w in acc.items():
        top = sorted(w["models"].items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        out[name] = {
            "requests": w["requests"], "tokens_in": w["tokens_in"], "tokens_out": w["tokens_out"],
            "free_requests": w["free_requests"], "paid_requests": w["paid_requests"],
            "free_limit_hits": w["free_limit_hits"], "last_free_limit_at": w["last_free_limit_at"],
            "retry_after_ms_max": w["retry_after_ms_max"], "cost_usd": round(w["cost"], 2),
            "top_models": [{"provider": p, "model": m, "requests": n} for (p, m), n in top],
        }
    return out


def main():
    path = os.environ.get("OPENCODE_DB") or os.path.join(os.path.expanduser("~"), ".local/share/opencode/opencode.db")
    if os.path.islink(path) or not os.path.isfile(path):
        return 1
    now = datetime.now().astimezone()
    starts = window_starts(now)
    since = min(starts["monthly"], now - timedelta(days=7))
    conn = sqlite3.connect("file:" + path.replace("%", "%25").replace("?", "%3f").replace("#", "%23") + "?mode=ro",
                           uri=True, timeout=5)
    try:
        conn.execute("PRAGMA query_only=ON")
        rows = conn.execute(QUERY, (int(since.timestamp() * 1000),)).fetchall()
    finally:
        conn.close()
    doc = {"v": 1, "generated_at": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "windows": aggregate(rows, now)}
    sys.stdout.write(json.dumps(doc, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception:
        code = 1
    sys.exit(code)
