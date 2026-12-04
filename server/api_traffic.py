"""Tráfego de rede (leitura): GET /api/infra/traffic e a lista de interfaces em /api/settings/traffic_interfaces.

Nenhum handler lê /sys nem executa comando: a rota só devolve o anel do amostrador (processo da API) ou o histórico
do banco (coletor `trafego`). Só bytes agregados; nenhum IP, nome de peer ou destino. Ver .docs/infra-rede.md.
"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict

from server import thresholds, traffic, turbo
from server.auth import require_human_owner, Principal
from server.collectors import iso, parse_iso
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api", tags=["infra"])

Window = Literal["15m", "1h", "24h", "7d"]


def _pt(p: tuple) -> dict:
    return {"ts": iso(datetime.fromtimestamp(p[0], timezone.utc)), "rx_bps": round(p[1], 1), "tx_bps": round(p[2], 1)}


def _band(kind: str, cur: Optional[dict], th: thresholds.Traffic) -> dict:
    base = {"out_warn_mbps": th.out_warn_mbps, "out_danger_mbps": th.out_danger_mbps}
    if kind != "physical" or not th.enabled or (th.out_warn_mbps is None and th.out_danger_mbps is None):
        return {**base, "level": "unknown", "reason": "sem faixa"}
    if cur is None:
        return {**base, "level": "unknown", "reason": "sem dado"}
    mbps = traffic.to_mbps(cur["tx_bps"])
    warn = th.out_warn_mbps if th.out_warn_mbps is not None else float("inf")
    danger = th.out_danger_mbps if th.out_danger_mbps is not None else float("inf")
    level = thresholds.level_asc(mbps, warn, danger) if warn != float("inf") else \
        (thresholds.RED if mbps > danger else thresholds.GREEN)
    return {**base, "level": level, "reason": f"saída em {mbps:.2f} Mbps"}


def _db_points(conn: sqlite3.Connection, name: str, window: str, now: float) -> list[tuple]:
    since = iso(datetime.fromtimestamp(now - traffic.WINDOWS_DB[window] - traffic.DB_INTERVAL_S, timezone.utc))
    rows = []
    for r in conn.execute("SELECT ts, rx_bytes, tx_bytes FROM net_traffic WHERE iface = ? AND ts >= ? ORDER BY ts",
                          (name, since)):
        t = parse_iso(r["ts"])
        if t is not None:
            rows.append((t.timestamp(), r["rx_bytes"], r["tx_bytes"]))
    return traffic.series_from_rows(rows, traffic.BUCKET_S[window])


@router.get("/infra/traffic")
def get_traffic(window: Window = Query("15m"), conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    now = time.time()
    th = thresholds.load(conn).traffic
    sampler = traffic.SAMPLER
    live = sampler.snapshot() if sampler is not None else {}
    names = list(sampler.names) if sampler is not None else traffic.configured_names(conn)
    out = []
    for name in names:
        kind = traffic.kind_of(name)
        ring = live.get(name, {"points": [], "unavailable": False})
        ring_pts = ring["points"]
        last = ring_pts[-1] if ring_pts else None
        if window in traffic.WINDOWS_RING:
            pts = [p for p in ring_pts if p[0] >= now - traffic.WINDOWS_RING[window]]
        else:
            pts = _db_points(conn, name, window, now)
        cur_src = last if last is not None else (pts[-1] if pts else None)
        cur = None
        if cur_src is not None:
            cur = {"rx_bps": round(cur_src[1], 1), "tx_bps": round(cur_src[2], 1),
                   "age_s": max(0, int(now - cur_src[0]))}
        fresh = cur is not None and cur["age_s"] <= traffic.GAP_FACTOR * traffic.INTERVAL_S
        if ring["unavailable"]:
            state = "unavailable"
        elif sampler is None or (last is None and not fresh):
            state = "unknown"
        else:
            state = "ok" if fresh else "stale"
        peak = {"rx_bps": round(max((p[1] for p in pts), default=0), 1),
                "tx_bps": round(max((p[2] for p in pts), default=0), 1)} if pts else {"rx_bps": None, "tx_bps": None}
        out.append({"name": name, "label": traffic.label_of(name, kind), "kind": kind,
                    "points": [_pt(p) for p in pts], "current": cur,
                    "peak": peak, "state": state, "band": _band(kind, cur if state == "ok" else None, th)})
    return {"interfaces": out, "window": window, "sampled_at": iso(datetime.fromtimestamp(now, timezone.utc)),
            "interval_s": traffic.INTERVAL_S if window in traffic.WINDOWS_RING else traffic.BUCKET_S[window],
            "sampler": sampler is not None}


def _live_item(point: Optional[tuple], unavailable: bool, now: float, build) -> tuple[Optional[dict], str]:
    if point is None:
        return None, "unavailable" if unavailable else "unknown"
    age = max(0, int(now - point[0]))
    if unavailable or age > traffic.GAP_FACTOR * traffic.INTERVAL_S:
        return None, "unavailable" if unavailable else "stale"
    return build(age), "ok"


@router.get("/infra/live")
def get_live() -> dict:
    """CPU e memória do host medidos pelo amostrador da API (média real de 5 s, como o btop). Só leitura de /proc."""
    now = time.time()
    sampler = traffic.SAMPLER
    lv = sampler.live() if sampler is not None else {"cpu": None, "cpu_unavailable": False, "mem": None, "mem_unavailable": False}
    cpu, cpu_state = _live_item(lv["cpu"], lv["cpu_unavailable"], now, lambda age: {
        "percent": round(lv["cpu"][1], 1), "age_s": age, "window_s": round(lv["cpu"][2], 1)})
    mem, mem_state = _live_item(lv["mem"], lv["mem_unavailable"], now, lambda age: {
        "percent": round(lv["mem"][1], 1), "age_s": age, "total_bytes": lv["mem"][2], "available_bytes": lv["mem"][3]})
    return {"cpu": cpu, "cpu_state": cpu_state, "mem": mem, "mem_state": mem_state,
            "sampled_at": iso(datetime.fromtimestamp(now, timezone.utc)), "interval_s": traffic.INTERVAL_S,
            "sampler": sampler is not None}


@router.get("/infra/turbo")
def get_turbo(request: Request, since: Optional[float] = Query(None, ge=0, allow_inf_nan=False)) -> dict:
    """Turbo Watcher: pontos reais de 200 ms (tráfego por interface, CPU de janela de 1 s, memória) desde `since` (ms epoch, exclusivo).

    Resposta compacta em colunas. Liga ou renova a concessão de 15 s do amostrador rápido; sem chamadas ele dorme. Não lê /sys
    nem /proc aqui. Limite por IP (balde de fichas): 429 com Retry-After quando excede.
    """
    key = request.headers.get("x-real-ip") or (request.client.host if request.client else "?")
    if not turbo.GATE.allow(key[:64]):
        raise HTTPException(status_code=429, detail="muitas chamadas ao turbo", headers={"Retry-After": "1"})
    sm = turbo.SAMPLER
    if sm is None:
        return {"status": "off", "interval_s": turbo.INTERVAL_S, "lease_s": turbo.LEASE_S, "interfaces": [],
                "state": {"ifaces": {}, "cpu": "unavailable", "mem": "unavailable"}, "now": int(time.time() * 1000),
                "cols": {"ts": [], "rx": {}, "tx": {}, "cpu": [], "mem": []}}
    sm.renew()
    snap = sm.snapshot(since)
    fr, names = snap["frames"], snap["names"]
    r1 = lambda v: None if v is None else round(v, 1)  # noqa: E731
    cols = {"ts": [int(round(f[0] * 1000)) for f in fr],
            "rx": {n: [r1(f[1][n][0]) if f[1].get(n) else None for f in fr] for n in names},
            "tx": {n: [r1(f[1][n][1]) if f[1].get(n) else None for f in fr] for n in names},
            "cpu": [r1(f[2]) for f in fr], "mem": [r1(f[3]) for f in fr]}
    return {"status": "warming" if snap["warming"] else "ok", "interval_s": turbo.INTERVAL_S, "lease_s": turbo.LEASE_S,
            "interfaces": [{"name": n, "kind": snap["kinds"].get(n, "other"),
                            "label": traffic.label_of(n, snap["kinds"].get(n, "other"))} for n in names],
            "state": snap["state"], "now": int(round(snap["now"] * 1000)), "cols": cols}


class Interfaces(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    interfaces: list[str]


@router.get("/settings/traffic_interfaces")
def get_interfaces(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    saved = traffic.saved_names(conn)
    return {"interfaces": traffic.configured_names(conn), "configured": saved, "default": saved is None}


@router.put("/settings/traffic_interfaces", dependencies=[Depends(require_write)])
def put_interfaces(body: Interfaces, _owner: Principal = Depends(require_human_owner),
                   conn: sqlite3.Connection = Depends(get_conn)):
    from fastapi import HTTPException
    names = body.interfaces
    if len(names) > traffic.MAX_IFACES or len(set(names)) != len(names) or not all(traffic.valid_name(n) for n in names):
        raise HTTPException(status_code=422, detail="lista inválida: até 8 nomes únicos [a-z0-9_.-]{1,15}, "
                                                    "fora lo, docker0, br-* e veth*")
    conn.execute("INSERT INTO ui_settings (key, value_json, updated_at) VALUES (?, ?, datetime('now')) "
                 "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
                 (traffic.SETTINGS_KEY, json.dumps({"interfaces": names})))
    conn.commit()
    return {"interfaces": traffic.configured_names(conn), "configured": names, "default": False}
