"""Coletor de cotas: parse da saída de `agent-control.sh status` e `rate-limiter.sh status`.

Linha malformada é ignorada e vira aviso; nunca derruba o coletor. Cabeçalho de colunas trocado
invalida a saída inteira do script (formato inesperado: melhor sem dado do que dado trocado).

Gravação em `quotas`:
- agent-control: provider `<agente>:<unidade>`, window = período (daily|weekly|monthly);
- rate-limiter: provider `<agente>:<unidade>`, window `1m` e `30m`.
"""

from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime

from server.collectors import CollectResult, clip, iso
from server.collectors._util import read_snapshot, run_cmd, safe_env
from server.config import agent_control_path, host_snapshot_dir, rate_limiter_path

TIMEOUT = 15
MAX_NUM = 10**15
EXPECTED_HEADER = ["AGENTE", "PERIODO", "UNIDADE", "USADO", "LIMITE", "PCT"]
AGENT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
PERIODS = ("daily", "weekly", "monthly")
UNITS = ("tokens", "requests")

CONTROL_ROW = re.compile(
    r"^\s*(?P<agent>\S+)\s*\|\s*(?P<period>\w+)\s*\|\s*(?P<unit>\w+)\s*\|\s*(?P<used>\d{1,20})\s*\|\s*"
    r"(?P<lim>\d{1,20})\s*\|\s*(?P<pct>\d{1,6})%\s*$"
)
RATE_ROW = re.compile(
    r"^\s*(?P<agent>\S+)\s*\|\s*(?P<unit>\w+)\s*\|\s*1m:\s*(?P<u1>\d{1,20})\s*/\s*(?P<l1>\d{1,20})\s*\|\s*"
    r"30m:\s*(?P<u30>\d{1,20})\s*/\s*(?P<l30>\d{1,20})\s*$"
)


class BadFormat(Exception):
    pass


def parse_agent_control(text: str) -> tuple[list[tuple[str, str, int, int]], list[str]]:
    """-> ([(provider, window, used, lim)], avisos). Levanta BadFormat se o cabeçalho de colunas for outro."""
    rows, warns = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("==="):
            continue
        if "AGENTE" in line.upper() and "|" in line:
            cols = [c.strip().upper() for c in line.split("|")]
            if cols != EXPECTED_HEADER:
                raise BadFormat("cabeçalho de colunas inesperado")
            continue
        m = CONTROL_ROW.match(raw)
        if not m:
            warns.append(f"linha ignorada: {clip(line, 60)!r}")
            continue
        agent, period, unit = m["agent"].lower(), m["period"].lower(), m["unit"].lower()
        used, lim = int(m["used"]), int(m["lim"])
        if (not AGENT_RE.match(agent) or period not in PERIODS or unit not in UNITS
                or used > MAX_NUM or lim > MAX_NUM):
            warns.append(f"linha ignorada (valor fora do esperado): {clip(line, 60)!r}")
            continue
        rows.append((f"{agent}:{unit}", period, used, lim))
    return rows, warns


def parse_rate_limiter(text: str) -> tuple[list[tuple[str, str, int, int]], list[str]]:
    rows, warns = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("==="):
            continue
        m = RATE_ROW.match(raw)
        if not m:
            warns.append(f"linha ignorada: {clip(line, 60)!r}")
            continue
        agent, unit = m["agent"].lower(), m["unit"].lower()
        nums = [int(m[k]) for k in ("u1", "l1", "u30", "l30")]
        if not AGENT_RE.match(agent) or unit not in UNITS or any(n > MAX_NUM for n in nums):
            warns.append(f"linha ignorada (valor fora do esperado): {clip(line, 60)!r}")
            continue
        rows.append((f"{agent}:{unit}", "1m", nums[0], nums[1]))
        rows.append((f"{agent}:{unit}", "30m", nums[2], nums[3]))
    return rows, warns


def _real(path: str, snapshot_name: str = ""):
    def call() -> str:
        snap = host_snapshot_dir()
        if snap and snapshot_name:
            return read_snapshot(os.path.join(snap, snapshot_name))
        rc, out = run_cmd([path, "status"], TIMEOUT, env=safe_env())
        if rc != 0:
            raise OSError(f"{path} saiu com {rc}")
        return out
    return call


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    ts = iso(now)
    res = CollectResult()
    jobs = [
        ("agent-control", sources.get("quotas_agent_control") or _real(agent_control_path(), "agent-control.txt"), parse_agent_control),
        ("rate-limiter", sources.get("quotas_rate_limiter") or _real(rate_limiter_path(), "rate-limiter.txt"), parse_rate_limiter),
    ]
    failures = 0
    for label, get, parse in jobs:
        try:
            text = get()
            rows, warns = parse(text)
        except BadFormat as exc:
            failures += 1
            res.warnings.append(f"{label}: {exc}")
            continue
        except (OSError, TimeoutError) as exc:
            failures += 1
            res.warnings.append(f"{label}: indisponível ({type(exc).__name__})")
            continue
        res.warnings += [f"{label}: {w}" for w in warns]
        for provider, window, used, lim in rows:
            if not conn.execute("SELECT 1 FROM quotas WHERE provider=? AND window=? AND ts=?",
                                (provider, window, ts)).fetchone():
                conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES (?,?,?,?,?)",
                             (provider, window, ts, used, lim))
            res.items += 1
    conn.commit()
    res.warnings = res.warnings[:20]
    if failures == len(jobs):
        res.status = "unavailable"
        res.error = "; ".join(res.warnings)[:300] or "sem dados"
    return res
