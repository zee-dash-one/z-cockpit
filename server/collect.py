"""Executor dos coletores (processo separado da API; roda pelo z-cockpit-collect.timer).

    python -m server.collect [--once] [--only git,http]

A cada chamada: (1) aplica a retenção, no máximo uma vez por dia; (2) executa os pedidos de
`collect_requests` (requested -> running -> done|failed), reivindicados de forma atômica;
(3) roda os coletores devidos pelo intervalo de cada um. Coletor com exceção ou timeout não derruba os outros.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from server.collectors import INTERVALS, NAMES, CollectResult, clip, get_collector, iso, parse_iso
from server.collectors._util import redact
from server.db import connect, db_path
from server import snapshot

COLLECTOR_TIMEOUT = 60.0
RETENTION_EVERY = timedelta(days=1)
RETENTION_DAYS = 30
ORPHAN_AFTER = timedelta(minutes=15)
RETENTION_NAME = "retention"
DETAIL_MAX = 4000


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _safe_error(exc: BaseException) -> str:
    return clip(redact(f"{type(exc).__name__}: {exc}"), 300)


def execute(name: str, now: datetime, sources: dict, timeout: float = COLLECTOR_TIMEOUT) -> CollectResult:
    """Roda um coletor em thread própria, com conexão própria e timeout. Nunca levanta."""
    box: list[CollectResult] = []

    def target() -> None:
        c = None
        try:
            c = connect()
            box.append(get_collector(name).run(c, now=now, sources=sources))
        except BaseException as exc:  # noqa: BLE001 - isolar falha de coletor
            box.append(CollectResult(status="failed", error=_safe_error(exc)))
        finally:
            if c is not None:
                try:
                    c.close()
                except sqlite3.Error:
                    pass

    th = threading.Thread(target=target, daemon=True, name=f"collector-{name}")
    th.start()
    th.join(timeout)
    if th.is_alive():
        return CollectResult(status="failed", error=f"timeout após {timeout:g}s")
    return box[0]


def record_run(conn: sqlite3.Connection, name: str, started: datetime, ended: datetime, res: CollectResult) -> None:
    if res.ok:
        error = "; ".join(res.warnings) if res.warnings else None
    else:
        error = res.error or "; ".join(res.warnings) or res.status
    error = clip(redact(error), 500) if error else None
    detail = None
    if res.detail is not None:
        detail = json.dumps(res.detail, ensure_ascii=False)
        if len(detail) > DETAIL_MAX:
            detail = json.dumps({"truncated": True})
    conn.execute(
        "INSERT INTO collector_runs (collector, started_at, ended_at, ok, items, error, detail) VALUES (?,?,?,?,?,?,?)",
        (name, iso(started), iso(ended), 1 if res.ok else 0, res.items, error, detail),
    )
    conn.commit()


def is_due(conn: sqlite3.Connection, name: str, now: datetime) -> bool:
    row = conn.execute("SELECT started_at FROM collector_runs WHERE collector = ? ORDER BY id DESC LIMIT 1",
                       (name,)).fetchone()
    last = parse_iso(row["started_at"]) if row else None
    if last is None:
        return True
    age = (now - last).total_seconds()
    return age < 0 or age >= INTERVALS.get(name, 3600)   # relógio que voltou: roda de novo


def run_named(conn: sqlite3.Connection, name: str, now: datetime, sources: dict, timeout: float) -> CollectResult:
    t0 = time.monotonic()
    res = execute(name, now, sources, timeout)
    record_run(conn, name, now, now + timedelta(seconds=time.monotonic() - t0), res)
    return res


# ---------------------------------------------------------------- retenção

DB_STATS_KEEP_DAYS = 365


def thin_db_stats(conn: sqlite3.Connection, now: datetime) -> int:
    """db_stats: 30 dias detalhado; depois uma amostra por dia (a última) até 1 ano; o resto sai.

    Linhas com resultado de quick_check ficam (são esparsas e dizem quando o banco foi verificado).
    """
    cutoff, limit = iso(now - timedelta(days=RETENTION_DAYS)), iso(now - timedelta(days=DB_STATS_KEEP_DAYS))
    n = conn.execute("DELETE FROM db_stats WHERE ts < ?", (limit,)).rowcount
    n += conn.execute(
        "DELETE FROM db_stats WHERE ts < ? AND quick_check_ok IS NULL AND id NOT IN "
        "(SELECT MAX(id) FROM db_stats WHERE ts < ? GROUP BY database_id, substr(ts, 1, 10))",
        (cutoff, cutoff)).rowcount
    return n


def thin_net_samples(conn: sqlite3.Connection, now: datetime) -> int:
    """net_samples: 30 dias detalhado; depois uma amostra por dia por alvo (a última) até 1 ano; o resto sai.

    A linha do Tailscale (target_id NULL) forma o próprio grupo.
    """
    cutoff, limit = iso(now - timedelta(days=RETENTION_DAYS)), iso(now - timedelta(days=DB_STATS_KEEP_DAYS))
    n = conn.execute("DELETE FROM net_samples WHERE ts < ?", (limit,)).rowcount
    n += conn.execute(
        "DELETE FROM net_samples WHERE ts < ? AND id NOT IN "
        "(SELECT MAX(id) FROM net_samples WHERE ts < ? GROUP BY COALESCE(target_id, -1), substr(ts, 1, 10))",
        (cutoff, cutoff)).rowcount
    return n


def apply_retention(conn: sqlite3.Connection, now: datetime) -> bool:
    """Uma vez por dia. Só apaga linhas antigas (sempre com WHERE de data)."""
    row = conn.execute("SELECT started_at FROM collector_runs WHERE collector = ? ORDER BY id DESC LIMIT 1",
                       (RETENTION_NAME,)).fetchone()
    last = parse_iso(row["started_at"]) if row else None
    if last is not None and 0 <= (now - last).total_seconds() < RETENTION_EVERY.total_seconds():
        return False
    cutoff = now - timedelta(days=RETENTION_DAYS)
    cutoff_iso = iso(cutoff)
    cutoff_sql = cutoff.strftime("%Y-%m-%d %H:%M:%S")
    n = 0
    n += conn.execute("DELETE FROM checks WHERE ts < ?", (cutoff_iso,)).rowcount
    n += conn.execute("DELETE FROM infra_samples WHERE ts < ?", (cutoff_iso,)).rowcount
    n += conn.execute("DELETE FROM git_state WHERE ts < ?", (cutoff_iso,)).rowcount
    n += conn.execute("DELETE FROM collector_runs WHERE started_at < ?", (cutoff_iso,)).rowcount
    n += conn.execute(
        "DELETE FROM collect_requests WHERE requested_at < ? AND state IN ('done', 'failed')", (cutoff_sql,)
    ).rowcount
    n += thin_db_stats(conn, now)
    n += thin_net_samples(conn, now)
    n += conn.execute("DELETE FROM net_traffic WHERE ts < ?", (cutoff_iso,)).rowcount
    from server import alerts           # pipeline_events e alertas dispensados: 90 dias (plano 09, fase 2)

    n += alerts.apply_retention(conn, now)
    conn.execute(
        "INSERT INTO collector_runs (collector, started_at, ended_at, ok, items) VALUES (?,?,?,1,?)",
        (RETENTION_NAME, iso(now), iso(now), n),
    )
    conn.commit()
    return True


# ---------------------------------------------------------------- pedidos

def claim_request(conn: sqlite3.Connection, now: datetime) -> Optional[sqlite3.Row]:
    """Reivindica o pedido mais antigo em `requested`. O UPDATE condicional garante um só dono."""
    for _ in range(20):
        row = conn.execute(
            "SELECT * FROM collect_requests WHERE state = 'requested' ORDER BY id LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        cur = conn.execute(
            "UPDATE collect_requests SET state = 'running', started_at = ? WHERE id = ? AND state = 'requested'",
            (iso(now), row["id"]),
        )
        conn.commit()
        if cur.rowcount == 1:
            return row
    return None


def finish_request(conn: sqlite3.Connection, req_id: int, now: datetime, ok: bool, error: Optional[str]) -> None:
    conn.execute(
        "UPDATE collect_requests SET state = ?, ended_at = ?, error = ? WHERE id = ? AND state = 'running'",
        ("done" if ok else "failed", iso(now), clip(redact(error), 500) if error else None, req_id),
    )
    conn.commit()


def reap_orphans(conn: sqlite3.Connection, now: datetime) -> int:
    cutoff = iso(now - ORPHAN_AFTER)
    cur = conn.execute(
        "UPDATE collect_requests SET state = 'failed', ended_at = ?, error = 'abandonado (executor morreu)' "
        "WHERE state = 'running' AND started_at < ?", (iso(now), cutoff),
    )
    conn.commit()
    return cur.rowcount


def process_requests(conn: sqlite3.Connection, now: datetime, sources: dict, timeout: float, only=None) -> list[int]:
    reap_orphans(conn, now)
    done: list[int] = []
    while True:
        req = claim_request(conn, now)
        if req is None:
            return done
        if req["collector"] == "sqlite" and req["database_id"] is not None:
            # Check de um banco só: não conta como execução do coletor (não zera o intervalo nem o selo stale).
            res = execute("sqlite", now, {**sources, "sqlite_database_id": req["database_id"],
                                          "sqlite_force_check": True}, timeout)
            finish_request(conn, req["id"], now, res.ok, None if res.ok else (res.error or res.status))
            done.append(req["id"])
            continue
        if req["collector"] == "rede" and req["net_target_id"] is not None:
            # Check de um alvo só: não conta como execução do coletor (não zera o intervalo nem o selo stale).
            res = execute("rede", now, {**sources, "net_target_id": req["net_target_id"]}, timeout)
            finish_request(conn, req["id"], now, res.ok, None if res.ok else (res.error or res.status))
            done.append(req["id"])
            continue
        names = list(NAMES) if req["collector"] == "all" else [req["collector"]]
        if req["collector"] != "all" and req["collector"] not in INTERVALS:
            finish_request(conn, req["id"], now, False, "coletor desconhecido")
            done.append(req["id"])
            continue
        problems = []
        for name in names:
            res = run_named(conn, name, now, sources, timeout)
            if not res.ok:
                problems.append(f"{name}: {res.error or res.status}")
        finish_request(conn, req["id"], now, not problems, "; ".join(problems) if problems else None)
        done.append(req["id"])


def run_cycle(now: Optional[datetime] = None, *, only: Optional[list[str]] = None, sources: Optional[dict] = None,
              timeout: float = COLLECTOR_TIMEOUT) -> dict:
    now = now or utcnow()
    sources = sources or {}
    conn = connect()
    summary: dict = {"requests": [], "ran": {}, "retention": False}
    try:
        summary["retention"] = apply_retention(conn, now)
        summary["requests"] = process_requests(conn, now, sources, timeout)
        if not only:
            from server.collectors import knowledge
            changed = knowledge.changed_projects(conn)
            for project_id in changed:
                knowledge.refresh_project(conn, project_id, now)
            summary["changed_docs"] = len(changed)
        for name in NAMES:
            if only and name not in only:
                continue
            if is_due(conn, name, now):
                res = run_named(conn, name, now, sources, timeout)
                summary["ran"][name] = res.status
        # Retrato do Hoje para o nginx servir com a API fora. Falha aqui não derruba os coletores:
        # a tela mostra o snapshot anterior (ou "sem snapshot") e o resumo registra o motivo.
        try:
            summary["snapshot"] = snapshot.write_snapshot(conn, now=now)
        except Exception as exc:  # noqa: BLE001 - o timer precisa terminar limpo
            summary["snapshot"] = f"failed: {_safe_error(exc)}"
    finally:
        conn.close()
    return summary


def _acquire_lock():
    """Trava exclusiva ao lado do banco, para duas coletas nunca rodarem ao mesmo tempo.

    Devolve o arquivo aberto (mantém a trava viva), False se outra coleta segura a trava,
    ou None se não deu para criar o arquivo (segue sem trava; a reivindicação atômica
    dos pedidos continua valendo).
    """
    import fcntl
    path = os.environ.get("COCKPIT_COLLECT_LOCK") or (db_path() + ".collect.lock")
    try:
        fh = open(path, "a")
    except OSError:
        return None
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        return False
    return fh


def main(argv: Optional[list[str]] = None, *, sources: Optional[dict] = None, now: Optional[datetime] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m server.collect")
    ap.add_argument("--once", action="store_true", help="um ciclo e sair (padrão do timer)")
    ap.add_argument("--only", default="", help="lista separada por vírgula: git,http")
    ap.add_argument("--timeout", type=float, default=COLLECTOR_TIMEOUT)
    args = ap.parse_args(argv)
    only = [n.strip() for n in args.only.split(",") if n.strip()]
    bad = [n for n in only if n not in INTERVALS]
    if bad:
        print(f"coletor desconhecido: {', '.join(bad)}", file=sys.stderr)
        return 2
    lock = _acquire_lock()
    if lock is False:
        print("outra coleta em andamento; saindo", file=sys.stderr)
        return 0
    try:
        summary = run_cycle(now, only=only or None, sources=sources, timeout=args.timeout)
    except sqlite3.Error as exc:
        print(f"banco indisponível: {_safe_error(exc)}", file=sys.stderr)
        return 3
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
