"""Apoio dos testes de rede: fontes falsas (resolve/connect), retrato do Tailscale e marcação de coletor."""

from __future__ import annotations

import json
import os
import time
from datetime import timedelta

from server.collectors import iso

GOOD_TS = {"backend_state": "Running", "self_online": True, "hostname": "z-server-01", "peers_total": 27,
           "peers_online": 12}


def tailscale_text(**over) -> str:
    return json.dumps({**GOOD_TS, **over})


def snap_reader(text):
    return lambda: text


def fake_sources(connect=None, resolve=None, ts=None, **extra) -> dict:
    """Fontes injetadas: resolve devolve um IP público de documentação; connect responde na hora."""
    src = {"net_resolve": resolve or (lambda host: ["93.184.216.34"]),
           "net_connect": connect or (lambda ip, port, timeout: None)}
    if ts is not None:
        src["tailscale_snapshot"] = snap_reader(ts) if isinstance(ts, str) else ts
    src.update(extra)
    return src


def mark(conn, name, when, ok=1, items=1, error=None):
    conn.execute("INSERT INTO collector_runs (collector, started_at, ended_at, ok, items, error) VALUES (?,?,?,?,?,?)",
                 (name, iso(when), iso(when), ok, items, error))
    conn.commit()


def add_target(conn, label="t1", kind="tcp", host="example.org", port=443, enabled=1) -> int:
    cur = conn.execute("INSERT INTO net_targets (label, kind, host, port, enabled) VALUES (?,?,?,?,?)",
                       (label, kind, host, port, enabled))
    conn.commit()
    return cur.lastrowid


def add_sample(conn, target_id, when, ok=1, latency=20, error=None, detail=None):
    conn.execute("INSERT INTO net_samples (target_id, ts, ok, latency_ms, error, detail) VALUES (?,?,?,?,?,?)",
                 (target_id, iso(when), ok, latency, error, json.dumps(detail) if detail else None))
    conn.commit()


def add_ts_sample(conn, when, **over):
    det = {**GOOD_TS, **over}
    up = det["backend_state"] == "Running" and det["self_online"]
    add_sample(conn, None, when, ok=1 if up else 0, latency=None, detail=det)


def old_file(path, seconds=3600):
    t = time.time() - seconds
    os.utime(path, (t, t))
