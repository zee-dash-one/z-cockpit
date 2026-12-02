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
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Optional

from server import thresholds as thr
from server.collectors import INTERVALS, NAMES, STALE_FACTOR, iso, parse_iso
from server.codex_quota import PLAN_PROVIDER, without_local_codex
from server.config import host_snapshot_dir
import time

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
        future = ok_at is not None and (ok_at - now).total_seconds() > FUTURE_TOLERANCE_S
        if last is None:
            state = UNKNOWN
        elif not last["ok"]:
            state = "failed"
        elif future or (age is not None and age > STALE_FACTOR * interval):
            state = "stale"          # relógio voltou: execução "no futuro" não é dado fresco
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


def cert_hosts(conn) -> set[str]:
    """Hosts https de produção que o coletor `tls` observa (projetos não arquivados). Vazio = nada a monitorar."""
    from urllib.parse import urlsplit

    hosts = set()
    for ln in conn.execute("SELECT l.url FROM project_links l JOIN projects p ON p.id = l.project_id "
                           "WHERE l.env = 'prod' AND p.stage != 'arquivado'"):
        try:
            p = urlsplit(ln["url"])
            if p.scheme.lower() == "https" and p.hostname:
                hosts.add(p.hostname.lower())
        except ValueError:
            continue
    return hosts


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


def current_quota_rows(rows, now: float) -> list:
    """Uma janela oficial do Codex já renovada não descreve a cota atual: sai do sinal e dos alertas."""
    stamp = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [r for r in rows if r["provider"] != PLAN_PROVIDER or not r["reset_at"] or r["reset_at"] > stamp]


def quota_overview(conn, states: dict, th=None) -> dict:
    """Pior cota do servidor (janelas daily/weekly/monthly), pela régua `quota` do usuário."""
    th = _th(conn, th)
    if not th.quota.enabled:
        return _off()
    gap = _collector_gap(states, "quotas")
    rows = conn.execute(
        "SELECT q.provider, q.window, q.used, q.lim, q.reset_at FROM quotas q JOIN "
        "(SELECT provider, window, MAX(id) mid FROM quotas WHERE window NOT IN ('1m','30m') GROUP BY provider, window) m "
        "ON m.mid = q.id").fetchall()
    rows = current_quota_rows(without_local_codex(rows, host_snapshot_dir(), time.time()), time.time())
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
    """Sem próxima ação é neutro (cinza), nunca falha: falta definir o que fazer, nada quebrou."""
    if (p["next_action"] or "").strip():
        return sig(GREEN, None, "próxima ação definida")
    return sig(UNKNOWN, None, "sem próxima ação" + (" (parking lot)" if p["parking_lot"] else ""))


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
                "project": d["project"], "monitor": d["monitor"], "monitored": d["engine"] == "sqlite", "stats": None, "quick_check": None}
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


# ---------------------------------------------------------------- rede

NET_FUTURE_TOLERANCE_S = 120     # medição além disso no futuro = relógio voltou: não é dado fresco
STATE_ORDER = ("failed", "stale", "unknown", "ok")     # do pior para o melhor (estado da observação, não da saúde)


def _net_sample(conn, target_id: Optional[int], limit: int = 1) -> list:
    return conn.execute("SELECT * FROM net_samples WHERE target_id IS ? ORDER BY id DESC LIMIT ?",
                        (target_id, max(1, limit))).fetchall()


def _net_state(sample, cstate: str, th: thr.Thresholds, now: datetime) -> tuple[str, Optional[str], Optional[int]]:
    """(estado, motivo se não for ok, idade em s) da última medição de um componente da rede.

    Estado é a qualidade da observação: ok | unknown (nunca medido) | stale (velha, ou relógio voltou) |
    failed (coletor falhou). A saúde (nível) só vale quando o estado é ok.
    """
    if sample is None:
        if cstate == "failed":
            return "failed", "coletor rede falhou", None
        return "unknown", ("coletor rede nunca rodou" if cstate == "unknown" else "nunca medido"), None
    when = parse_iso(sample["ts"])
    if when is None:
        return "failed", "medição com data inválida", None
    raw = (now - when).total_seconds()
    if raw < -NET_FUTURE_TOLERANCE_S:
        return "stale", "medição no futuro (relógio voltou)", None
    age = int(max(0.0, raw))
    if cstate == "failed":
        return "failed", "coletor rede falhou", age
    if age > th.network.stale_after_s or cstate == "stale":
        return "stale", f"última medição há {_fmt_age(age)} (desatualizada após {th.network.stale_after_s}s)", age
    return "ok", None, age


def _tailscale_component(conn, cstate: str, th: thr.Thresholds, now: datetime) -> dict:
    rows = _net_sample(conn, None)
    s = rows[0] if rows else None
    state, why, age = _net_state(s, cstate, th, now)
    comp = {"id": "tailscale", "kind": "tailscale", "label": "Tailscale", "enabled": True, "state": state,
            "level": UNKNOWN, "reason": why or "", "sample": None, "backend_state": None, "self_online": None,
            "hostname": None, "peers_total": None, "peers_online": None}
    if s is not None:
        comp["sample"] = {"ts": s["ts"], "age_s": age, "ok": bool(s["ok"]), "latency_ms": None, "error": s["error"]}
        try:
            det = json.loads(s["detail"]) if s["detail"] else None
        except ValueError:
            det = None
        if isinstance(det, dict):
            for k in ("backend_state", "self_online", "hostname", "peers_total", "peers_online"):
                comp[k] = det.get(k)
        elif state == "ok":
            state, comp["state"] = "failed", "failed"       # linha ok=0 sem detalhe: retrato inválido
            comp["reason"] = s["error"] or "retrato do Tailscale inválido"
    if comp["state"] == "ok":
        bs, online = comp["backend_state"], comp["self_online"]
        peers = f"{comp['peers_online']} de {comp['peers_total']} peers online"
        if bs == "Running" and online:
            comp["level"], comp["reason"] = GREEN, f"Tailscale ativo, {peers}"
        elif bs == "Starting":
            comp["level"], comp["reason"] = YELLOW, "Tailscale iniciando"
        else:
            comp["level"], comp["reason"] = RED, f"Tailscale {bs}" + ("" if online else ", nó offline")
    return comp


def _target_component(conn, t, cstate: str, th: thr.Thresholds, now: datetime) -> dict:
    c = th.network
    comp = {"id": t["id"], "kind": t["kind"], "label": t["label"], "host": t["host"], "port": t["port"],
            "enabled": bool(t["enabled"]), "state": UNKNOWN, "level": UNKNOWN, "reason": "desligado",
            "sample": None, "consecutive_failures": 0}
    if not t["enabled"]:
        return comp
    rows = _net_sample(conn, t["id"], c.danger_failures)
    s = rows[0] if rows else None
    state, why, age = _net_state(s, cstate, th, now)
    comp["state"], comp["reason"] = state, why or ""
    if s is None:
        return comp
    comp["sample"] = {"ts": s["ts"], "age_s": age, "ok": bool(s["ok"]), "latency_ms": s["latency_ms"],
                      "error": s["error"]}
    streak = 0
    for r in rows:
        if r["ok"]:
            break
        streak += 1
    comp["consecutive_failures"] = streak
    if state != "ok":
        return comp
    levels, reasons = [thr.level_failures(streak, c.warn_failures, c.danger_failures)], []
    if streak:
        reasons.append(f"{streak} falha(s) seguida(s): {s['error'] or 'sem resposta'} "
                       f"(aviso a partir de {c.warn_failures}, perigo a partir de {c.danger_failures})")
    if s["ok"] and s["latency_ms"] is not None:
        lv = thr.level_asc(s["latency_ms"], c.latency_warn_ms, c.latency_danger_ms)
        levels.append(lv)
        which = {GREEN: f"aviso a partir de {c.latency_warn_ms:g} ms", YELLOW: f"aviso a partir de {c.latency_warn_ms:g} ms",
                 RED: f"perigo acima de {c.latency_danger_ms:g} ms"}[lv]
        if lv != GREEN or not reasons:
            reasons.append(f"{s['latency_ms']} ms ({which})")
    comp["level"] = worst(levels)
    comp["reason"] = "; ".join(reasons) or "respondeu"
    return comp


def aggregate_states(parts: list[dict]) -> str:
    """Pior estado de observação entre as partes (failed > stale > unknown > ok). Sem partes: unknown."""
    states = {p["state"] for p in parts}
    for s in STATE_ORDER:
        if s in states:
            return s
    return UNKNOWN


def cap_level(state: str, level: str) -> str:
    """Nunca verde quando a observação não está ok (dado ausente, velho ou coletor falho)."""
    return UNKNOWN if state != "ok" and level == GREEN else level


def network_overview(conn, now: datetime, states: dict, th: Optional[thr.Thresholds] = None) -> dict:
    """Rede: Tailscale + alvos ligados. Estado da observação e nível de saúde separados; nunca verde sem dado fresco."""
    th = _th(conn, th)
    cstate = states["rede"]["state"]
    tailscale = _tailscale_component(conn, cstate, th, now)
    targets = [_target_component(conn, t, cstate, th, now) for t in conn.execute("SELECT * FROM net_targets ORDER BY id")]
    live = [tailscale] + [t for t in targets if t["enabled"]]
    if not th.network.enabled:
        return {"enabled": False, "state": "na", "level": UNKNOWN, "reason": "desligado", "observed_at": None,
                "age_s": None, "stale": False, "tailscale": tailscale, "targets": targets}
    state = aggregate_states(live)
    level = worst(p["level"] for p in live)
    level = cap_level(state, level)
    no_probes = not any(t["enabled"] for t in targets)
    if no_probes and level == GREEN:
        level = UNKNOWN          # só o Tailscale: sem sonda cadastrada a rede nunca é verde (spec do Hil)
    seen = [p["sample"] for p in live if p["sample"]]
    oldest = min(seen, key=lambda x: x["ts"]) if seen else None
    ages = [x["age_s"] for x in seen if x["age_s"] is not None]
    # Motivo: o que puxou o nível; se a observação não está ok, quem está sem dado.
    bad = [p for p in live if p["state"] != "ok"]
    pulled = [f"{p['label']}: {p['reason']}" for p in live if p["state"] == "ok" and p["level"] == level and level in RANK
              and level != GREEN]
    if level == GREEN:
        reason = f"{len(live)} componente(s) respondendo dentro das faixas"
    elif no_probes and state == "ok" and level == UNKNOWN:
        reason = f"nenhuma sonda cadastrada; {tailscale['reason']}"
    else:
        reason = "; ".join(pulled[:3])
    if bad:
        reason = (reason + " | " if reason else "") + "sem dado fresco: " + "; ".join(
            f"{p['label']} ({p['reason']})" for p in bad[:3])
    return {"enabled": True, "state": state, "level": level, "reason": reason or "sem dado",
            "observed_at": oldest["ts"] if oldest else None,
            "age_s": max(ages) if ages else None, "stale": state in ("stale", "failed"),
            "tailscale": tailscale, "targets": targets}


def network_signal(conn, states: dict, now: Optional[datetime] = None, th=None) -> dict:
    """infra.network: sinal de Operação do SERVIDOR (não de projeto; ver .docs/infra-rede.md)."""
    return network_signal_of(network_overview(conn, now or _utcnow(), states, _th(conn, th)))


def network_signal_of(ov: dict) -> dict:
    if not ov["enabled"]:
        return _off()
    return sig(ov["level"], {"state": ov["state"]}, ov["reason"])


def network_alerts(conn, now: Optional[datetime] = None) -> list[dict]:
    """Componentes de rede em vermelho com dado fresco (para o Hoje), como os bancos críticos."""
    now = now or _utcnow()
    ov = network_overview(conn, now, collector_states(conn, now))
    if not ov["enabled"]:
        return []
    return [{"id": p["id"], "label": p["label"], "reason": p["reason"]}
            for p in [ov["tailscale"], *[t for t in ov["targets"] if t["enabled"]]]
            if p["state"] == "ok" and p["level"] == RED]


# ---------------------------------------------------------------- cofre (zvault)

VAULT = "vault"
ENV_ORDER = {"dev": 0, "homol": 1, "prod": 2}


def _latest_ok_detail(conn, name: str) -> Optional[dict]:
    r = conn.execute("SELECT detail FROM collector_runs WHERE collector = ? AND ok = 1 ORDER BY id DESC LIMIT 1",
                     (name,)).fetchone()
    try:
        d = json.loads(r["detail"]) if r and r["detail"] else None
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def vault_status(conn, states: dict) -> dict:
    """Estado do cofre visto pelo coletor. Trancado = aviso; não configurado = `na`; nunca verde sem leitura aberta.

    `state` é o da observação (ok|stale|failed|unknown|na) e `vault` o do cofre (open|locked|not_configured|error|unknown).
    """
    st = states[VAULT]
    base = {"observed_at": st["last_ok_at"], "age_s": st["age_s"]}
    if st["state"] == UNKNOWN:
        return {**base, "state": UNKNOWN, "level": UNKNOWN, "vault": UNKNOWN, "reason": "coletor vault nunca rodou"}
    if st["state"] == "failed":
        return {**base, "state": "failed", "level": UNKNOWN, "vault": "error",
                "reason": st["error"] or "falha ao ler o cofre"}
    detail = _latest_ok_detail(conn, VAULT) or {}
    v = detail.get("vault") if detail.get("vault") in ("open", "locked", "not_configured") else UNKNOWN
    if st["state"] == "stale":
        return {**base, "state": "stale", "level": UNKNOWN, "vault": v, "reason": _collector_gap(states, VAULT) or ""}
    if v == "not_configured":
        return {**base, "state": "na", "level": UNKNOWN, "vault": v,
                "reason": "cofre não configurado no cockpit (sem arquivo do consumer_token)"}
    if v == "locked":
        return {**base, "state": "ok", "level": YELLOW, "vault": v,
                "reason": "cofre trancado: metadados da última leitura aberta (destranque com zvault unlock)"}
    if v == "open":
        return {**base, "state": "ok", "level": GREEN, "vault": v, "reason": "cofre destrancado e sincronizado"}
    return {**base, "state": UNKNOWN, "level": UNKNOWN, "vault": UNKNOWN, "reason": "estado do cofre sem dado"}


def secret_item(r, now: datetime, th: thr.Thresholds) -> dict:
    """Um segredo do espelho com nível e motivo. Nunca há valor aqui: o espelho não guarda valor."""
    c = th.secrets_rotation
    out = {"id": r["id"], "env": r["env"], "key": r["key"], "ref": r["ref"], "sensitivity": r["sensitivity"],
           "required": bool(r["required"]), "present": None if r["present"] is None else bool(r["present"]),
           "rotate_days": r["rotate_days"], "last_rotated_at": r["last_rotated_at"],
           "last_used_at": r["last_used_at"], "last_seen_at": r["last_seen_at"], "rotation": None,
           "critical": bool(r["required"]) or (r["env"] == "prod" and r["sensitivity"] == "secret")}
    if r["present"] is None:
        return {**out, "level": UNKNOWN, "reason": "presença desconhecida"}
    if not r["present"]:
        if r["required"]:
            return {**out, "level": RED, "reason": "ausente no cofre (obrigatória no .env.example)"}
        return {**out, "level": UNKNOWN, "reason": "não está mais no cofre"}
    if r["sensitivity"] != "secret":
        return {**out, "level": GREEN, "reason": f"presente ({r['sensitivity']}: sem prazo de rotação)"}
    if not c.enabled:
        return {**out, "level": GREEN, "reason": "presente (rotação desligada na régua)"}
    last = parse_iso(r["last_rotated_at"])
    if not r["rotate_days"] or last is None:
        return {**out, "level": UNKNOWN, "reason": "presente, sem data da última troca do valor"}
    age_d = (_age_s(now, last) or 0) / 86400
    pct = age_d / r["rotate_days"] * 100
    due = last + timedelta(days=r["rotate_days"])
    left = (due - now).total_seconds() / 86400
    level = thr.level_asc(pct, c.warn_pct, c.danger_pct)
    rot = {"pct": round(pct, 1), "due_at": iso(due), "days_left": math.floor(left),
           "overdue": level == RED}
    if level == RED:
        reason = f"rotação vencida há {max(1, int(-left))} dia(s)" if left < 0 else f"rotação vencida ({pct:.0f}% do prazo)"
    elif level == YELLOW:
        reason = f"rotação perto do prazo ({pct:.0f}% do prazo; vence em {max(0, int(left))} dia(s))"
    else:
        reason = f"rotação em dia (vence em {int(left)} dia(s))"
    return {**out, "rotation": rot, "level": level, "reason": reason}


def secret_items(conn, now: datetime, th: thr.Thresholds, project_id: Optional[int] = None) -> list[dict]:
    sql = ("SELECT s.*, p.slug project FROM secrets s JOIN projects p ON p.id = s.project_id "
           "WHERE s.provider = 'zvault'" + (" AND s.project_id = ?" if project_id is not None else ""))
    rows = conn.execute(sql, (project_id,) if project_id is not None else ()).fetchall()
    items = [{**secret_item(r, now, th), "project": r["project"]} for r in rows]
    return sorted(items, key=lambda i: (i["project"], ENV_ORDER.get(i["env"], 9), i["key"]))


def _secret_counts(items: list[dict]) -> dict:
    return {"total": len(items),
            "present": sum(1 for i in items if i["present"]),
            "missing_required": sum(1 for i in items if i["present"] is False and i["required"]),
            "overdue": sum(1 for i in items if i["rotation"] and i["rotation"]["overdue"]),
            "near_due": sum(1 for i in items if i["rotation"] and i["level"] == YELLOW)}


def secrets_signal(conn, project_id: int, now: datetime, states: dict, th=None, vs: Optional[dict] = None) -> Optional[dict]:
    """Sinal `secrets` do projeto. Sem linha no espelho: None. Cofre trancado: no mínimo amarelo, nunca verde."""
    th = _th(conn, th)
    items = secret_items(conn, now, th, project_id)
    if not items:
        return None
    vs = vs or vault_status(conn, states)
    counts = _secret_counts(items)
    if vs["state"] != "ok":
        return sig(UNKNOWN, counts, vs["reason"])
    top = worst(i["level"] for i in items)
    parts = [f"{i['env']}/{i['key']}: {i['reason']}" for i in items if i["level"] == top and top in (RED, YELLOW)][:3]
    if vs["vault"] == "locked":
        top = worst([top, YELLOW])
        parts.insert(0, "cofre trancado")
    if top == GREEN:
        return sig(GREEN, counts, f"{counts['present']} segredo(s) presente(s), rotação em dia")
    if top == UNKNOWN:
        return sig(UNKNOWN, counts, "segredos sem dado de presença ou rotação")
    return sig(top, counts, "; ".join(parts))


def secret_alerts(conn, now: Optional[datetime] = None) -> list[dict]:
    """Segredos críticos (obrigatórios, ou `secret` de prod) ausentes ou com rotação vencida (para o Hoje)."""
    now = now or _utcnow()
    th = thr.load(conn)
    return [{"project": i["project"], "env": i["env"], "key": i["key"], "reason": i["reason"],
             "href": f"#/portfolio/{i['project']}/segredos"}
            for i in secret_items(conn, now, th) if i["critical"] and i["level"] == RED]


def vault_overview(conn, now: datetime, states: dict, th=None) -> dict:
    """Bloco "Cofre" de Infra & Quotas: estado do cofre, contagens e os piores itens."""
    th = _th(conn, th)
    vs = vault_status(conn, states)
    items = secret_items(conn, now, th)
    counts = _secret_counts(items)
    level, reason = vs["level"], vs["reason"]
    if vs["state"] == "ok":
        worst_items = worst(i["level"] for i in items)
        level = worst([level, worst_items]) if worst_items in RANK else level
        bits = []
        if counts["missing_required"]:
            bits.append(f"{counts['missing_required']} obrigatória(s) ausente(s)")
        if counts["overdue"]:
            bits.append(f"{counts['overdue']} com rotação vencida")
        if counts["near_due"]:
            bits.append(f"{counts['near_due']} perto do prazo")
        if bits:
            reason = ("cofre trancado; " if vs["vault"] == "locked" else "") + ", ".join(bits)
    top = [{k: i[k] for k in ("project", "env", "key", "level", "reason")}
           for i in sorted(items, key=lambda i: -RANK.get(i["level"], -1)) if i["level"] in (RED, YELLOW)][:10]
    return {**vs, "level": level, "reason": reason, "counts": counts, "attention": top}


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
        ("secrets", secrets_signal(conn, p["id"], now, states, th, ctx.get("vault"))),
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
               if s["level"] == UNKNOWN and n != "next_action"]    # sem próxima ação não é falta de dado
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
    return {"now": now, "collectors": states, "thresholds": th, "quota": quota_overview(conn, states, th),
            "vault": vault_status(conn, states)}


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
    net = network_overview(conn, now, states, ctx["thresholds"])
    net_red = net["enabled"] and net["state"] == "ok" and net["level"] == RED
    problems = [f"{n}: {s['state']}" for n, s in states.items() if s["state"] in ("stale", "failed")]
    never = [n for n, s in states.items() if s["state"] == UNKNOWN]
    if len(never) == len(states):
        state = UNKNOWN
    elif problems or ctx["quota"]["level"] == RED or net_red:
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
        "network": {"state": net["state"], "level": net["level"], "reason": net["reason"]},
        "signals": {"infra.network": network_signal_of(net)},
        "backup": None if backup is None else {"service": backup["service"], "ts": backup["ts"]},
        "cert": None if cert is None else {"host": cert["host"], "days_left": cert["days_left"]},
        "docker": None if docker is None else {k: docker[k] for k in ("total", "running", "down") if k in docker},
        "notifications": None if notif is None else {"count": notif.get("count"), "unread": notif.get("unread")},
    }
