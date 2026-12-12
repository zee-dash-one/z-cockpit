"""Coletor docker: `docker ps -a --format '{{json .}}'` e o mapa projeto -> container.

Sem acesso ao docker (binário ausente, sem permissão no socket, daemon fora) o resultado é
`unavailable`: nunca vira verde. O mapa vem de COCKPIT_DOCKER_MAP / COCKPIT_DOCKER_MAP_FILE.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from server.collectors import CollectResult
from server.collectors._util import read_snapshot, run_cmd, safe_env
from server.config import docker_map, host_snapshot_dir

TIMEOUT = 10
MAX_CONTAINERS = 2000


def _real_ps() -> str:
    snap = host_snapshot_dir()
    if snap:
        import os
        return read_snapshot(os.path.join(snap, "docker-ps.jsonl"))
    rc, out = run_cmd(["docker", "ps", "-a", "--format", "{{json .}}"], TIMEOUT, env=safe_env())
    if rc != 0:
        raise PermissionError("docker ps falhou")
    return out


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    ps = sources.get("docker_ps") or _real_ps
    mapping = sources.get("docker_map")
    if mapping is None:
        mapping = docker_map()
    try:
        raw = ps()
    except TimeoutError:
        return CollectResult(status="unavailable", error="docker não respondeu (timeout)")
    except (FileNotFoundError, PermissionError, OSError):
        return CollectResult(status="unavailable", error="docker indisponível (ausente ou sem permissão)")
    res = CollectResult()
    states: dict[str, str] = {}
    clean: set[str] = set()      # parou com saída 0: parada de propósito (sob demanda ou pelo Hil), não é falha
    for line in raw.splitlines()[:MAX_CONTAINERS]:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            names = str(obj["Names"]).split(",")
            state = str(obj.get("State") or "").lower() or "unknown"
            clean_stop = state == "exited" and str(obj.get("Status") or "").startswith("Exited (0)")
        except (ValueError, KeyError, TypeError, AttributeError):
            res.warnings.append("linha de docker ps ilegível")
            continue
        for n in names:
            states[n.strip()] = state
            if clean_stop:
                clean.add(n.strip())
    running = sum(1 for s in states.values() if s == "running")
    mapped = {}
    for slug, container in mapping.items():
        st = states.get(container)
        mapped[slug] = {"container": container, "state": st or "ausente", "running": st == "running"}
    down = sorted(n for n, s in states.items() if s != "running" and n not in clean)[:20]
    stopped = sorted(clean)[:20]
    res.items = len(states)
    res.detail = {"total": len(states), "running": running, "down": down, "stopped": stopped, "mapped": mapped}
    res.warnings = res.warnings[:5]
    return res
