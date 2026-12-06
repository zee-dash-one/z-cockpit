"""Apoio dos testes de rotinas (plano 09, fase 1): relógio, rotina, regra, disparos e eventos."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from server import jobs_core as jc

# segunda-feira, 07/12/2026 13:00 UTC = 10:00 em America/Sao_Paulo
T0 = datetime(2026, 12, 7, 13, 0, 5, tzinfo=timezone.utc)


class Clock:
    def __init__(self, t: datetime = T0):
        self.t = t

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **kw) -> datetime:
        self.t += timedelta(**kw)
        return self.t

    def set(self, t: datetime) -> datetime:
        self.t = t
        return t


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(jc, "utcnow", c)
    return c


@pytest.fixture
def repos(tmp_path, monkeypatch):
    base = tmp_path / "repos"
    (base / "alpha").mkdir(parents=True)
    (base / "beta").mkdir()
    monkeypatch.setenv("COCKPIT_REPOS_BASE", str(base))
    return base


def make_routine(conn, name="despachar", *, trigger="cron", expr="* * * * *", tz="UTC",
                 action="despachar_tarefas", params=None, owner="servidor", **extra) -> int:
    from server import routines

    data = {"name": name, "description": "", "owner": owner,
            "trigger": {"kind": trigger, "expr": expr, "timezone": tz},
            "action": {"kind": action, "params": {} if params is None else params}, **extra}
    return routines.create_routine(conn, data, actor="hil")


def set_rule(conn, routine_id, kind, params=None, enabled=True) -> int:
    from server import gate

    return gate.upsert_rule(conn, routine_id, kind, {} if params is None else params, enabled=enabled, actor="hil")


def evs(conn, kind=None, routine_id=None) -> list:
    sql, args = "SELECT * FROM pipeline_events WHERE 1=1", []
    if kind:
        sql += " AND kind = ?"
        args.append(kind)
    if routine_id is not None:
        sql += " AND routine_id = ?"
        args.append(routine_id)
    return conn.execute(sql + " ORDER BY id", args).fetchall()


def runs(conn, routine_id=None) -> list:
    if routine_id is None:
        return conn.execute("SELECT * FROM routine_runs ORDER BY id").fetchall()
    return conn.execute("SELECT * FROM routine_runs WHERE routine_id = ? ORDER BY id", (routine_id,)).fetchall()


def routine(conn, rid):
    return conn.execute("SELECT * FROM routines WHERE id = ?", (rid,)).fetchone()


def detail(ev) -> dict:
    return json.loads(ev["detail_json"] or "{}")


def make_due(conn, rid, when=None):
    """Força a rotina a estar vencida (sem esperar o relógio)."""
    when = when or jc.utcnow()
    conn.execute("UPDATE routines SET next_due_at = ? WHERE id = ?",
                 (when.strftime("%Y-%m-%dT%H:%M:%SZ"), rid))
    conn.commit()
