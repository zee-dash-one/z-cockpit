"""Visões Infra e Conhecimento (leitura). Nenhum handler executa comando, abre rede ou lê arquivo.

- GET /api/infra: último sample do zlab-dashboard, serviços, backups, certs, quotas, docker, deploys, bancos e rede.
- GET /api/infra/summary: o InfraPulse, cinco itens (rede, backup, bancos, certificados, quotas) com estado e nível.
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
        "WHERE q.used IS NOT NULL "          # linha "encerrada" (conta inativa do ninerouter) não aparece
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
    rows = conn.execute("SELECT d.id, p.slug project, d.ts, d.ref, d.source, d.ok, d.note, d.env, d.commit_sha, "
                        "d.job_id FROM deploys d "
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


def _network_block(conn, now, states, th) -> dict:
    """Resumo da rede para o /api/infra (o detalhe fica em /api/network)."""
    ov = derive.network_overview(conn, now, states, th)
    live = [ov["tailscale"], *[t for t in ov["targets"] if t["enabled"]]]
    tsc = ov["tailscale"]
    return {"state": ov["state"], "level": ov["level"], "reason": ov["reason"], "observed_at": ov["observed_at"],
            "age_s": ov["age_s"], "stale": ov["stale"], "targets": len(ov["targets"]),
            "targets_enabled": len(live) - 1, "failing": sum(1 for p in live if p["state"] == "ok" and p["level"] == derive.RED),
            "tailscale": {k: tsc[k] for k in ("state", "level", "backend_state", "self_online", "peers_total", "peers_online")}}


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
        "network": _network_block(conn, now, states, th),
        "free_tiers": dict(NOT_MONITORED),
        "dns": dict(NOT_MONITORED),
        "terminal_web": dict(NOT_MONITORED),
        "cofre": derive.vault_overview(conn, now, states, th),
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


# ---------------------------------------------------------------- InfraPulse

OBS_STATES = ("ok", "unknown", "stale", "failed", "na")
HREF_INFRA, HREF_BANCOS = "#/infra", "#/bancos"


def pulse_item(id_: str, label: str, state: str, level: str, reason: str, observed_at: Optional[str],
               age_s: Optional[int], href: str) -> dict:
    """Único construtor dos itens: o nível NUNCA é verde quando o estado não é `ok` (dado ausente, velho, falho ou
    não aplicável). Estado e nível são independentes: `ok` diz que a observação é fresca; o nível diz a saúde."""
    if state not in OBS_STATES:
        raise ValueError(state)
    if state == "na" or level not in derive.RANK:
        level = derive.UNKNOWN
    level = derive.cap_level(state, level)
    return {"id": id_, "label": label, "state": state, "level": level, "reason": reason, "observed_at": observed_at,
            "age_s": age_s, "detail_href": href}


def _collector_item(id_, label, href, states, name, level, reason, state=None) -> dict:
    """Item cujo frescor é o do coletor. `state` explícito vale quando o coletor está ok mas falta dado."""
    st = states[name]
    obs = state or st["state"]
    if st["state"] != "ok":
        obs = st["state"]
    return pulse_item(id_, label, obs, level, reason, st["last_ok_at"], st["age_s"], href)


def _pulse_rede(conn, now, states, th) -> dict:
    ov = derive.network_overview(conn, now, states, th)
    if not ov["enabled"]:
        return pulse_item("rede", "Rede", "na", derive.UNKNOWN, "monitoramento de rede desligado", None, None, HREF_INFRA)
    return pulse_item("rede", "Rede", ov["state"], ov["level"], ov["reason"], ov["observed_at"], ov["age_s"], HREF_INFRA)


def _pulse_backup(conn, now, states, th) -> dict:
    if not th.backup.enabled:
        return pulse_item("backup", "Backup", "na", derive.UNKNOWN, "sinal desligado na régua", None, None, HREF_INFRA)
    services = [r["service"] for r in conn.execute("SELECT DISTINCT service FROM backups ORDER BY service LIMIT ?",
                                                   (MAX_ROWS,))]
    st = states["backups"]
    if st["state"] != "ok":
        return _collector_item("backup", "Backup", HREF_INFRA, states, "backups", derive.UNKNOWN,
                               derive._collector_gap(states, "backups") or "")
    sigs = [(sv, derive.backup_signal(conn, sv, now, states, th)) for sv in services]
    sigs = [(sv, sg) for sv, sg in sigs if sg is not None]
    if not sigs:
        return _collector_item("backup", "Backup", HREF_INFRA, states, "backups", derive.UNKNOWN,
                               "nenhum backup observado", state="unknown")
    level = derive.worst(sg["level"] for _, sg in sigs)
    top = next((sv, sg) for sv, sg in sigs if sg["level"] == level)
    reason = f"{top[0]}: {top[1]['reason']}" if len(sigs) > 1 else top[1]["reason"]
    return _collector_item("backup", "Backup", HREF_INFRA, states, "backups", level, reason)


def _pulse_bancos(conn, now, states, th) -> dict:
    items = [i for i in derive.database_items(conn, states, th, only_sqlite=True)]
    if not th.database.enabled:
        return pulse_item("bancos", "Bancos", "na", derive.UNKNOWN, "sinal desligado na régua", None, None, HREF_BANCOS)
    if not items:
        return pulse_item("bancos", "Bancos", "na", derive.UNKNOWN, "nenhum banco SQLite registrado", None, None, HREF_BANCOS)
    st = states["sqlite"]
    if st["state"] != "ok":
        return _collector_item("bancos", "Bancos", HREF_BANCOS, states, "sqlite", derive.UNKNOWN,
                               derive._collector_gap(states, "sqlite") or "")
    unseen = [i for i in items if i["stats"] is None]
    level = derive.worst(i["level"] for i in items)
    top = [i for i in items if i["level"] == level and level in derive.RANK]
    if level == derive.GREEN:
        reason = f"{len(items)} banco(s) saudável(is)"
    elif top:
        reason = "; ".join(f"{i['label']}: {i['reason']}" for i in top[:3])
    else:
        reason = "nenhum banco com medição"
    if unseen and len(unseen) < len(items):
        reason += f" | {len(unseen)} banco(s) sem medição ainda"
    return _collector_item("bancos", "Bancos", HREF_BANCOS, states, "sqlite", level, reason,
                           state="unknown" if unseen else None)


def _pulse_certs(conn, now, states, th) -> dict:
    hosts = derive.cert_hosts(conn)
    if not th.cert.enabled:
        return pulse_item("certificados", "Certificados", "na", derive.UNKNOWN, "sinal desligado na régua", None, None, HREF_INFRA)
    if not hosts:
        return pulse_item("certificados", "Certificados", "na", derive.UNKNOWN, "nenhum certificado monitorado",
                          None, None, HREF_INFRA)
    st = states["tls"]
    if st["state"] != "ok":
        return _collector_item("certificados", "Certificados", HREF_INFRA, states, "tls", derive.UNKNOWN,
                               derive._collector_gap(states, "tls") or "")
    days: list[tuple[str, int]] = []
    for h in sorted(hosts):
        r = conn.execute("SELECT not_after, days_left FROM certs WHERE host = ? ORDER BY id DESC LIMIT 1", (h,)).fetchone()
        if r is not None:
            days.append((h, derive.cert_days(r["not_after"], r["days_left"], now)))
    missing = len(hosts) - len(days)
    if not days:
        return _collector_item("certificados", "Certificados", HREF_INFRA, states, "tls", derive.UNKNOWN,
                               "sem leitura de certificado ainda", state="unknown")
    host, d = min(days, key=lambda t: t[1])
    level = derive.cert_level(d, th)
    reason = f"{host}: {derive.cert_reason(d, th)}"
    if missing:
        reason += f" | {missing} host(s) sem leitura"
    return _collector_item("certificados", "Certificados", HREF_INFRA, states, "tls", level, reason,
                           state="unknown" if missing else None)


def _pulse_quotas(conn, now, states, th) -> dict:
    if not th.quota.enabled:
        return pulse_item("quotas", "Quotas", "na", derive.UNKNOWN, "sinal desligado na régua", None, None, HREF_INFRA)
    ov = derive.quota_overview(conn, states, th)       # pior janela diária/semanal/mensal; 1m e 30m são rate limit
    st = states["quotas"]
    state = "unknown" if st["state"] == "ok" and ov["value"] is None else None
    return _collector_item("quotas", "Quotas", HREF_INFRA, states, "quotas", ov["level"], ov["reason"], state=state)


def _pulse_cofre(conn, now, states, th) -> dict:
    ov = derive.vault_overview(conn, now, states, th)
    return pulse_item("cofre", "Cofre", ov["state"], ov["level"], ov["reason"], ov["observed_at"], ov["age_s"],
                      HREF_INFRA + "/cofre")


@router.get("/infra/summary", summary="InfraPulse: rede, backup, bancos, certificados e quotas (estado e nível)")
def infra_summary(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    now = derive._utcnow()
    states = derive.collector_states(conn, now)
    th = thresholds.load(conn)
    return {"sampled_at": iso(now), "items": [
        _pulse_rede(conn, now, states, th), _pulse_backup(conn, now, states, th),
        _pulse_bancos(conn, now, states, th), _pulse_certs(conn, now, states, th),
        _pulse_quotas(conn, now, states, th), _pulse_cofre(conn, now, states, th)]}
