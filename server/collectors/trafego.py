"""Coletor `trafego` (60 s): grava os contadores de bytes de cada interface em `net_traffic`.

Só números agregados (rx_bytes, tx_bytes) lidos de /sys/class/net; nenhum IP, peer ou destino. A taxa é calculada na
leitura da rota (ver server/traffic.py). Falha de leitura de uma interface = linha ausente (nunca zero).

`sources`: `net_sys_root` (Path/str, só testes).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from server import traffic
from server.collectors import CollectResult, iso


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    root = Path(sources["net_sys_root"]) if sources.get("net_sys_root") else None
    names = traffic.configured_names(conn, root)
    if not names:
        return CollectResult(status="unavailable", error="nenhuma interface de rede encontrada")
    ts, items, missing = iso(now), 0, []
    for n in names:
        c = traffic.read_counters(n, root)
        if c is None:
            missing.append(n)
            continue
        conn.execute("INSERT OR REPLACE INTO net_traffic (iface, ts, rx_bytes, tx_bytes) VALUES (?,?,?,?)",
                     (n, ts, c[0], c[1]))
        items += 1
    conn.commit()
    if items == 0:
        return CollectResult(status="failed", error="não consegui ler os contadores de nenhuma interface")
    res = CollectResult(items=items, detail={"interfaces": items})
    if missing:
        res.warnings.append(f"{len(missing)} interface(s) sem leitura")
    return res
