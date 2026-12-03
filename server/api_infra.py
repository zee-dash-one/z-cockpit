"""Visões Infra e Conhecimento (leitura). Nenhum handler executa comando, abre rede ou lê arquivo.

- GET /api/infra: último sample do zlab-dashboard, serviços, backups, certs, quotas, docker e deploys.
- GET /api/knowledge: índice de metadados de ADRs, `.docs/` e runbooks (sem conteúdo, sem editor).

Faixas: nenhuma é fixa aqui. Backup, cert e cota usam a régua do usuário (server/thresholds.py), a mesma do RAG
dos projetos; os padrões de fábrica estão em .docs/visoes.md.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Literal, Optional

import re

from fastapi import APIRouter, Depends, HTTPException, Query

from server import derive, thresholds
from server.collectors import STALE_FACTOR, INTERVALS, iso, parse_iso
from server.deps import get_conn, project_row

router = APIRouter(prefix="/api", tags=["infra"])

NOT_MONITORED = {"state": "não monitorado"}
MAX_ROWS = 200
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _json(text: Optional[str]):
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None


def _host(conn, now, states) -> dict:
    row = conn.execute("SELECT * FROM infra_samples ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        return {"state": "sem dado", "stale": True}
    age = derive._age_s(now, parse_iso(row["ts"]))
    stale = age is None or age > STALE_FACTOR * INTERVALS["infra"] or states["infra"]["state"] != "ok"
    base = {"ts": row["ts"], "age_s": None if age is None else int(age), "stale": stale}
    if not row["ok"]:
        return {**base, "state": "indisponível", "error": row["error"]}
    return {**base, "state": "stale" if stale else "ok", "cpu_percent": row["cpu_percent"],
            "mem_percent": row["mem_percent"], "disks": _json(row["disks_json"]) or {}, "uptime_s": row["uptime_s"]}


def _services(conn) -> dict:
    row = conn.execute("SELECT services_json FROM infra_samples WHERE ok = 1 ORDER BY id DESC LIMIT 1").fetchone()
    svc = _json(row["services_json"]) if row else None
    if not isinstance(svc, dict):
        return {"state": "sem dado", "items": {}, "down": []}
    return {"state": "ok", "items": svc, "down": sorted(k for k, v in svc.items() if v is False)}


def _backups(conn, now, states, th) -> list[dict]:
    out = []
    for r in conn.execute("SELECT DISTINCT service FROM backups ORDER BY service LIMIT ?", (MAX_ROWS,)).fetchall():
        s = derive.backup_signal(conn, r["service"], now, states, th)
        if s is not None:
            out.append({"service": r["service"], **s})
    return out


def _certs(conn, now, states, th) -> list[dict]:
    gap = derive._collector_gap(states, "tls")
    rows = conn.execute("SELECT host, ts, not_after, days_left FROM certs c "
                        "WHERE id = (SELECT MAX(id) FROM certs WHERE host = c.host) ORDER BY host LIMIT ?",
                        (MAX_ROWS,)).fetchall()
    out = []
    for r in rows:
        d = derive.cert_days(r["not_after"], r["days_left"], now)
        if not th.cert.enabled:
            sg = derive.sig(derive.UNKNOWN, {"days_left": d, "disabled": True}, "desligado")
        elif gap:
            sg = derive.sig(derive.UNKNOWN, {"days_left": d}, gap)
        else:
            sg = derive.sig(derive.cert_level(d, th), {"days_left": d}, derive.cert_reason(d, th, "vence"))
        out.append({"host": r["host"], "not_after": r["not_after"], "ts": r["ts"], "days_left": d, **sg})
    return out


def _quotas(conn, now, states, th) -> list[dict]:
    gap = derive._collector_gap(states, "quotas")
    rows = conn.execute(
        "SELECT q.provider, q.window, q.ts, q.used, q.lim FROM quotas q JOIN "
        "(SELECT provider, window, MAX(id) mid FROM quotas GROUP BY provider, window) m ON m.mid = q.id "
        "ORDER BY q.provider, q.window LIMIT ?", (MAX_ROWS,)).fetchall()
    out = []
    for r in rows:
        pct = None
        if r["lim"] and r["lim"] > 0 and r["used"] is not None:
            pct = round(100.0 * r["used"] / r["lim"], 1)
        if not th.quota.enabled:
            level, reason = derive.UNKNOWN, "desligado"
        elif gap:
            level, reason = derive.UNKNOWN, gap
        elif pct is None:
            level, reason = derive.UNKNOWN, "sem limite conhecido"
        else:
            level, reason = derive.quota_level(pct, th), derive.quota_reason(pct, th)
        out.append({"provider": r["provider"], "window": r["window"], "ts": r["ts"], "used": r["used"],
                    "limit": r["lim"], "pct": pct, "level": level, "reason": reason})
    return out


def _docker(conn, states) -> dict:
    st = states["docker"]
    row = conn.execute("SELECT detail FROM collector_runs WHERE collector = 'docker' AND ok = 1 "
                       "ORDER BY id DESC LIMIT 1").fetchone()
    d = _json(row["detail"]) if row else None
    if not isinstance(d, dict):
        return {"state": "sem dado", "collector": st["state"]}
    return {"state": st["state"], "age_s": st["age_s"], **{k: d[k] for k in ("total", "running", "down") if k in d}}


def _deploys(conn) -> list[dict]:
    rows = conn.execute("SELECT d.id, p.slug project, d.ts, d.ref, d.source, d.ok, d.note FROM deploys d "
                        "JOIN projects p ON p.id = d.project_id ORDER BY d.id DESC LIMIT 10").fetchall()
    return [{**dict(r), "ok": bool(r["ok"])} for r in rows]


def _databases(conn, states, th) -> dict:
    """Bloco Bancos: contagem por sinal e os piores. Banco sem projeto também entra aqui."""
    items = derive.database_items(conn, states, th)
    counts = {derive.GREEN: 0, derive.YELLOW: 0, derive.RED: 0, derive.UNKNOWN: 0}
    unmonitored = 0
    for i in items:
        if not i["monitored"]:
            unmonitored += 1
        else:
            counts[i["level"]] += 1
    monitored = [i for i in items if i["monitored"]]
    order = {derive.RED: 0, derive.YELLOW: 1, derive.UNKNOWN: 2, derive.GREEN: 3}
    monitored.sort(key=lambda i: (order[i["level"]], -((i["stats"] or {}).get("total_bytes") or 0), i["id"]))
    total = sum((i["stats"] or {}).get("total_bytes") or 0 for i in monitored)
    return {"count": len(items), "counts": counts, "unmonitored": unmonitored, "total_bytes": total,
            "worst": [{k: i[k] for k in ("id", "label", "project", "scope", "critical", "level", "reason")}
                      | {"total_bytes": (i["stats"] or {}).get("total_bytes")} for i in monitored[:5]]}


@router.get("/infra", summary="Visão Infra: host, serviços, backups, certs, quotas, docker, deploys")
def infra(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    now = derive._utcnow()
    states = derive.collector_states(conn, now)
    th = thresholds.load(conn)      # uma leitura da régua por requisição
    return {
        "sampled_at": iso(now),
        "host": _host(conn, now, states),
        "services": _services(conn),
        "backups": _backups(conn, now, states, th),
        "certs": _certs(conn, now, states, th),
        "quotas": _quotas(conn, now, states, th),
        "docker": _docker(conn, states),
        "deploys": _deploys(conn),
        "databases": _databases(conn, states, th),
        "free_tiers": dict(NOT_MONITORED),
        "dns": dict(NOT_MONITORED),
        "terminal_web": dict(NOT_MONITORED),
        "cofre": {"state": "não monitorado", "note": "zvault ainda não existe (projeto /data/git/z-one/z-vault)"},
    }


def _like_escape(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/knowledge", summary="Índice de ADRs, .docs e runbooks (só metadados)")
def knowledge(project: Optional[str] = Query(default=None, pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$"),
              kind: Optional[Literal["adr", "doc", "runbook"]] = None,
              q: Optional[str] = Query(default=None, max_length=100),
              limit: int = Query(default=200, ge=1, le=500),
              conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    where, args = [], []
    if project:
        where.append("k.project_id = ?")
        args.append(project_row(conn, project)["id"])
    if kind:
        where.append("k.kind = ?")
        args.append(kind)
    if q and CTRL_RE.search(q):
        raise HTTPException(status_code=422, detail="busca com caracteres de controle")
    if q and q.strip():
        where.append("k.title LIKE ? ESCAPE '\\'")
        args.append(f"%{_like_escape(q.strip())}%")
    sql = ("SELECT p.slug project, k.kind, k.path, k.title, k.mtime, k.size, k.seen_at FROM knowledge_docs k "
           "JOIN projects p ON p.id = k.project_id" + (" WHERE " + " AND ".join(where) if where else "") +
           " ORDER BY p.slug, k.kind, k.path LIMIT ?")
    rows = conn.execute(sql, (*args, limit)).fetchall()
    return {"sampled_at": iso(derive._utcnow()), "count": len(rows), "docs": [dict(r) for r in rows]}
