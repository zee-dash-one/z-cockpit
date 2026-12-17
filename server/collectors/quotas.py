"""Coletor de cotas: parse da saída de `agent-control.sh status` e `rate-limiter.sh status`.

Linha malformada é ignorada e vira aviso; nunca derruba o coletor. Cabeçalho de colunas trocado
invalida a saída inteira do script (formato inesperado: melhor sem dado do que dado trocado).

Gravação em `quotas`:
- agent-control: provider `<agente>:<unidade>`, window = período (daily|weekly|monthly);
- rate-limiter: provider `<agente>:<unidade>`, window `1m` e `30m`;
- Codex: com conta paga (janelas de 5 h/semanal no retrato `codex-quota.json`) as linhas `codex:*` do agent-control (teto local) não são
  gravadas; sem conta paga valem as locais. As janelas da conta aparecem em `overview.codex_windows`;
- opencode-usage (retrato `opencode-usage.json`): `opencode:requests`, `opencode:tokens` e `opencode:free_hits`
  com `lim = NO_CEILING` (sem teto). Lido com sucesso, substitui as linhas `opencode:*` do agent-control.
- claude-usage (retrato `claude-usage.json`, transcritos do Claude Code): `claude:requests` e `claude:tokens` nas três
  janelas com o uso medido. O teto semanal continua o do `limits.conf` (linha `claude:*` weekly do agent-control);
  diário e mensal ficam sem teto. Lido com sucesso, substitui as linhas `claude:*` do agent-control.
- grok-usage (retrato `grok-usage.json`, saída de `grok-usage-report.py --json`): `grok:plan` em
  `weekly|monthly`, used em centésimos do percentual, lim = 10000 e `reset_at` da janela.
  Lido com sucesso, essa linha deixa de vir de qualquer outra fonte. `kind` team ou no_billing grava zero linhas.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from server.collectors import CollectResult, clip, iso
from server.collectors._util import read_snapshot, run_cmd, safe_env
from server.codex_quota import codex_local_applies
from server.config import agent_control_path, host_snapshot_dir, rate_limiter_path

TIMEOUT = 15
MAX_NUM = 10**15
EXPECTED_HEADER = ["AGENTE", "PERIODO", "UNIDADE", "USADO", "LIMITE", "PCT"]
AGENT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
PERIODS = ("daily", "weekly", "monthly")
UNITS = ("tokens", "requests")
NO_CEILING = 999999999
GROK_LIM = 10_000
GROK_KEYS = {"v", "generated_at", "kind", "plan", "partial", "payg_mode", "windows", "rows"}
GROK_WINDOW_KEYS = {"period", "used_pct", "resets_at", "partial"}
GROK_ROW_KEYS = {"provider", "window", "used", "lim"}
GROK_KINDS = {"plan", "team", "no_billing"}
GROK_PERIODS = ("weekly", "monthly")
GROK_PLAN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .+-]{0,31}$")
GROK_MODE_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
GROK_STAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
USAGE_FIELDS = ("requests", "tokens_in", "tokens_out", "free_requests", "paid_requests", "free_limit_hits",
                "last_free_limit_at", "retry_after_ms_max", "cost_usd", "top_models")
USAGE_INTS = ("requests", "tokens_in", "tokens_out", "free_requests", "paid_requests", "free_limit_hits",
              "retry_after_ms_max")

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


def _int_ok(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= MAX_NUM


def parse_opencode_usage(text: str) -> tuple[list[tuple[str, str, int, int]], list[str]]:
    """Valida estrito o JSON de `opencode-usage.py`. Formato estranho: BadFormat (sem dado é melhor que dado trocado)."""
    try:
        doc = json.loads(text)
    except ValueError as exc:
        raise BadFormat("JSON inválido") from exc
    if not isinstance(doc, dict) or set(doc) != {"v", "generated_at", "windows"} or doc["v"] != 1 \
            or isinstance(doc["v"], bool) or not isinstance(doc["generated_at"], str):
        raise BadFormat("formato do retrato do OpenCode inesperado")
    wins = doc["windows"]
    if not isinstance(wins, dict) or set(wins) != set(PERIODS):
        raise BadFormat("janelas do OpenCode inesperadas")
    for w in wins.values():
        if not isinstance(w, dict) or set(w) != set(USAGE_FIELDS):
            raise BadFormat("campos da janela do OpenCode inesperados")
        if not all(_int_ok(w[k]) for k in USAGE_INTS):
            raise BadFormat("valor numérico do OpenCode fora do esperado")
        cost = w["cost_usd"]
        if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not 0 <= cost <= MAX_NUM:
            raise BadFormat("custo do OpenCode fora do esperado")
        if w["last_free_limit_at"] is not None and not isinstance(w["last_free_limit_at"], str):
            raise BadFormat("data do OpenCode fora do esperado")
        if not isinstance(w["top_models"], list) or len(w["top_models"]) > 5:
            raise BadFormat("top_models do OpenCode fora do esperado")
    rows = []
    for period in PERIODS:
        w = wins[period]
        rows.append(("opencode:requests", period, w["requests"], NO_CEILING))
        rows.append(("opencode:tokens", period, w["tokens_in"] + w["tokens_out"], NO_CEILING))
    rows.append(("opencode:free_hits", "daily", wins["daily"]["free_limit_hits"], NO_CEILING))
    return rows, []


def parse_claude_usage(text: str) -> tuple[list[tuple[str, str, int, int]], list[str]]:
    """Valida estrito o JSON de `claude-usage.py`. Formato estranho: BadFormat."""
    try:
        doc = json.loads(text)
    except ValueError as exc:
        raise BadFormat("JSON inválido") from exc
    if not isinstance(doc, dict) or set(doc) != {"v", "generated_at", "windows"} or doc["v"] != 1 \
            or isinstance(doc["v"], bool) or not isinstance(doc["generated_at"], str):
        raise BadFormat("formato do retrato do Claude inesperado")
    wins = doc["windows"]
    if not isinstance(wins, dict) or set(wins) != set(PERIODS):
        raise BadFormat("janelas do Claude inesperadas")
    rows = []
    for period in PERIODS:
        w = wins[period]
        if not isinstance(w, dict) or set(w) != {"requests", "tokens_in", "tokens_out", "top_models"} \
                or not all(_int_ok(w[k]) for k in ("requests", "tokens_in", "tokens_out")):
            raise BadFormat("janela do Claude fora do esperado")
        rows.append(("claude:requests", period, w["requests"], NO_CEILING))
        rows.append(("claude:tokens", period, w["tokens_in"] + w["tokens_out"], NO_CEILING))
    return rows, []


def _grok_hundredths(pct: float) -> int:
    return int((Decimal(str(pct)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def parse_grok_usage(text: str) -> tuple[list[tuple[str, str, int, int, str]], list[str]]:
    """Valida estrito o JSON de `grok-usage-report.py --json`. Formato estranho: BadFormat."""
    try:
        doc = json.loads(text)
    except ValueError as exc:
        raise BadFormat("JSON inválido") from exc
    if not isinstance(doc, dict) or set(doc) != GROK_KEYS or doc["v"] != 1 or isinstance(doc["v"], bool):
        raise BadFormat("formato do retrato do Grok inesperado")
    if not isinstance(doc["generated_at"], str) or not GROK_STAMP_RE.fullmatch(doc["generated_at"]):
        raise BadFormat("data do retrato do Grok fora do esperado")
    kind = doc["kind"]
    if kind not in GROK_KINDS or not isinstance(doc["partial"], bool):
        raise BadFormat("tipo do retrato do Grok fora do esperado")
    plan, mode = doc["plan"], doc["payg_mode"]
    if plan is not None and (not isinstance(plan, str) or not GROK_PLAN_RE.fullmatch(plan)):
        raise BadFormat("plano do Grok fora do esperado")
    if mode is not None and (not isinstance(mode, str) or not GROK_MODE_RE.fullmatch(mode)):
        raise BadFormat("modo do Grok fora do esperado")
    windows, raw_rows = doc["windows"], doc["rows"]
    if not isinstance(windows, list) or not isinstance(raw_rows, list) or len(windows) > len(GROK_PERIODS):
        raise BadFormat("janelas do Grok inesperadas")
    if kind != "plan":
        if windows or raw_rows or plan is not None or mode is not None or doc["partial"] is not False:
            raise BadFormat("retrato do Grok sem percentual não pode trazer linha")
        return [], []
    if not plan or len(windows) != len(raw_rows) or not windows:
        raise BadFormat("retrato do plano do Grok incompleto")
    rows = []
    seen = set()
    for window, row in zip(windows, raw_rows):
        if not isinstance(window, dict) or set(window) != GROK_WINDOW_KEYS:
            raise BadFormat("campos da janela do Grok inesperados")
        if not isinstance(row, dict) or set(row) != GROK_ROW_KEYS:
            raise BadFormat("campos da linha do Grok inesperados")
        period = window["period"]
        pct = window["used_pct"]
        if period not in GROK_PERIODS or period in seen or period != row["window"] or row["provider"] != "grok:plan":
            raise BadFormat("linha do Grok fora do esperado")
        if not isinstance(window["partial"], bool) or not isinstance(window["resets_at"], str) \
                or not GROK_STAMP_RE.fullmatch(window["resets_at"]):
            raise BadFormat("reset do Grok fora do esperado")
        if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not 0 <= pct <= 100:
            raise BadFormat("percentual do Grok fora do esperado")
        used, lim = row["used"], row["lim"]
        if not _int_ok(used) or used > GROK_LIM or lim != GROK_LIM or _grok_hundredths(pct) != used:
            raise BadFormat("centésimos do Grok fora do esperado")
        seen.add(period)
        rows.append(("grok:plan", period, used, lim, window["resets_at"]))
    order = {name: i for i, name in enumerate(GROK_PERIODS)}
    if rows != sorted(rows, key=lambda item: order[item[1]]):
        raise BadFormat("janelas do Grok fora de ordem")
    return rows, []


def _real(path: str, snapshot_name: str = ""):
    def call() -> str:
        snap = host_snapshot_dir()
        if snap and snapshot_name:
            return read_snapshot(os.path.join(snap, snapshot_name))
        if not path:  # fonte que só existe como retrato do host
            raise OSError("retrato do host não configurado")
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
        ("opencode-usage", sources.get("quotas_opencode") or _real("", "opencode-usage.json"), parse_opencode_usage),
        ("claude-usage", sources.get("quotas_claude") or _real("", "claude-usage.json"), parse_claude_usage),
        ("grok-usage", sources.get("quotas_grok") or _real("", "grok-usage.json"), parse_grok_usage),
    ]
    failures = 0
    collected: dict[str, list] = {}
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
        collected[label] = rows
    if "opencode-usage" in collected and "agent-control" in collected:  # uma só fonte por provider/janela
        collected["agent-control"] = [r for r in collected["agent-control"] if not r[0].startswith("opencode:")]
    if "claude-usage" in collected and "agent-control" in collected:
        # uso medido nos transcritos; o teto semanal do limits.conf permanece
        local = {(r[0], r[1]): r[3] for r in collected["agent-control"] if r[0].startswith("claude:")}
        collected["agent-control"] = [r for r in collected["agent-control"] if not r[0].startswith("claude:")]
        collected["claude-usage"] = [(p, w, u, local.get((p, w), lim)) for p, w, u, lim in collected["claude-usage"]]
    if "grok-usage" in collected and "agent-control" in collected:
        collected["agent-control"] = [r for r in collected["agent-control"] if r[0] != "grok:plan"]
    if "agent-control" in collected:   # Codex: conta paga usa as janelas da conta; o teto local mensal é do plano gratuito
        applies = sources.get("codex_local_applies") or (lambda: codex_local_applies(host_snapshot_dir(), now.timestamp()))
        if not applies():
            collected["agent-control"] = [r for r in collected["agent-control"] if not r[0].startswith("codex:")]
    for rows in collected.values():
        for row in rows:
            provider, window, used, lim, *extra = row
            reset_at = extra[0] if extra else None
            if not conn.execute("SELECT 1 FROM quotas WHERE provider=? AND window=? AND ts=?",
                                (provider, window, ts)).fetchone():
                conn.execute(
                    "INSERT INTO quotas (provider, window, ts, used, lim, reset_at) VALUES (?,?,?,?,?,?)",
                    (provider, window, ts, used, lim, reset_at))
            res.items += 1
    conn.commit()
    res.warnings = res.warnings[:20]
    if failures == len(jobs):
        res.status = "unavailable"
        res.error = "; ".join(res.warnings)[:300] or "sem dados"
    return res
