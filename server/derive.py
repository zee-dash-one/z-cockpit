"""Derivação do estado atual: Operação, Momentum, RAG com motivo, `load` e selo dos coletores.

Nada aqui é gravado: tudo sai das linhas append-only (ver .docs/modelo-dados.md, "Derivação", e
.docs/visoes.md, "Regras de saúde").

Regras que importam:
- Faixas (aviso e perigo) vêm da régua do usuário (server/thresholds.py), nunca de constantes aqui.
- Uptime: histerese por falhas seguidas (por link, contadas pela ordem de inserção, não pelo relógio);
  o padrão é amarelo com 1 falha e vermelho com 3.
- Sinal desligado pelo usuário não entra no RAG e aparece como "desligado" no motivo.
- Sinal sem dado (coletor parado, nunca rodou, falhou, sem linhas) é `unknown`: não piora o RAG para
  vermelho, mas aparece no motivo e nunca conta como verde.
- Operação sem nenhum sinal conhecido é `unknown`, não verde.
- Quota é do servidor, não do projeto: entra na Operação dos projetos ativos.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Optional

from server import thresholds as thr
from server.collectors import INTERVALS, NAMES, STALE_FACTOR, iso, parse_iso

GREEN, YELLOW, RED, UNKNOWN = "green", "yellow", "red", "unknown"
RANK = {GREEN: 0, YELLOW: 1, RED: 2}
RATE_WINDOWS = ("1m", "30m")
FUTURE_TOLERANCE_S = 3600        # mtime de backup além disso no futuro é suspeito


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _age_s(now: datetime, then: Optional[datetime]) -> Optional[float]:
    if then is None:
        return None
    return max(0.0, (now - then).total_seconds())      # relógio que voltou: idade 0, nunca negativa


def _fmt_age(seconds: Optional[float]) -> str:
    if seconds is None:
        return "?"
    s = int(seconds)
    if s < 120:
        return f"{s}s"
    if s < 7200:
        return f"{s // 60} min"
    if s < 172800:
        return f"{s // 3600} h"
    return f"{s // 86400} d"


def _th(conn, th: Optional[thr.Thresholds]) -> thr.Thresholds:
    """Régua efetiva: a que o chamador já leu (uma leitura por requisição) ou, na falta, a do banco."""
    return th if th is not None else thr.load(conn)


def _off() -> dict:
    return sig(UNKNOWN, {"disabled": True}, "desligado")


def is_off(s: Optional[dict]) -> bool:
    return bool(s and isinstance(s.get("value"), dict) and s["value"].get("disabled"))


def sig(level: str, value=None, reason: str = "") -> dict:
    return {"level": level, "value": value, "reason": reason}


def worst(levels) -> str:
    known = [lv for lv in levels if lv in RANK]
    if not known:
        return UNKNOWN
    return max(known, key=lambda lv: RANK[lv])


# ---------------------------------------------------------------- coletores (selo stale)

def collector_states(conn: sqlite3.Connection, now: Optional[datetime] = None) -> dict[str, dict]:
    """Estado de cada coletor: ok | stale | unknown | failed, com a idade da última execução ok."""
    now = now or _utcnow()
    out: dict[str, dict] = {}
    for name in NAMES:
        last = conn.execute(
            "SELECT ok, started_at, ended_at, items, error FROM collector_runs WHERE collector = ? "
            "ORDER BY id DESC LIMIT 1", (name,)).fetchone()
        last_ok = conn.execute(
            "SELECT started_at, ended_at FROM collector_runs WHERE collector = ? AND ok = 1 "
            "ORDER BY id DESC LIMIT 1", (name,)).fetchone()
        interval = INTERVALS[name]
        ok_at = parse_iso(last_ok["ended_at"] or last_ok["started_at"]) if last_ok else None
        age = _age_s(now, ok_at)
        if last is None:
            state = UNKNOWN
        elif not last["ok"]:
            state = "failed"
        elif age is not None and age > STALE_FACTOR * interval:
            state = "stale"
        else:
            state = "ok"
        out[name] = {
            "name": name, "state": state, "interval_s": interval, "age_s": None if age is None else int(age),
            "last_ok_at": iso(ok_at) if ok_at else None,
            "last_run_at": last["started_at"] if last else None,
            "items": last["items"] if last else None,
            "error": last["error"] if last else None,
        }
    return out


def _collector_gap(states: dict, name: str) -> Optional[str]:
    """Motivo pelo qual o dado do coletor não vale; None se está ok."""
    st = states[name]
    if st["state"] == "ok":
        return None
    if st["state"] == "unknown":
        return f"coletor {name} nunca rodou"
    if st["state"] == "stale":
        return f"coletor {name} parado há {_fmt_age(st['age_s'])}"
    return f"coletor {name} falhou" + (f" (último ok há {_fmt_age(st['age_s'])})" if st["age_s"] is not None else "")


# ---------------------------------------------------------------- sinais

def uptime_signal(conn, project_id: int, now: datetime, states: dict, th=None) -> Optional[dict]:
    c = _th(conn, th).uptime
    links = conn.execute(
        "SELECT id FROM project_links WHERE project_id = ? AND env = 'prod'", (project_id,)).fetchall()
    if not links:
        return None
    if not c.enabled:
        return _off()
    gap = _collector_gap(states, "http")
    if gap:
        return sig(UNKNOWN, None, gap)
    levels, fails_max, seen, ok24, n24 = [], 0, False, 0, 0
    since = iso(now - timedelta(hours=24))
    for ln in links:
        rows = conn.execute("SELECT ok FROM checks WHERE link_id = ? ORDER BY id DESC LIMIT ?",
                            (ln["id"], c.danger_failures)).fetchall()
        if not rows:
            continue
        seen = True
        streak = 0
        for r in rows:
            if r["ok"]:
                break
            streak += 1
        fails_max = max(fails_max, streak)
        levels.append(thr.level_failures(streak, c.warn_failures, c.danger_failures))
        a = conn.execute("SELECT COALESCE(SUM(ok),0) s, COUNT(*) n FROM checks WHERE link_id = ? AND ts >= ?",
                         (ln["id"], since)).fetchone()
        ok24 += a["s"]
        n24 += a["n"]
    if not seen:
        return sig(UNKNOWN, None, "sem checagem http ainda")
    level = worst(levels)
    reason = {RED: f"{fails_max} falhas seguidas (perigo a partir de {c.danger_failures})",
              YELLOW: f"{fails_max} falha(s) seguida(s) (aviso a partir de {c.warn_failures}, perigo a partir de {c.danger_failures})",
              GREEN: f"menos de {c.warn_failures} falha(s) seguida(s) (aviso a partir de {c.warn_failures})"}[level]
    return sig(level, {"consecutive_failures": fails_max,
                       "uptime_24h": round(ok24 / n24, 4) if n24 else None}, reason)


def deploy_signal(conn, project_id: int, stage: str, now: datetime, th=None) -> Optional[dict]:
    c = _th(conn, th).deploy
    if not c.enabled:
        return _off()
    row = conn.execute("SELECT ok, ts FROM deploys WHERE project_id = ? ORDER BY id DESC LIMIT 1",
                       (project_id,)).fetchone()
    if row is None:
        if stage in ("beta", "producao", "manutencao"):
            return sig(UNKNOWN, None, "nenhum deploy registrado")
        return None
    when = parse_iso(row["ts"])
    age = _age_s(now, when)
    if not row["ok"]:
        return sig(RED, {"ts": row["ts"]}, "último deploy falhou")
    if age is not None and age > c.warn_days_without * 86400:
        return sig(YELLOW, {"ts": row["ts"], "age_days": int(age // 86400)},
                   f"{int(age // 86400)} dias sem deploy (aviso acima de {c.warn_days_without:g} dias)")
    return sig(GREEN, {"ts": row["ts"]}, "último deploy ok")


def backup_signal(conn, slug: str, now: datetime, states: dict, th=None) -> Optional[dict]:
    c = _th(conn, th).backup
    row = conn.execute("SELECT ts, ok FROM backups WHERE service = ? ORDER BY ts DESC LIMIT 1", (slug,)).fetchone()
    if row is None:
        return None
    if not c.enabled:
        return _off()
    gap = _collector_gap(states, "backups")
    if gap:
        return sig(UNKNOWN, None, gap)
    when = parse_iso(row["ts"])
    age = _age_s(now, when)
    days = (age or 0) / 86400
    value = {"ts": row["ts"], "age_days": round(days, 1)}
    if when is not None and (when - now).total_seconds() > FUTURE_TOLERANCE_S:
        return sig(YELLOW, value, "mtime do backup no futuro (relógio ou arquivo suspeito)")
    if not row["ok"]:
        return sig(RED, value, "último backup vazio")
    level = thr.level_asc(days, c.warn_days, c.danger_days)
    if level == GREEN:
        return sig(GREEN, value, f"backup recente (aviso a partir de {c.warn_days:g} dias)")
    which = f"aviso a partir de {c.warn_days:g} dias" if level == YELLOW else f"perigo acima de {c.danger_days:g} dias"
    return sig(level, value, f"backup com {int(days)} dias ({which})")


def cert_level(days: int, th: Optional[thr.Thresholds] = None) -> str:
    """Invertido: dias > aviso verde, entre perigo e aviso amarelo, < perigo vermelho (vencido = negativo)."""
    c = (th or thr.Thresholds()).cert
    return thr.level_inverted(days, c.warn_days_left, c.danger_days_left)


def cert_reason(days: int, th: thr.Thresholds, prefix: str = "certificado vence") -> str:
    c = th.cert
    if days < 0:
        return "certificado vencido"
    level = cert_level(days, th)
    which = {GREEN: f"aviso com {c.warn_days_left:g} dias ou menos", YELLOW: f"aviso com {c.warn_days_left:g} dias ou menos",
             RED: f"perigo abaixo de {c.danger_days_left:g} dias"}[level]
    return f"{prefix} em {days} dias ({which})"


def cert_days(not_after: Optional[str], days_left: int, now: datetime) -> int:
    """Dias até o vencimento, recalculados com a hora atual (days_left gravado envelhece até 1 h)."""
    na = parse_iso(not_after)
    if na is None:
        return days_left
    return int((na - now).total_seconds() // 86400)


def cert_signal(conn, project_id: int, states: dict, th=None) -> Optional[dict]:
    from urllib.parse import urlsplit

    th = _th(conn, th)

    hosts = set()
    for ln in conn.execute("SELECT url FROM project_links WHERE project_id = ? AND env = 'prod'", (project_id,)):
        try:
            p = urlsplit(ln["url"])
            if p.scheme.lower() == "https" and p.hostname:
                hosts.add(p.hostname.lower())
        except ValueError:
            continue
    if not hosts:
        return None
    if not th.cert.enabled:
        return _off()
    gap = _collector_gap(states, "tls")
    if gap:
        return sig(UNKNOWN, None, gap)
    days = []
    for h in hosts:
        r = conn.execute("SELECT days_left FROM certs WHERE host = ? ORDER BY id DESC LIMIT 1", (h,)).fetchone()
        if r is not None:
            days.append(r["days_left"])
    if not days:
        return sig(UNKNOWN, None, "sem leitura de certificado ainda")
    d = min(days)
    return sig(cert_level(d, th), {"days_left": d}, cert_reason(d, th))


def quota_level(pct: float, th: thr.Thresholds) -> str:
    return thr.level_asc(pct, th.quota.warn_pct, th.quota.danger_pct)


def quota_reason(pct: float, th: thr.Thresholds) -> str:
    q = th.quota
    level = quota_level(pct, th)
    which = f"perigo acima de {q.danger_pct:g}%" if level == RED else f"aviso a partir de {q.warn_pct:g}%"
    return f"{pct:.0f}% do limite ({which})"


def quota_overview(conn, states: dict, th=None) -> dict:
    """Pior cota do servidor (janelas daily/weekly/monthly), pela régua `quota` do usuário."""
    th = _th(conn, th)
    if not th.quota.enabled:
        return _off()
    gap = _collector_gap(states, "quotas")
    rows = conn.execute(
        "SELECT q.provider, q.window, q.used, q.lim FROM quotas q JOIN "
        "(SELECT provider, window, MAX(id) mid FROM quotas WHERE window NOT IN ('1m','30m') GROUP BY provider, window) m "
        "ON m.mid = q.id").fetchall()
    usable = [(r["provider"], r["window"], 100.0 * r["used"] / r["lim"]) for r in rows
              if r["lim"] and r["lim"] > 0 and r["used"] is not None]
    if gap:
        return sig(UNKNOWN, None, gap)
    if not usable:
        return sig(UNKNOWN, None, "sem leitura de cota ainda")
    prov, win, pct = max(usable, key=lambda t: t[2])
    return sig(quota_level(pct, th), {"provider": prov, "window": win, "pct": round(pct, 1)},
               f"{prov} ({win}) em {quota_reason(pct, th)}")


def commit_signal(conn, project_id: int, now: datetime, states: dict, th=None) -> dict:
    c = _th(conn, th).commit
    if not c.enabled:
        return _off()
    access = conn.execute("SELECT is_git FROM project_access WHERE project_id = ?", (project_id,)).fetchone()
    if access is None or not access["is_git"]:
        return sig(UNKNOWN, None, "projeto sem repositório git registrado")
    gap = _collector_gap(states, "git")
    if gap:
        return sig(UNKNOWN, None, gap)
    row = conn.execute("SELECT ok, last_commit_at, error FROM git_state WHERE project_id = ? ORDER BY id DESC LIMIT 1",
                       (project_id,)).fetchone()
    if row is None:
        return sig(UNKNOWN, None, "sem leitura de git ainda")
    if not row["ok"]:
        return sig(UNKNOWN, None, f"git ilegível: {row['error'] or 'erro'}")
    age = _age_s(now, parse_iso(row["last_commit_at"]))
    days = (age or 0) / 86400
    value = {"last_commit_at": row["last_commit_at"], "age_days": round(days, 1)}
    level = thr.level_asc(days, c.warn_days, c.danger_days)
    if level == GREEN:
        return sig(GREEN, value, f"commit recente (aviso a partir de {c.warn_days:g} dias)")
    which = f"aviso a partir de {c.warn_days:g} dias" if level == YELLOW else f"perigo acima de {c.danger_days:g} dias"
    return sig(level, value, f"último commit há {int(days)} dias ({which})")


def next_action_signal(p) -> dict:
    has = bool((p["next_action"] or "").strip())
    if has:
        return sig(GREEN, None, "próxima ação definida")
    if p["is_active"]:
        return sig(RED, None, "projeto ativo sem próxima ação")
    return sig(YELLOW, None, "sem próxima ação" + (" (parking lot)" if p["parking_lot"] else ""))


# ---------------------------------------------------------------- bancos (SQLite)

MB = 1024 * 1024


def database_level(db, st, qc, th: thr.Thresholds) -> tuple[str, str]:
    """Nível e motivo de um banco SQLite medido, pela régua `database` do usuário.

    `st` = última linha de db_stats; `qc` = última linha com resultado de quick_check (ou None).
    Vermelho: não abre/arquivo ausente, quick_check falhou, acima do perigo do orçamento.
    Amarelo: entre aviso e perigo do orçamento, WAL grande, freelist alta.
    """
    c = th.database
    if st is None:
        return UNKNOWN, "sem coleta ainda"
    if not st["ok"]:
        return RED, st["error"] or "não abre"
    if (st["size_bytes"] or 0) == 0 and not (st["wal_bytes"] or 0):
        return YELLOW, "arquivo vazio (0 bytes): candidato a limpeza"
    found: list[tuple[str, str]] = []
    if qc is not None and qc["quick_check_ok"] == 0:
        found.append((RED, f"quick_check falhou ({qc['quick_check_msg'] or 'sem mensagem'})"))
    total = (st["size_bytes"] or 0) + (st["wal_bytes"] or 0) + (st["shm_bytes"] or 0)
    if db["budget_mb"]:
        pct = 100.0 * (total / MB) / db["budget_mb"]
        lv = thr.level_asc(pct, c.warn_budget_pct, c.danger_budget_pct)
        if lv != GREEN:
            which = f"perigo acima de {c.danger_budget_pct:g}%" if lv == RED else f"aviso a partir de {c.warn_budget_pct:g}%"
            found.append((lv, f"{pct:.0f}% do orçamento de {db['budget_mb']} MB ({which})"))
    wal_mb = (st["wal_bytes"] or 0) / MB
    if wal_mb > c.wal_warn_mb:
        found.append((YELLOW, f"WAL com {wal_mb:.0f} MB (aviso acima de {c.wal_warn_mb:g} MB)"))
    if st["page_count"]:
        free = 100.0 * (st["freelist_count"] or 0) / st["page_count"]
        if free > c.freelist_warn_pct:
            found.append((YELLOW, f"{free:.0f}% de páginas livres (aviso acima de {c.freelist_warn_pct:g}%)"))
    if not found:
        meta = "monitor" in db.keys() and db["monitor"] == "metadata"
        return GREEN, "saudável (só metadados: tamanho e última escrita)" if meta else "saudável"
    top = worst(lv for lv, _ in found)
    return top, "; ".join(r for lv, r in found if lv == top)


def database_items(conn, states: dict, th: thr.Thresholds, project_id: Optional[int] = None,
                   only_sqlite: bool = False) -> list[dict]:
    """Cada banco registrado com o último db_stats e o sinal. Motor que não é SQLite = "não monitorado"."""
    where, args = [], []
    if project_id is not None:
        where.append("d.project_id = ?")
        args.append(project_id)
    if only_sqlite:
        where.append("d.engine = 'sqlite'")
    rows = conn.execute(
        "SELECT d.*, p.slug project FROM databases d LEFT JOIN projects p ON p.id = d.project_id"
        + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY d.id", args).fetchall()
    gap = _collector_gap(states, "sqlite")
    out = []
    for d in rows:
        item = {"id": d["id"], "label": d["label"], "engine": d["engine"], "scope": d["scope"], "role": d["role"],
                "critical": bool(d["critical"]), "budget_mb": d["budget_mb"], "path": d["path"],
                "project": d["project"], "monitored": d["engine"] == "sqlite", "stats": None, "quick_check": None}
        if d["engine"] != "sqlite":
            out.append({**item, "level": UNKNOWN, "reason": "não monitorado"})
            continue
        st = conn.execute("SELECT * FROM db_stats WHERE database_id = ? ORDER BY id DESC LIMIT 1", (d["id"],)).fetchone()
        qc = conn.execute("SELECT ts, quick_check_ok, quick_check_ms, quick_check_msg FROM db_stats "
                          "WHERE database_id = ? AND quick_check_ok IS NOT NULL ORDER BY id DESC LIMIT 1",
                          (d["id"],)).fetchone()
        if st is not None:
            total = (st["size_bytes"] or 0) + (st["wal_bytes"] or 0) + (st["shm_bytes"] or 0)
            item["stats"] = {k: st[k] for k in ("ts", "ok", "error", "size_bytes", "wal_bytes", "shm_bytes", "page_size",
                                                "page_count", "freelist_count", "journal_mode", "user_version",
                                                "table_count", "last_write_at", "open_ms")}
            item["stats"]["schema_hash"] = (st["schema_hash"] or "")[:12] or None
            item["stats"]["total_bytes"] = total
            item["stats"]["budget_pct"] = round(100.0 * (total / MB) / d["budget_mb"], 1) if d["budget_mb"] else None
        if qc is not None:
            item["quick_check"] = {"ts": qc["ts"], "ok": bool(qc["quick_check_ok"]), "ms": qc["quick_check_ms"],
                                   "msg": qc["quick_check_msg"]}
        elif st is not None and st["quick_check_msg"]:
            item["quick_check"] = {"ts": None, "ok": None, "ms": None, "msg": st["quick_check_msg"]}
        if not th.database.enabled:
            level, reason = UNKNOWN, "desligado"
        elif gap:
            level, reason = UNKNOWN, gap
        else:
            level, reason = database_level(d, st, qc, th)
        out.append({**item, "level": level, "reason": reason})
    return out


def database_alerts(conn, now: Optional[datetime] = None) -> list[dict]:
    """Bancos críticos em vermelho (para o Hoje). Cada um: id, label, projeto, motivo."""
    now = now or _utcnow()
    th = thr.load(conn)
    items = database_items(conn, collector_states(conn, now), th, only_sqlite=True)
    return [{"id": i["id"], "label": i["label"], "project": i["project"], "reason": i["reason"]}
            for i in items if i["critical"] and i["level"] == RED]


def database_signal(conn, project_id: int, states: dict, th=None) -> Optional[dict]:
    """db.health: o pior banco SQLite do projeto manda; o motivo diz qual banco puxou."""
    th = _th(conn, th)
    items = database_items(conn, states, th, project_id, only_sqlite=True)
    if not items:
        return None
    if not th.database.enabled:
        return _off()
    value = {"databases": [{"id": i["id"], "label": i["label"], "level": i["level"]} for i in items]}
    top = worst(i["level"] for i in items)
    if top == UNKNOWN:
        return sig(UNKNOWN, value, "; ".join(f"banco {i['label']}: {i['reason']}" for i in items[:3]))
    if top == GREEN:
        unk = sum(1 for i in items if i["level"] == UNKNOWN)
        return sig(GREEN, value, f"{len(items) - unk} banco(s) saudável(is)" + (f", {unk} sem dado" if unk else ""))
    return sig(top, value, "; ".join(f"banco {i['label']}: {i['reason']}" for i in items if i["level"] == top))


# ---------------------------------------------------------------- RAG

def _pulled(axis: str, signals: dict) -> list[str]:
    top = worst(s["level"] for s in signals.values())
    if top in (UNKNOWN, GREEN):
        return []
    return [f"{axis} · {name}: {s['reason']}" for name, s in signals.items() if s["level"] == top]


def derive_project(conn: sqlite3.Connection, p: sqlite3.Row, now: datetime, ctx: Optional[dict] = None) -> dict:
    """RAG detalhado de um projeto. `ctx` (de build_context) evita refazer consultas globais por projeto."""
    ctx = ctx or build_context(conn, now)
    states, th = ctx["collectors"], ctx["thresholds"]
    op: dict[str, dict] = {}
    disabled: list[str] = []
    for name, s in (
        ("deploy", deploy_signal(conn, p["id"], p["stage"], now, th)),
        ("uptime", uptime_signal(conn, p["id"], now, states, th)),
        ("backup", backup_signal(conn, p["slug"], now, states, th)),
        ("cert", cert_signal(conn, p["id"], states, th)),
        ("quota", ctx["quota"] if p["is_active"] else None),
        ("db.health", database_signal(conn, p["id"], states, th)),
    ):
        if is_off(s):
            disabled.append(name)
        elif s is not None:
            op[name] = s
    mo = {}
    for name, s in (("commit", commit_signal(conn, p["id"], now, states, th)), ("next_action", next_action_signal(p))):
        if is_off(s):
            disabled.append(name)
        else:
            mo[name] = s
    op_level, mo_level = worst(s["level"] for s in op.values()), worst(s["level"] for s in mo.values())
    level = worst([op_level, mo_level])
    pulled = (_pulled("operação", op) if op_level == level else []) + \
             (_pulled("momentum", mo) if mo_level == level else [])
    reason = "; ".join(pulled) if pulled else "tudo em dia"
    unknown = [{"signal": n, "reason": s["reason"]} for axis in (op, mo) for n, s in axis.items()
               if s["level"] == UNKNOWN]
    if unknown:
        reason += " | sem dado: " + ", ".join(f"{u['signal']} ({u['reason']})" for u in unknown)
    if disabled:
        reason += " | desligado: " + ", ".join(disabled)
    return {"level": level, "reason": reason, "unknown": unknown, "disabled": disabled,
            "operation": {"level": op_level, "signals": op},
            "momentum": {"level": mo_level, "signals": mo}}


def build_context(conn: sqlite3.Connection, now: Optional[datetime] = None) -> dict:
    now = now or _utcnow()
    states = collector_states(conn, now)
    th = thr.load(conn)      # uma leitura da régua por requisição/ciclo, sem cache global
    return {"now": now, "collectors": states, "thresholds": th, "quota": quota_overview(conn, states, th)}


def derive_projects(conn: sqlite3.Connection, rows, now: Optional[datetime] = None) -> list[dict]:
    ctx = build_context(conn, now)
    return [derive_project(conn, r, ctx["now"], ctx) for r in rows]


def load(conn: sqlite3.Connection) -> dict:
    """load = ativos + aprovações pendentes + incidentes abertos + ativos sem próxima ação."""
    active = conn.execute("SELECT COUNT(*) FROM projects WHERE is_active = 1 AND stage != 'arquivado'").fetchone()[0]
    no_next = conn.execute(
        "SELECT COUNT(*) FROM projects WHERE is_active = 1 AND stage != 'arquivado' "
        "AND TRIM(COALESCE(next_action, '')) = ''").fetchone()[0]
    pending = conn.execute("SELECT COUNT(*) FROM tasks WHERE status = 'proposta'").fetchone()[0]
    pending += conn.execute("SELECT COUNT(*) FROM jobs WHERE state = 'requested'").fetchone()[0]
    incidents = conn.execute("SELECT COUNT(*) FROM events WHERE kind = 'incident' AND resolved_at IS NULL").fetchone()[0]
    total = active + pending + incidents + no_next
    return {"value": total, "total": total,
            "active": active, "pending_approvals": pending, "open_incidents": incidents, "active_without_next": no_next,
            "parts": {"ativos": active, "aprovacoes": pending, "incidentes": incidents,
                      "sem_proxima_acao": no_next}}


# ---------------------------------------------------------------- resumo do servidor

def server_health(conn: sqlite3.Connection, now: Optional[datetime] = None) -> dict:
    now = now or _utcnow()
    ctx = build_context(conn, now)
    states = ctx["collectors"]
    problems = [f"{n}: {s['state']}" for n, s in states.items() if s["state"] in ("stale", "failed")]
    never = [n for n, s in states.items() if s["state"] == UNKNOWN]
    if len(never) == len(states):
        state = UNKNOWN
    elif problems or ctx["quota"]["level"] == RED:
        state = "degraded"
    else:
        state = "ok"

    def latest_detail(name: str):
        r = conn.execute("SELECT detail FROM collector_runs WHERE collector = ? AND ok = 1 ORDER BY id DESC LIMIT 1",
                         (name,)).fetchone()
        try:
            return json.loads(r["detail"]) if r and r["detail"] else None
        except ValueError:
            return None

    docker = latest_detail("docker")
    notif = latest_detail("notificacoes")
    backup = conn.execute("SELECT service, ts FROM backups ORDER BY ts DESC LIMIT 1").fetchone()
    cert = conn.execute("SELECT host, days_left FROM certs c WHERE id = (SELECT MAX(id) FROM certs WHERE host = c.host) "
                        "ORDER BY days_left LIMIT 1").fetchone()
    sampled = [s["last_ok_at"] for s in states.values() if s["last_ok_at"]]
    return {
        "state": state,
        "sampled_at": max(sampled) if sampled else None,
        "collectors": {n: {"state": s["state"], "age_s": s["age_s"]} for n, s in states.items()},
        "problems": problems,
        "never_ran": never,
        "quota": ctx["quota"],
        "backup": None if backup is None else {"service": backup["service"], "ts": backup["ts"]},
        "cert": None if cert is None else {"host": cert["host"], "days_left": cert["days_left"]},
        "docker": None if docker is None else {k: docker[k] for k in ("total", "running", "down") if k in docker},
        "notifications": None if notif is None else {"count": notif.get("count"), "unread": notif.get("unread")},
    }
