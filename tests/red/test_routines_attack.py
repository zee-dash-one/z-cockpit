"""Vermelhos do plano 09, fase 1: o tick, o portão e as rotas de rotina não podem ser contornados."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import timedelta

import pytest

from server import cronexpr, gate, routines, runner
from server import jobs_core as jc
from server.collectors import iso
from server.db import connect
from tests.authkit import (ORIGIN, add_agent, add_user, bearer, local_mode,  # noqa: F401
                           session_headers)
from tests.routinekit import (clock, evs, make_due, make_routine, repos, routine, runs,  # noqa: F401
                              set_rule)
from tests.taskcronkit import add_task, jobs, make_grant

YEARLY = "0 0 1 1 *"


# ------------------------------------------------------------------ corrida entre ticks

def test_two_ticks_racing_fire_once(conn, clock, repos):
    make_grant(conn)
    tid = add_task(conn)
    rid = make_routine(conn)
    make_due(conn, rid)
    barrier = threading.Barrier(4)
    out = []

    def go():
        barrier.wait()
        out.append(routines.tick())

    ts = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(runs(conn, rid)) == 1
    assert len(jobs(conn, tid)) == 1
    assert sum(len(r["fired"]) for r in out) == 1


def test_duplicate_run_for_same_slot_is_refused_by_db(conn, clock):
    rid = make_routine(conn)
    conn.execute("INSERT INTO routine_runs (routine_id, scheduled_for, attempt, state, created_at) "
                 "VALUES (?, '2026-12-07T13:00:00Z', 1, 'pulado', '2026-12-07T13:00:00Z')", (rid,))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO routine_runs (routine_id, scheduled_for, attempt, state, created_at) "
                     "VALUES (?, '2026-12-07T13:00:00Z', 1, 'pulado', '2026-12-07T13:00:00Z')", (rid,))


def test_duplicate_routine_name_refused(conn, clock):
    make_routine(conn, name="igual")
    with pytest.raises(routines.RoutineError):
        make_routine(conn, name="igual")


def test_busy_database_tick_exits_cleanly(conn, clock):
    rid = make_routine(conn)
    make_due(conn, rid)
    other = connect()
    other.execute("BEGIN IMMEDIATE")
    try:
        res = routines.tick()
    finally:
        other.rollback()
        other.close()
    assert res["busy"] is True and runs(conn, rid) == []


def test_stale_processing_run_after_gate_is_closed_without_retry(conn, clock):
    rid = make_routine(conn, expr=YEARLY)
    conn.execute("INSERT INTO routine_runs (routine_id, scheduled_for, attempt, state, decision, created_at, "
                 "started_at) VALUES (?, ?, 1, 'processando', 'passou', ?, ?)",
                 (rid, iso(clock() - timedelta(hours=1)), iso(clock() - timedelta(hours=1)),
                  iso(clock() - timedelta(hours=1))))
    conn.commit()
    routines.tick()
    assert [r["state"] for r in runs(conn, rid)] == ["falhou"]      # a ação pode ter rodado: não repete


def test_stale_processing_run_before_gate_is_requeued(conn, clock, repos):
    rid = make_routine(conn, expr=YEARLY)
    conn.execute("INSERT INTO routine_runs (routine_id, scheduled_for, attempt, state, created_at, started_at) "
                 "VALUES (?, ?, 1, 'processando', ?, ?)",
                 (rid, iso(clock() - timedelta(hours=1)), iso(clock() - timedelta(hours=1)),
                  iso(clock() - timedelta(hours=1))))
    conn.commit()
    routines.tick()                                                  # nada rodou: volta à fila, sem falha
    routines.tick()
    assert [r["state"] for r in runs(conn, rid)] == ["concluido"]
    assert routine(conn, rid)["fail_streak"] == 0


# ------------------------------------------------------------------ expressão cron maliciosa

@pytest.mark.parametrize("expr", [
    "", "*", "* * * *", "* * * * * *", "* * * * * rm -rf /", "x * * * *", "60 * * * *", "* 24 * * *",
    "* * 0 * *", "* * 32 * *", "* * * 13 *", "* * * * 8", "*/0 * * * *", "1-100000000 * * * *",
    "5-1 * * * *", "@reboot", "@daily", "0 7 * * MON", "٣ * * * *", "* * * * *\n0 0 * * *",
    "0\t7 * * *", ",,, * * * *", "1,,2 * * * *", "-1 * * * *", "*/-5 * * * *", "0 0 31 2 *",
    "0 0 30 2 *", ",".join(str(i % 60) for i in range(500)) + " * * * *", "0" * 5000 + " * * * *",
    "1" * 10_000, "$(id) * * * *", "* * * * * ; ls", "0x1 * * * *", "1.5 * * * *", "+1 * * * *",
])
def test_bad_cron_rejected(expr):
    with pytest.raises(cronexpr.CronError):
        cronexpr.parse(expr)


def test_giant_cron_rejected_fast():
    import time

    t = time.monotonic()
    with pytest.raises(cronexpr.CronError):
        cronexpr.parse("*/1," * 100_000)
    assert time.monotonic() - t < 0.5


@pytest.mark.parametrize("tz", ["Mars/Base", "../../etc/passwd", "/etc/localtime", "", "UTC\x00", "x" * 300])
def test_bad_timezone_rejected(conn, clock, tz):
    with pytest.raises(routines.RoutineError):
        make_routine(conn, tz=tz)


@pytest.mark.parametrize("expr", ["0", "-5", "abc", "10081", "1e3", "٣", " 5"])
def test_bad_interval_rejected(conn, clock, expr):
    with pytest.raises(routines.RoutineError):
        make_routine(conn, trigger="intervalo", expr=expr)


def test_tampered_cron_in_db_fails_closed(conn, clock):
    rid = make_routine(conn)
    conn.execute("UPDATE routines SET trigger_expr = '$(reboot)' WHERE id = ?", (rid,))
    conn.commit()
    make_due(conn, rid)
    routines.tick()
    assert jobs(conn) == []
    r = routine(conn, rid)
    assert r["paused_at"] is not None                # expressão inválida no banco: rotina pausada
    assert evs(conn, "routine.paused", rid)


# ------------------------------------------------------------------ regra bypassada

@pytest.mark.parametrize("params", ['{nao json', '[]', '{"inicio": "25:00", "fim": "26:00", "dias": null, "fuso": "UTC"}',
                                    '{"inicio": "08:00", "fim": "18:00", "dias": null, "fuso": "Mars/Base"}',
                                    '{"inicio": "08:00", "fim": "18:00", "dias": null, "fuso": "UTC", "extra": 1}'])
def test_tampered_rule_params_fail_closed(conn, clock, repos, params):
    make_grant(conn)
    add_task(conn)
    rid = make_routine(conn)
    set_rule(conn, rid, "janela", {"inicio": "00:00", "fim": "23:59", "dias": None, "fuso": "UTC"})
    conn.execute("UPDATE gate_rules SET params_json = ? WHERE routine_id = ?", (params, rid))
    conn.commit()
    make_due(conn, rid)
    routines.tick()
    assert runs(conn, rid)[0]["decision"] == "pulou" and jobs(conn) == []
    assert "regra" in evs(conn, "gate.skipped", rid)[-1]["message"]


def test_unknown_rule_kind_in_db_fails_closed(conn, clock, repos):
    make_grant(conn)
    add_task(conn)
    rid = make_routine(conn)
    conn.execute("INSERT INTO gate_rules (routine_id, kind, params_json, enabled, created_by, created_at, updated_at) "
                 "VALUES (?, 'liberar_tudo', '{}', 1, 'x', '2026-01-01', '2026-01-01')", (rid,))
    conn.commit()
    make_due(conn, rid)
    routines.tick()
    assert runs(conn, rid)[0]["decision"] == "pulou" and jobs(conn) == []


def test_rule_of_other_routine_does_not_leak(conn, clock, repos):
    a = make_routine(conn, name="ra")
    b = make_routine(conn, name="rb")
    set_rule(conn, a, "so_avisar")
    make_due(conn, b)
    routines.tick()
    assert runs(conn, b)[0]["decision"] == "passou"


@pytest.mark.parametrize("kind,params", [
    ("janela", {"inicio": "8:00", "fim": "18:00", "dias": None, "fuso": "UTC"}),
    ("janela", {"inicio": "08:00", "fim": "18:00", "dias": ["segunda"], "fuso": "UTC"}),
    ("janela", {"inicio": "08:00", "fim": "08:00", "dias": None, "fuso": "UTC"}),
    ("janela", {"inicio": "08:00", "fim": "18:00", "dias": [], "fuso": "UTC"}),
    ("janela", {"inicio": "08:00", "fim": "18:00", "fuso": "UTC"}),
    ("limite_dia", {"max": 0}),
    ("limite_dia", {"max": "5"}),
    ("limite_dia", {"max": True}),
    ("limite_dia", {}),
    ("aprovacao", {"modo": "nunca"}),
    ("aprovacao", {"modo": "automatica_por_permissao", "approved_by": "hil"}),
    ("sensivel", {"modo": "liberar"}),
    ("pausa_por_falha", {"falhas": 0}),
    ("recursos", {"carga_max": None, "memoria_livre_min_mb": None, "disco_livre_min_pct": None}),
    ("recursos", {"carga_max": -1, "memoria_livre_min_mb": None, "disco_livre_min_pct": None}),
    ("uma_por_vez", {"x": 1}),
    ("so_avisar", {"comando": "rm -rf /"}),
    ("liberar_tudo", {}),
    ("dependencia", {"rotina": 1}),
])
def test_rule_params_validated(conn, clock, kind, params):
    rid = make_routine(conn)
    with pytest.raises(gate.RuleError):
        set_rule(conn, rid, kind, params)
    assert conn.execute("SELECT COUNT(*) FROM gate_rules").fetchone()[0] == 0


# ------------------------------------------------------------------ escalada de permissão

def test_routine_without_grant_creates_no_job(conn, clock, repos):
    for _ in range(5):
        add_task(conn)
    rid = make_routine(conn)
    make_due(conn, rid)
    routines.tick()
    assert jobs(conn) == []
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE state = 'requested'").fetchone()[0] == 0


def test_always_human_still_needs_grant(conn, clock, repos):
    add_task(conn)
    rid = make_routine(conn)
    set_rule(conn, rid, "aprovacao", {"modo": "sempre_humana"})
    make_due(conn, rid)
    routines.tick()
    assert jobs(conn) == []                       # sem permissão vigente nunca recebe job `requested`


def test_sensitive_ask_still_needs_grant(conn, clock, repos):
    add_task(conn, title="deploy do cofre")
    rid = make_routine(conn)
    set_rule(conn, rid, "sensivel", {"modo": "pedir_aprovacao"})
    make_due(conn, rid)
    routines.tick()
    assert jobs(conn) == []


def test_routine_cannot_raise_tier_beyond_grant(conn, clock, repos):
    make_grant(conn, tiers=["light"])
    tid = add_task(conn, priority="alta")
    rid = make_routine(conn)
    make_due(conn, rid)
    routines.tick()
    (row, payload), = jobs(conn, tid)
    assert payload["tier"] == "light"


def test_revoked_grant_between_ticks(conn, clock, repos):
    from server import run_grants

    make_grant(conn)
    add_task(conn)
    rid = make_routine(conn)
    run_grants.revoke(conn, "codex", "hil", jc.utcnow())
    conn.commit()
    make_due(conn, rid)
    routines.tick()
    assert jobs(conn) == []


@pytest.mark.parametrize("params", [{"max_jobs": 0}, {"max_jobs": 51}, {"max_jobs": "5"},
                                    {"max_jobs": 5, "prompt": "rm -rf /"}, {"max_jobs": 5, "agent": "claude"},
                                    {"comando": "ls"}])
def test_action_params_strict(conn, clock, params):
    with pytest.raises(routines.RoutineError):
        make_routine(conn, params=params)


@pytest.mark.parametrize("action", ["shell", "deploy", "restart_service", "rm -rf /", "run_agent"])
def test_action_outside_vocabulary_refused(conn, clock, action):
    with pytest.raises(routines.RoutineError):
        make_routine(conn, action=action)


@pytest.mark.parametrize("action,params", [("coletor", {"coletor": "git"})])
def test_modeled_actions_not_implemented_yet(conn, clock, action, params):
    with pytest.raises(routines.RoutineError, match="ainda não implementada"):
        make_routine(conn, action=action, params=params)


def test_event_trigger_outside_list_refused(conn, clock):
    with pytest.raises(routines.RoutineError, match="evento fora da lista"):
        make_routine(conn, trigger="evento", expr="git.main_changed")


def test_tampered_action_in_db_is_skipped(conn, clock, repos):
    make_grant(conn)
    add_task(conn)
    rid = make_routine(conn)
    with pytest.raises(sqlite3.IntegrityError):          # a CHECK do banco já barra ação fora da lista
        conn.execute("UPDATE routines SET action_kind = 'shell' WHERE id = ?", (rid,))
    conn.execute("PRAGMA ignore_check_constraints = ON")   # simula escrita direta que contorna a CHECK
    conn.execute("UPDATE routines SET action_kind = 'shell', action_params_json = '{\"cmd\": \"id\"}' WHERE id = ?",
                 (rid,))
    conn.commit()
    conn.execute("PRAGMA ignore_check_constraints = OFF")
    make_due(conn, rid)
    routines.tick()
    assert jobs(conn) == [] and runs(conn, rid)[0]["decision"] == "pulou"


def test_modeled_action_in_db_is_skipped(conn, clock, repos):
    rid = make_routine(conn)
    conn.execute("UPDATE routines SET action_kind = 'coletor', action_params_json = '{\"coletor\": \"git\"}' WHERE id = ?",
                 (rid,))
    conn.commit()
    make_due(conn, rid)
    routines.tick()
    assert jobs(conn) == [] and runs(conn, rid)[0]["decision"] == "pulou"


def test_event_trigger_in_db_never_fires(conn, clock):
    rid = make_routine(conn)
    conn.execute("UPDATE routines SET trigger_kind = 'evento', trigger_expr = 'git.main_changed' WHERE id = ?", (rid,))
    conn.commit()
    make_due(conn, rid)
    routines.tick()
    assert runs(conn, rid) == []


# ------------------------------------------------------------------ só avisar

def test_only_notify_never_creates_job_even_with_grant(conn, clock, repos):
    make_grant(conn)
    for _ in range(3):
        add_task(conn)
    rid = make_routine(conn)
    set_rule(conn, rid, "so_avisar")
    for _ in range(3):
        make_due(conn, rid)
        routines.tick()
        clock.advance(minutes=1)
    assert jobs(conn) == []


# ------------------------------------------------------------------ eventos append-only e redação

def test_pipeline_events_cannot_be_updated(conn, clock):
    make_routine(conn)
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE pipeline_events SET message = 'apagado'")
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("UPDATE pipeline_events SET kind = 'gate.passed', severity = 'info'")


def test_recent_pipeline_events_cannot_be_deleted(conn, clock):
    make_routine(conn)
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute("DELETE FROM pipeline_events")
    assert conn.execute("SELECT COUNT(*) FROM pipeline_events").fetchone()[0] >= 1


def test_only_events_older_than_retention_can_be_deleted(conn, clock):
    conn.execute("INSERT INTO pipeline_events (ts, kind, severity, message) VALUES ('2020-01-01T00:00:00Z', 'x.y', 'info', 'm')")
    conn.commit()
    conn.execute("DELETE FROM pipeline_events WHERE ts < '2021-01-01'")
    conn.commit()


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_no_write_route_for_events(client, conn, method):
    r = getattr(client, method)("/api/pipeline-events", headers={"X-Actor": "hil"})
    assert r.status_code in (404, 405)
    r = getattr(client, method)("/api/pipeline-events/1", headers={"X-Actor": "hil"})
    assert r.status_code in (404, 405)


def test_event_detail_is_redacted(conn, clock):
    routines.emit(conn, "routine.notice", "aviso", severity="aviso", detail={
        "token": "abc123SECRET", "nested": {"password": "hunter2", "list": ["Bearer xyz.SECRET"]},
        "url": "https://user:pw@host/x", "msg": "api_key=SECRET999", "Authorization": "Basic SECRETX",
        "cookie": "zc_session=SECRETC"})
    conn.commit()
    raw = evs(conn, "routine.notice")[-1]["detail_json"]
    for leaked in ("abc123SECRET", "hunter2", "xyz.SECRET", "user:pw", "SECRET999", "SECRETX", "SECRETC"):
        assert leaked not in raw, raw


def test_event_message_is_redacted_and_bounded(conn, clock):
    routines.emit(conn, "routine.notice", "falhou token=SEGREDO " + "x" * 5000, severity="aviso",
                  detail={"big": "y" * 100_000, "deep": [[[[[[[[[[[["z"]]]]]]]]]]]]})
    conn.commit()
    ev = evs(conn, "routine.notice")[-1]
    assert "SEGREDO" not in ev["message"] and len(ev["message"]) <= 500
    assert len(ev["detail_json"]) <= routines.DETAIL_MAX


def test_unknown_event_kind_refused(conn):
    with pytest.raises(ValueError):
        routines.emit(conn, "qualquer.coisa", "x")


def test_failure_error_text_is_redacted_in_events(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY, max_retries=0)

    def boom(*a, **kw):
        raise ValueError("falhou com password=SUPERSECRET")

    monkeypatch.setattr(routines.ACTIONS["despachar_tarefas"], "run", boom)
    make_due(conn, rid)
    routines.tick()
    blob = json.dumps([dict(e) for e in evs(conn, routine_id=rid)]) + json.dumps([dict(r) for r in runs(conn, rid)])
    assert "SUPERSECRET" not in blob


# ------------------------------------------------------------------ tick demorado

def test_slow_tick_records_warning(conn, clock, monkeypatch):
    t = iter([0.0, 6.5])
    monkeypatch.setattr(routines, "_monotonic", lambda: next(t, 6.5))
    routines.tick()
    ev = evs(conn, "tick.slow")
    assert ev and ev[-1]["severity"] == "aviso"


def test_fast_tick_records_nothing(conn, clock):
    routines.tick()
    assert evs(conn, "tick.slow") == []


# ------------------------------------------------------------------ concorrência global (runner)

def _approved(conn, kind, payload, project_id=None):
    cur = conn.execute("INSERT INTO jobs (project_id, kind, summary, payload_json, requested_by, state, approved_by, approved_at) "
                       "VALUES (?, ?, 't', ?, 'hil', 'approved', 'hil', ?)", (project_id, kind, payload, iso(jc.utcnow())))
    conn.commit()
    return cur.lastrowid


AGENT = '{"agent":"codex","tier":"light","prompt":"oi"}'


def _two_projects(conn):
    ids = []
    for slug in ("conc-um", "conc-dois"):
        conn.execute("INSERT OR IGNORE INTO projects (slug, name) VALUES (?, ?)", (slug, slug))
        ids.append(conn.execute("SELECT id FROM projects WHERE slug = ?", (slug,)).fetchone()[0])
    conn.commit()
    return ids


def test_only_one_agent_job_at_a_time(conn):
    a = _approved(conn, "run_agent", AGENT)
    b = _approved(conn, "run_agent", AGENT)
    assert runner.claim(conn, ["run_agent"])["id"] == a
    assert runner.claim(conn, ["run_agent"]) is None           # espera: não descarta
    assert conn.execute("SELECT state FROM jobs WHERE id = ?", (b,)).fetchone()["state"] == "approved"
    conn.execute("UPDATE jobs SET state = 'done', ended_at = ? WHERE id = ?", (iso(jc.utcnow()), a))
    conn.commit()
    assert runner.claim(conn, ["run_agent"])["id"] == b


def test_two_scripts_at_most(conn):
    ids = [_approved(conn, "backup", '{"target":"x"}') for _ in range(3)]
    assert runner.claim(conn)["id"] == ids[0]
    assert runner.claim(conn)["id"] == ids[1]
    assert runner.claim(conn) is None
    assert conn.execute("SELECT state FROM jobs WHERE id = ?", (ids[2],)).fetchone()["state"] == "approved"


def test_agent_limit_does_not_block_scripts(conn):
    _approved(conn, "run_agent", AGENT)
    _approved(conn, "run_agent", AGENT)
    b = _approved(conn, "backup", '{"target":"x"}')
    assert runner.claim(conn)["kind"] == "run_agent"
    assert runner.claim(conn)["id"] == b


def test_concurrency_limit_from_settings(conn):
    routines.set_settings(conn, {**routines.get_settings(conn), "max_agent_jobs": 2}, actor="hil")
    p1, p2 = _two_projects(conn)
    _approved(conn, "run_agent", AGENT, p1)
    _approved(conn, "run_agent", '{"agent":"claude","tier":"light","prompt":"oi"}', p2)
    assert runner.claim(conn, ["run_agent"]) and runner.claim(conn, ["run_agent"])


def test_tampered_settings_fall_back_to_safe_defaults(conn):
    conn.execute("INSERT OR REPLACE INTO routine_settings (key, value_json, updated_by, updated_at) "
                 "VALUES ('max_agent_jobs', '9999', 'x', 'x')")
    conn.commit()
    assert routines.get_settings(conn)["max_agent_jobs"] == 5      # valor adulterado: volta ao padrão


# ------------------------------------------------------------------ deploy/restart nunca repetem

def _job_action(kind):
    def run(conn, *, routine, run, decision, now):
        payload = {"target": "x"} if kind != "run_agent" else {"agent": "codex", "tier": "light", "prompt": "x"}
        cur = conn.execute(
            "INSERT INTO jobs (kind, summary, payload_json, requested_by, state, approved_by, approved_at, "
            "routine_run_id) VALUES (?, 't', ?, 'rotina', 'approved', 'hil', ?, ?)",
            (kind, json.dumps(payload), iso(now), run["id"]))
        conn.commit()
        return {"job_id": cur.lastrowid}
    return run


@pytest.mark.parametrize("kind", ["deploy", "restart_service"])
def test_deploy_and_restart_never_retry(conn, clock, monkeypatch, kind):
    rid = make_routine(conn, expr=YEARLY, max_retries=3)
    spec = routines.ACTIONS["despachar_tarefas"]
    monkeypatch.setattr(spec, "run", _job_action(kind))
    monkeypatch.setattr(spec, "single_job", True)
    make_due(conn, rid)
    routines.tick()
    run = runs(conn, rid)[0]
    assert run["state"] == "aguardando" and run["job_id"]
    conn.execute("UPDATE jobs SET state = 'running', started_at = ? WHERE id = ?", (iso(clock()), run["job_id"]))
    conn.execute("UPDATE jobs SET state = 'failed', ended_at = ?, exit_code = 124, error = 'timeout após 300s' "
                 "WHERE id = ?", (iso(clock()), run["job_id"]))
    conn.commit()
    for _ in range(4):
        routines.tick()
        clock.advance(minutes=31)
    assert [r["state"] for r in runs(conn, rid)] == ["falhou"]
    assert evs(conn, "run.retry_scheduled", rid) == []
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 1


def test_idempotent_job_action_retries_on_transient(conn, clock, monkeypatch):
    rid = make_routine(conn, expr=YEARLY)
    spec = routines.ACTIONS["despachar_tarefas"]
    monkeypatch.setattr(spec, "run", _job_action("backup"))
    monkeypatch.setattr(spec, "single_job", True)
    make_due(conn, rid)
    routines.tick()
    job = runs(conn, rid)[0]["job_id"]
    conn.execute("UPDATE jobs SET state = 'running', started_at = ? WHERE id = ?", (iso(clock()), job))
    conn.execute("UPDATE jobs SET state = 'failed', ended_at = ?, exit_code = 124, error = 'timeout' WHERE id = ?",
                 (iso(clock()), job))
    conn.commit()
    routines.tick()
    assert evs(conn, "run.retry_scheduled", rid)
    assert runs(conn, rid)[0]["failure_kind"] == "transitoria"


def test_quota_failure_does_not_retry(conn, clock, monkeypatch):
    rid = make_routine(conn, expr=YEARLY)
    spec = routines.ACTIONS["despachar_tarefas"]
    monkeypatch.setattr(spec, "run", _job_action("run_agent"))
    monkeypatch.setattr(spec, "single_job", True)
    make_due(conn, rid)
    routines.tick()
    job = runs(conn, rid)[0]["job_id"]
    conn.execute("UPDATE jobs SET state = 'running', started_at = ? WHERE id = ?", (iso(clock()), job))
    conn.execute("UPDATE jobs SET state = 'failed', ended_at = ?, exit_code = 1, "
                 "error = 'rate limit: quota exceeded' WHERE id = ?", (iso(clock()), job))
    conn.commit()
    routines.tick()
    assert runs(conn, rid)[0]["failure_kind"] == "cota"
    assert evs(conn, "run.retry_scheduled", rid) == []


def test_tampered_run_pointing_to_failed_deploy_never_retries(conn, clock):
    rid = make_routine(conn, expr=YEARLY, max_retries=3)
    cur = conn.execute("INSERT INTO jobs (kind, summary, payload_json, requested_by, state, ended_at, exit_code, error) "
                       "VALUES ('deploy', 't', '{\"target\":\"x\"}', 'hil', 'failed', ?, 124, 'timeout')", (iso(clock()),))
    conn.execute("INSERT INTO routine_runs (routine_id, scheduled_for, attempt, state, decision, job_id, created_at) "
                 "VALUES (?, ?, 1, 'aguardando', 'passou', ?, ?)", (rid, iso(clock()), cur.lastrowid, iso(clock())))
    conn.commit()
    routines.tick()
    assert evs(conn, "run.retry_scheduled", rid) == []
    assert runs(conn, rid)[0]["state"] == "falhou"


def test_heartbeat_timeout_marks_run(conn, clock, monkeypatch):
    rid = make_routine(conn, expr=YEARLY)
    spec = routines.ACTIONS["despachar_tarefas"]
    monkeypatch.setattr(spec, "run", _job_action("backup"))
    monkeypatch.setattr(spec, "single_job", True)
    make_due(conn, rid)
    routines.tick()
    job = runs(conn, rid)[0]["job_id"]
    conn.execute("UPDATE jobs SET state = 'running', started_at = ?, heartbeat_at = ? WHERE id = ?",
                 (iso(clock()), iso(clock()), job))
    conn.commit()
    clock.advance(minutes=29)
    routines.tick()
    assert runs(conn, rid)[0]["state"] == "aguardando"          # duração longa com batimento não estoura
    conn.execute("UPDATE jobs SET heartbeat_at = ? WHERE id = ?", (iso(clock()), job))
    conn.commit()
    clock.advance(minutes=29)
    routines.tick()
    assert runs(conn, rid)[0]["state"] == "aguardando"
    clock.advance(minutes=2)
    routines.tick()
    run = runs(conn, rid)[0]
    assert run["state"] == "falhou" and run["failure_kind"] == "timeout"
    assert evs(conn, "run.timeout", rid)
    assert evs(conn, "run.retry_scheduled", rid) == []          # o processo pode estar vivo: não repete


def test_runner_writes_heartbeat(conn, tmp_path, monkeypatch):
    script = tmp_path / "b.sh"
    script.write_text("#!/bin/sh\nsleep 0.5\n")
    script.chmod(0o755)
    targets = tmp_path / "targets.json"
    targets.write_text(json.dumps({"backup": {"x": str(script)}}))
    monkeypatch.setenv("COCKPIT_JOB_TARGETS_FILE", str(targets))
    monkeypatch.setattr(runner, "HEARTBEAT_EVERY_S", 0.1)
    jid = _approved(conn, "backup", '{"target":"x"}')
    runner.run_once()
    row = conn.execute("SELECT heartbeat_at, state FROM jobs WHERE id = ?", (jid,)).fetchone()
    assert row["state"] == "done" and row["heartbeat_at"]


# ------------------------------------------------------------------ rotas: só o hil com sessão local

GOOD = {"name": "despachar-tarefas", "description": "", "owner": "servidor",
        "trigger": {"kind": "cron", "expr": "*/10 * * * *", "timezone": "America/Sao_Paulo"},
        "action": {"kind": "despachar_tarefas", "params": {"max_jobs": 5}}}
RULE = {"routine_id": None, "kind": "limite_dia", "params": {"max": 3}, "enabled": True}


def _writes(client, rid, rule_id):
    return [
        ("post", "/api/routines", GOOD),
        ("patch", f"/api/routines/{rid}", {"description": "x"}),
        ("patch", f"/api/routines/{rid}", {"enabled": False}),
        ("post", f"/api/routines/{rid}/pause", None),
        ("post", f"/api/routines/{rid}/resume", None),
        ("post", f"/api/routines/{rid}/run-now", None),
        ("delete", f"/api/routines/{rid}", None),
        ("put", "/api/gate-rules", RULE),
        ("delete", f"/api/gate-rules/{rule_id}", None),
        ("put", "/api/routines/settings", routines.DEFAULT_SETTINGS),
    ]


def _call(client, method, url, body, headers):
    kw = {"headers": headers}
    if body is not None:
        kw["json"] = body
    return getattr(client, method)(url, **kw) if method != "delete" else client.delete(url, headers=headers)


@pytest.fixture
def seeded(conn, clock):
    rid = make_routine(conn, name="existente")
    rule_id = set_rule(conn, None, "limite_dia", {"max": 1})
    return rid, rule_id


def _unchanged(conn, rid):
    r = routine(conn, rid)
    assert r["deleted_at"] is None and r["paused_at"] is None and r["description"] == ""
    assert conn.execute("SELECT COUNT(*) FROM routines").fetchone()[0] == 1
    assert conn.execute("SELECT params_json FROM gate_rules").fetchone()[0] == '{"max": 1}'


def test_agent_without_server_edit_cannot_write_routines(client, conn, local_mode, seeded):
    rid, rule_id = seeded
    token = add_agent(conn, "codex", grants=[("servidor", None, ["criar", "concluir"]), ("projetos", None, ["editar"])])
    for method, url, body in _writes(client, rid, rule_id):
        r = _call(client, method, url, body, bearer(token))
        assert r.status_code == 403, (method, url, r.text)
    _unchanged(conn, rid)


def test_agent_with_server_edit_writes_and_signs_the_event(client, conn, local_mode, seeded):
    rid, rule_id = seeded
    token = add_agent(conn, "codex", grants=[("servidor", None, ["editar"])])
    for method, url, body in _writes(client, rid, rule_id):
        r = _call(client, method, url, body, bearer(token))
        assert r.status_code in (200, 201, 202, 409), (method, url, r.text)
    assert routine(conn, rid)["deleted_at"] is not None
    assert any("codex" in (e["message"] if "message" in e.keys() else e["summary"]) for e in evs(conn))
    conn.execute("UPDATE agents SET revoked_at = '2026-12-30T00:00:00Z'")
    conn.commit()
    assert client.post("/api/routines", json={**GOOD, "name": "depois"}, headers=bearer(token)).status_code == 401


def test_agent_token_in_stub_mode_cannot_write(client, conn, seeded):
    rid, rule_id = seeded
    token = add_agent(conn, "codex", grants=[("servidor", None, ["criar", "concluir", "editar"])])
    for method, url, body in _writes(client, rid, rule_id):
        assert _call(client, method, url, body, bearer(token)).status_code == 403, url
    _unchanged(conn, rid)


def test_stub_hil_is_not_local_session(client, conn, seeded):
    rid, rule_id = seeded
    for method, url, body in _writes(client, rid, rule_id):
        assert _call(client, method, url, body, {"X-Actor": "hil"}).status_code == 403, url
    _unchanged(conn, rid)


def test_no_session_is_401(client, conn, local_mode, seeded):
    rid, rule_id = seeded
    for method, url, body in _writes(client, rid, rule_id):
        assert _call(client, method, url, body, ORIGIN).status_code == 401, url
    _unchanged(conn, rid)


def test_other_human_is_403(client, conn, local_mode, seeded):
    rid, rule_id = seeded
    add_user(conn, "maria")
    h = session_headers(client, "maria")
    for method, url, body in _writes(client, rid, rule_id):
        assert _call(client, method, url, body, h).status_code == 403, url
    _unchanged(conn, rid)


def test_loaned_session_is_403(client, conn, local_mode, seeded, tmp_path, monkeypatch):
    rid, rule_id = seeded
    add_user(conn)
    h = session_headers(client)
    from server import api_secrets
    monkeypatch.setattr(api_secrets, "_is_loaned_session", lambda request, conn: True)
    for method, url, body in _writes(client, rid, rule_id):
        assert _call(client, method, url, body, h).status_code == 403, url
    _unchanged(conn, rid)


def test_cross_origin_is_403(client, conn, local_mode, seeded):
    rid, _ = seeded
    add_user(conn)
    h = session_headers(client)
    h["Origin"] = "http://evil.example"
    assert client.post("/api/routines", json=GOOD, headers=h).status_code == 403


def test_agent_can_read_routines_and_events(client, conn, local_mode, seeded):
    token = add_agent(conn, "codex")
    assert client.get("/api/routines", headers=bearer(token)).status_code == 200
    assert client.get("/api/pipeline-events", headers=bearer(token)).status_code == 200


@pytest.fixture
def hil(client, conn, local_mode):
    add_user(conn)
    return session_headers(client)


@pytest.mark.parametrize("body", [
    {**GOOD, "extra": 1},
    {**GOOD, "name": "../etc"},
    {**GOOD, "name": "A B"},
    {**GOOD, "name": ""},
    {**GOOD, "owner": "malice"},
    {**GOOD, "owner": "hil"},
    {**GOOD, "trigger": {"kind": "cron", "expr": "* * * * * rm", "timezone": "UTC"}},
    {**GOOD, "trigger": {"kind": "cron", "expr": "*/10 * * * *", "timezone": "Mars/Base"}},
    {**GOOD, "trigger": {"kind": "shell", "expr": "ls", "timezone": "UTC"}},
    {**GOOD, "trigger": {"kind": "evento", "expr": "git.main_changed", "timezone": "UTC"}},
    {**GOOD, "action": {"kind": "shell", "params": {"cmd": "id"}}},
    {**GOOD, "action": {"kind": "despachar_tarefas", "params": {"max_jobs": 5, "approved": True}}},
    {**GOOD, "action": {"kind": "despachar_tarefas", "command": "ls", "params": {}}},
    {**GOOD, "action": {"kind": "coletor", "params": {"coletor": "git"}}},
    {**GOOD, "enabled": "true"},
    {**GOOD, "max_retries": 4},
    {**GOOD, "max_retries": -1},
    {**GOOD, "retry_delays_min": [0]},
    {**GOOD, "heartbeat_timeout_min": 0},
    {**GOOD, "created_by": "hil"},
    {k: v for k, v in GOOD.items() if k != "trigger"},
    [GOOD],
    "rotina",
])
def test_strict_body_422_in_portuguese(client, conn, hil, body):
    r = client.post("/api/routines", json=body, headers=hil)
    assert r.status_code == 422, (body, r.text)
    detail = r.json()["detail"]
    assert isinstance(detail, list) and detail and all("field" in d and "message" in d for d in detail)
    msgs = " ".join(d["message"] for d in detail)
    for english in ("Field required", "Input should", "Extra inputs", "Value error"):
        assert english not in msgs
    assert conn.execute("SELECT COUNT(*) FROM routines").fetchone()[0] == 0


def test_duplicate_name_is_409(client, conn, hil):
    assert client.post("/api/routines", json=GOOD, headers=hil).status_code == 201
    assert client.post("/api/routines", json=GOOD, headers=hil).status_code == 409


def test_body_over_16kb_is_413(client, conn, hil):
    body = json.dumps({**GOOD, "description": "x" * 20_000})
    r = client.post("/api/routines", content=body, headers={**hil, "content-type": "application/json"})
    assert r.status_code == 413


def test_invalid_json_is_422(client, conn, hil):
    r = client.post("/api/routines", content=b"{nope", headers={**hil, "content-type": "application/json"})
    assert r.status_code == 422


@pytest.mark.parametrize("body", [
    {**RULE, "kind": "liberar_tudo"},
    {**RULE, "params": {"max": 0}},
    {**RULE, "routine_id": 999},
    {**RULE, "extra": True},
    {"kind": "limite_dia", "params": {"max": 1}, "enabled": True},
])
def test_rule_body_strict(client, conn, hil, body):
    r = client.put("/api/gate-rules", json=body, headers=hil)
    assert r.status_code == 422, r.text
    assert conn.execute("SELECT COUNT(*) FROM gate_rules").fetchone()[0] == 0


@pytest.mark.parametrize("patch", [{"name": "outro"}, {"owner": "codex"}, {"action": {"kind": "shell", "params": {}}},
                                   {"paused_at": None}, {"fail_streak": 0}, {"next_due_at": "2020-01-01T00:00:00Z"}])
def test_patch_cannot_touch_protected_fields(client, conn, hil, patch):
    rid = client.post("/api/routines", json=GOOD, headers=hil).json()["id"]
    r = client.patch(f"/api/routines/{rid}", json=patch, headers=hil)
    assert r.status_code == 422, r.text


def test_settings_body_strict(client, conn, hil):
    bad = {**routines.DEFAULT_SETTINGS, "max_agent_jobs": 0}
    assert client.put("/api/routines/settings", json=bad, headers=hil).status_code == 422
    bad = {**routines.DEFAULT_SETTINGS, "max_retries": 4}
    assert client.put("/api/routines/settings", json=bad, headers=hil).status_code == 422
    bad = {**routines.DEFAULT_SETTINGS, "retry_delays_min": [1, 5]}
    assert client.put("/api/routines/settings", json=bad, headers=hil).status_code == 422


def test_paused_by_gate_resumes_for_an_editor_only(client, conn, local_mode, clock):
    rid = make_routine(conn, expr=YEARLY)
    conn.execute("UPDATE routines SET paused_at = ?, paused_by = 'portão', fail_streak = 3 WHERE id = ?",
                 (iso(clock()), rid))
    conn.commit()
    reader = add_agent(conn, "gemini", grants=[("servidor", None, ["criar"])])
    assert client.post(f"/api/routines/{rid}/resume", headers=bearer(reader)).status_code == 403
    assert routine(conn, rid)["paused_at"] is not None
    editor = add_agent(conn, "codex", grants=[("servidor", None, ["editar"])])
    assert client.post(f"/api/routines/{rid}/resume", headers=bearer(editor)).status_code == 200
    assert routine(conn, rid)["paused_at"] is None


# ------------------------------------------------------------------ banco ocupado no meio do tick

def test_lock_during_gate_does_not_count_as_failure(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY)
    real = gate.evaluate
    calls = {"n": 0}

    def flaky(*a, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(*a, **kw)

    monkeypatch.setattr(gate, "evaluate", flaky)
    for _ in range(3):                                   # três ticks disputados seguidos
        make_due(conn, rid)
        calls["n"] = 0
        res = routines.tick()
        assert res["busy"] is True
        clock.advance(minutes=11)
        monkeypatch.setattr(gate, "evaluate", real)
        routines.tick()                                  # retoma o disparo que ficou sem decisão
        monkeypatch.setattr(gate, "evaluate", flaky)
    r = routine(conn, rid)
    assert r["paused_at"] is None and r["fail_streak"] == 0
    assert all(x["state"] != "falhou" for x in runs(conn, rid))
    assert sum(1 for x in runs(conn, rid) if x["state"] == "concluido") == 3


def test_big_dispatch_result_keeps_created_list(conn, clock, repos):
    make_grant(conn)
    make_grant(conn, agent="claude", auto_run=0)
    for _ in range(60):
        add_task(conn, assigned_to="claude", title="Tarefa sem permissão " + "x" * 150)
    tid = add_task(conn)
    rid = make_routine(conn, params={"max_jobs": 50})
    make_due(conn, rid)
    routines.tick()
    result = json.loads(runs(conn, rid)[0]["result_json"])
    assert result["created"][0]["task_id"] == tid
    assert sum(result["skipped_by_reason"].values()) == 60


# ------------------------------------------------------------------ mesmo agente nunca em paralelo

def test_same_agent_never_runs_twice_at_once(conn):
    routines.set_settings(conn, {**routines.get_settings(conn), "max_agent_jobs": 2}, actor="hil")
    p1, p2 = _two_projects(conn)
    a = _approved(conn, "run_agent", AGENT, p1)
    _approved(conn, "run_agent", AGENT, p2)
    c = _approved(conn, "run_agent", '{"agent":"claude","tier":"light","prompt":"oi"}', p2)
    assert runner.claim(conn, ["run_agent"])["id"] == a
    assert runner.claim(conn, ["run_agent"])["id"] == c       # o 2º codex espera o 1º terminar
    assert runner.claim(conn, ["run_agent"]) is None


def test_malformed_payload_does_not_break_claim(conn):
    jid = _approved(conn, "run_agent", "{nao json")
    assert runner.claim(conn, ["run_agent"])["id"] == jid      # o runner marca failed ao executar
