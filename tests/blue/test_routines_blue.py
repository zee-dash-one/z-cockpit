"""Azuis do plano 09, fase 1: rotinas, portão, tick, disparos, eventos e rotas de leitura/escrita."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from server import cronexpr, gate, routines, runner
from server import jobs_core as jc
from tests.authkit import add_user, local_mode, session_headers  # noqa: F401
from tests.routinekit import (T0, clock, evs, make_due, make_routine, repos, routine, runs,  # noqa: F401
                              set_rule)
from tests.taskcronkit import add_task, jobs, make_grant

UTC = timezone.utc
YEARLY = "0 0 1 1 *"          # só dispara quando o teste força (make_due)


# ------------------------------------------------------------------ expressão cron

@pytest.mark.parametrize("expr,after,expected", [
    ("* * * * *", "2026-12-07T13:00:05", "2026-12-07T13:01:00"),
    ("*/15 * * * *", "2026-12-07T13:00:00", "2026-12-07T13:15:00"),
    ("0 7 * * *", "2026-12-07T13:00:00", "2026-12-08T07:00:00"),
    ("30 3 1 * *", "2026-12-07T00:00:00", "2027-01-01T03:30:00"),
    ("0 9 * * 1-5", "2026-12-11T10:00:00", "2026-12-14T09:00:00"),     # sexta depois das 9 -> segunda
    ("0 0 * * 7", "2026-12-07T00:00:00", "2026-12-13T00:00:00"),       # 7 = domingo
    ("0 0 29 2 *", "2026-12-07T00:00:00", "2028-02-29T00:00:00"),
    ("5,10-12/2 1 * * *", "2026-12-07T01:06:00", "2026-12-07T01:10:00"),
    ("0 12 1 * 1", "2026-12-02T00:00:00", "2026-12-07T12:00:00"),      # dia 1 OU segunda (regra do cron)
])
def test_cron_next_utc(expr, after, expected):
    spec = cronexpr.parse(expr)
    got = cronexpr.next_after(spec, datetime.fromisoformat(after).replace(tzinfo=UTC), "UTC")
    assert got == datetime.fromisoformat(expected).replace(tzinfo=UTC)


def test_cron_next_in_hil_timezone():
    spec = cronexpr.parse("0 7 * * *")
    got = cronexpr.next_after(spec, T0, "America/Sao_Paulo")      # 10:00 local -> amanhã 07:00 local = 10:00 UTC
    assert got == datetime(2026, 12, 8, 10, 0, tzinfo=UTC)


def test_cron_next_across_dst():
    spec = cronexpr.parse("0 7 * * *")
    before = cronexpr.next_after(spec, datetime(2026, 3, 7, 13, 0, tzinfo=UTC), "America/New_York")
    after = cronexpr.next_after(spec, datetime(2026, 3, 8, 13, 0, tzinfo=UTC), "America/New_York")
    assert before == datetime(2026, 3, 8, 11, 0, tzinfo=UTC)          # já em horário de verão (UTC-4)
    assert after == datetime(2026, 3, 9, 11, 0, tzinfo=UTC)


def test_cron_normalizes_spaces():
    assert cronexpr.validate("  0   7 * *  * ") == "0 7 * * *"


# ------------------------------------------------------------------ criação e próximo disparo

def test_create_routine_sets_next_due_and_event(conn, clock):
    rid = make_routine(conn, expr="0 7 * * *", tz="America/Sao_Paulo")
    r = routine(conn, rid)
    assert r["next_due_at"] == "2026-12-08T10:00:00Z"            # no horário exato (sem deslocamento)
    assert len(evs(conn, "routine.created")) == 1


def test_same_time_routines_spread_by_fire_cap(conn, clock, repos):
    s = routines.get_settings(conn)
    routines.set_settings(conn, {**s, "max_fires_per_tick": 3}, actor="hil")
    ids = [make_routine(conn, name=f"r{i}", expr="0 7 * * *") for i in range(7)]
    clock.set(datetime(2026, 12, 8, 7, 0, 1, tzinfo=UTC))
    fired = [len(routines.tick()["fired"]) for _ in range(3)]
    assert fired == [3, 3, 1] and len(runs(conn)) == len(ids)   # ninguém é descartado


def test_tick_before_due_does_nothing(conn, clock):
    make_routine(conn, expr="0 7 * * *")
    res = routines.tick()
    assert res["fired"] == [] and runs(conn) == []


# ------------------------------------------------------------------ despachar_tarefas pelo tick

def test_tick_dispatches_ready_task_with_grant(conn, clock, repos):
    make_grant(conn)
    tid = add_task(conn)
    rid = make_routine(conn)
    make_due(conn, rid)
    res = routines.tick()
    assert len(res["fired"]) == 1
    (row, payload), = jobs(conn, tid)
    assert row["state"] == "approved" and row["approved_by"] == "permissão:codex"
    assert row["requested_by"] == "rotina:despachar"
    run = runs(conn, rid)[0]
    assert row["routine_run_id"] == run["id"]
    assert run["state"] == "concluido" and run["decision"] == "passou" and run["attempt"] == 1
    kinds = [e["kind"] for e in evs(conn, routine_id=rid)]
    for k in ("routine.due", "gate.passed", "job.created", "run.succeeded"):
        assert k in kinds, kinds
    assert json.loads(run["result_json"])["created"][0]["job_id"] == row["id"]


def test_next_due_advances_after_fire(conn, clock, repos):
    rid = make_routine(conn, expr="*/10 * * * *")
    make_due(conn, rid)
    routines.tick()
    nxt = datetime.fromisoformat(routine(conn, rid)["next_due_at"].replace("Z", "+00:00"))
    assert nxt > clock() and nxt <= clock() + timedelta(minutes=11)


def test_downtime_fires_once_then_jumps_forward(conn, clock, repos):
    rid = make_routine(conn, expr="* * * * *")
    make_due(conn, rid, clock() - timedelta(hours=3))     # 3 h parado: 180 disparos perdidos
    routines.tick()
    routines.tick()
    assert len(runs(conn, rid)) == 1
    nxt = datetime.fromisoformat(routine(conn, rid)["next_due_at"].replace("Z", "+00:00"))
    assert nxt > clock()


def test_interval_trigger(conn, clock, repos):
    rid = make_routine(conn, trigger="intervalo", expr="15")
    first = datetime.fromisoformat(routine(conn, rid)["next_due_at"].replace("Z", "+00:00"))
    assert timedelta(minutes=15) <= first - clock() < timedelta(minutes=16)
    clock.set(first + timedelta(seconds=1))
    routines.tick()
    nxt = datetime.fromisoformat(routine(conn, rid)["next_due_at"].replace("Z", "+00:00"))
    assert timedelta(minutes=14) < nxt - clock() <= timedelta(minutes=16)
    assert len(runs(conn, rid)) == 1


def test_disabled_routine_does_not_fire(conn, clock, repos):
    rid = make_routine(conn, enabled=False)
    make_due(conn, rid)
    routines.tick()
    assert runs(conn, rid) == []


# ------------------------------------------------------------------ regras do portão

def _fire(conn, rid):
    make_due(conn, rid)
    routines.tick()
    return runs(conn, rid)[-1]


def test_window_inside_passes(conn, clock, repos):
    rid = make_routine(conn)
    set_rule(conn, rid, "janela", {"inicio": "08:00", "fim": "18:00", "dias": ["seg", "ter", "qua", "qui", "sex"],
                                   "fuso": "America/Sao_Paulo"})
    assert _fire(conn, rid)["decision"] == "passou"


def test_window_outside_skips_with_reason(conn, clock, repos):
    rid = make_routine(conn)
    set_rule(conn, rid, "janela", {"inicio": "22:00", "fim": "23:00", "dias": None, "fuso": "America/Sao_Paulo"})
    run = _fire(conn, rid)
    assert run["state"] == "pulado" and run["decision"] == "pulou"
    ev = evs(conn, "gate.skipped", rid)[-1]
    assert "janela" in ev["message"] and "22:00" in ev["message"]


def test_window_respects_timezone(conn, clock, repos):
    rid = make_routine(conn)
    # 13:00 UTC: dentro de 12-14 UTC, fora de 12-14 em São Paulo (10:00 local)
    set_rule(conn, rid, "janela", {"inicio": "12:00", "fim": "14:00", "dias": None, "fuso": "UTC"})
    assert _fire(conn, rid)["decision"] == "passou"
    set_rule(conn, rid, "janela", {"inicio": "12:00", "fim": "14:00", "dias": None, "fuso": "America/Sao_Paulo"})
    clock.advance(minutes=2)
    assert _fire(conn, rid)["decision"] == "pulou"


def test_window_overnight_and_weekday(conn, clock, repos):
    rid = make_routine(conn)
    # domingo 22:00 até segunda 06:00 (local); segunda 02:00 local está dentro (janela começou no domingo)
    set_rule(conn, rid, "janela", {"inicio": "22:00", "fim": "06:00", "dias": ["dom"], "fuso": "America/Sao_Paulo"})
    clock.set(datetime(2026, 12, 7, 5, 0, tzinfo=UTC))          # segunda 02:00 em São Paulo
    assert _fire(conn, rid)["decision"] == "passou"
    clock.set(datetime(2026, 12, 8, 5, 0, tzinfo=UTC))          # terça 02:00: janela da segunda, fora de "dom"
    assert _fire(conn, rid)["decision"] == "pulou"


def test_daily_limit(conn, clock, repos):
    rid = make_routine(conn)
    set_rule(conn, rid, "limite_dia", {"max": 2})
    decisions = []
    for _ in range(3):
        decisions.append(_fire(conn, rid)["decision"])
        clock.advance(minutes=1)
    assert decisions == ["passou", "passou", "pulou"]
    assert "limite do dia" in evs(conn, "gate.skipped", rid)[-1]["message"]


def test_daily_limit_null_is_unlimited(conn, clock, repos):
    rid = make_routine(conn)
    set_rule(conn, rid, "limite_dia", {"max": None})
    for _ in range(5):
        assert _fire(conn, rid)["decision"] == "passou"
        clock.advance(minutes=1)


def test_daily_limit_resets_next_local_day(conn, clock, repos):
    rid = make_routine(conn, tz="America/Sao_Paulo")
    set_rule(conn, rid, "limite_dia", {"max": 1})
    clock.set(datetime(2026, 12, 8, 2, 30, tzinfo=UTC))          # 23:30 do dia 7 em São Paulo
    assert _fire(conn, rid)["decision"] == "passou"
    clock.set(datetime(2026, 12, 8, 2, 50, tzinfo=UTC))          # ainda dia 7 local (UTC já é dia 8)
    assert _fire(conn, rid)["decision"] == "pulou"
    clock.set(datetime(2026, 12, 8, 3, 10, tzinfo=UTC))          # 00:10 do dia 8 local
    assert _fire(conn, rid)["decision"] == "passou"


def test_one_at_a_time_while_job_open(conn, clock, repos):
    make_grant(conn)
    add_task(conn)
    rid = make_routine(conn)
    set_rule(conn, rid, "uma_por_vez")
    assert _fire(conn, rid)["decision"] == "passou"
    add_task(conn)
    clock.advance(minutes=1)
    assert _fire(conn, rid)["decision"] == "pulou"               # job do disparo anterior ainda aberto
    conn.execute("UPDATE jobs SET state = 'running', started_at = ? WHERE state = 'approved'", (jc.utcnow().isoformat(),))
    conn.execute("UPDATE jobs SET state = 'done', ended_at = ? WHERE state = 'running'", (jc.utcnow().isoformat(),))
    conn.commit()
    clock.advance(minutes=1)
    assert _fire(conn, rid)["decision"] == "passou"


def test_approval_always_human_creates_requested(conn, clock, repos):
    make_grant(conn)
    tid = add_task(conn)
    rid = make_routine(conn)
    set_rule(conn, rid, "aprovacao", {"modo": "sempre_humana"})
    run = _fire(conn, rid)
    assert run["decision"] == "fila"
    (row, _), = jobs(conn, tid)
    assert row["state"] == "requested" and row["approved_by"] is None
    assert evs(conn, "gate.queued", rid)


def test_approval_by_permission_is_default(conn, clock, repos):
    make_grant(conn)
    tid = add_task(conn)
    rid = make_routine(conn)
    set_rule(conn, rid, "aprovacao", {"modo": "automatica_por_permissao"})
    _fire(conn, rid)
    assert jobs(conn, tid)[0][0]["state"] == "approved"


def test_only_notify_creates_no_job(conn, clock, repos):
    make_grant(conn)
    add_task(conn)
    rid = make_routine(conn)
    set_rule(conn, rid, "so_avisar")
    run = _fire(conn, rid)
    assert run["state"] == "so_aviso" and jobs(conn) == []
    assert evs(conn, "routine.notice", rid) and evs(conn, "gate.skipped", rid)


def test_resources_rule_skips_with_reason(conn, clock, repos, monkeypatch):
    monkeypatch.setattr(gate, "read_resources", lambda: {"load_per_cpu": 3.5, "mem_free_mb": 4000,
                                                         "disk_free_pct": 50.0})
    rid = make_routine(conn)
    set_rule(conn, rid, "recursos", {"carga_max": 2.0, "memoria_livre_min_mb": None, "disco_livre_min_pct": None})
    run = _fire(conn, rid)
    assert run["decision"] == "pulou"
    assert "carga" in evs(conn, "gate.skipped", rid)[-1]["message"]


def test_resources_rule_passes_under_limits(conn, clock, repos, monkeypatch):
    monkeypatch.setattr(gate, "read_resources", lambda: {"load_per_cpu": 0.5, "mem_free_mb": 4000,
                                                         "disk_free_pct": 50.0})
    rid = make_routine(conn)
    set_rule(conn, rid, "recursos", {"carga_max": 2.0, "memoria_livre_min_mb": 512, "disco_livre_min_pct": 10})
    assert _fire(conn, rid)["decision"] == "passou"


def test_sensitive_block_rule_beats_allow_sensitive(conn, clock, repos):
    make_grant(conn, allow_sensitive=1)
    add_task(conn, title="Revisão de segurança")
    rid = make_routine(conn)
    set_rule(conn, rid, "sensivel", {"modo": "bloquear"})
    _fire(conn, rid)
    assert jobs(conn) == []


def test_sensitive_ask_rule_queues_for_hil(conn, clock, repos):
    make_grant(conn)
    tid = add_task(conn, title="Rotacionar token")
    rid = make_routine(conn)
    set_rule(conn, rid, "sensivel", {"modo": "pedir_aprovacao"})
    _fire(conn, rid)
    (row, _), = jobs(conn, tid)
    assert row["state"] == "requested"


def test_global_rule_applies_and_routine_rule_overrides(conn, clock, repos):
    a = make_routine(conn, name="ra")
    b = make_routine(conn, name="rb")
    set_rule(conn, None, "janela", {"inicio": "22:00", "fim": "23:00", "dias": None, "fuso": "UTC"})
    set_rule(conn, b, "janela", {"inicio": "00:00", "fim": "23:59", "dias": None, "fuso": "UTC"})
    assert _fire(conn, a)["decision"] == "pulou"
    assert _fire(conn, b)["decision"] == "passou"


def test_disabled_rule_is_ignored(conn, clock, repos):
    rid = make_routine(conn)
    set_rule(conn, rid, "janela", {"inicio": "22:00", "fim": "23:00", "dias": None, "fuso": "UTC"}, enabled=False)
    assert _fire(conn, rid)["decision"] == "passou"


# ------------------------------------------------------------------ falhas, tentativas e pausa

def test_transient_failure_schedules_retries_1_5_30(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY)
    calls = []

    def boom(*a, **kw):
        calls.append(1)
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(routines.ACTIONS["despachar_tarefas"], "run", boom)
    make_due(conn, rid)
    routines.tick()
    waits = []
    for _ in range(3):
        pend = conn.execute("SELECT * FROM routine_runs WHERE routine_id = ? AND state = 'pendente'", (rid,)).fetchone()
        assert pend is not None
        nb = datetime.fromisoformat(pend["not_before"].replace("Z", "+00:00"))
        waits.append(round((nb - clock()).total_seconds() / 60))
        clock.set(nb + timedelta(seconds=1))
        routines.tick()
    assert waits == [1, 5, 30]
    assert len(calls) == 4                                   # 1 + 3 novas tentativas
    assert len(evs(conn, "run.retry_scheduled", rid)) == 3
    assert [r["attempt"] for r in runs(conn, rid)] == [1, 2, 3, 4]
    assert runs(conn, rid)[-1]["state"] == "falhou"


def test_retries_count_in_daily_limit(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY)
    set_rule(conn, rid, "limite_dia", {"max": 2})

    def boom(*a, **kw):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(routines.ACTIONS["despachar_tarefas"], "run", boom)
    make_due(conn, rid)
    routines.tick()
    clock.advance(minutes=2)
    routines.tick()                                        # 2ª tentativa: conta
    clock.advance(minutes=6)
    routines.tick()                                        # 3ª: barrada pelo limite
    states = [(r["attempt"], r["decision"]) for r in runs(conn, rid)]
    assert states[:3] == [(1, "passou"), (2, "passou"), (3, "pulou")]


def test_per_routine_retries_zero_means_no_retry(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY, max_retries=0)

    def boom(*a, **kw):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(routines.ACTIONS["despachar_tarefas"], "run", boom)
    make_due(conn, rid)
    routines.tick()
    assert [r["state"] for r in runs(conn, rid)] == ["falhou"]
    assert evs(conn, "run.retry_scheduled", rid) == []


def test_permanent_failure_does_not_retry(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY)

    def boom(*a, **kw):
        raise ValueError("erro de lógica")

    monkeypatch.setattr(routines.ACTIONS["despachar_tarefas"], "run", boom)
    make_due(conn, rid)
    routines.tick()
    r = runs(conn, rid)
    assert [x["state"] for x in r] == ["falhou"] and r[0]["failure_kind"] == "permanente"


def test_pause_after_failures_and_resume_resets(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY, max_retries=0)
    set_rule(conn, rid, "pausa_por_falha", {"falhas": 2})

    def boom(*a, **kw):
        raise ValueError("x")

    monkeypatch.setattr(routines.ACTIONS["despachar_tarefas"], "run", boom)
    for _ in range(2):
        make_due(conn, rid)
        routines.tick()
        clock.advance(minutes=1)
    r = routine(conn, rid)
    assert r["paused_at"] is not None and r["paused_by"] == "portão"
    assert evs(conn, "routine.paused", rid)
    make_due(conn, rid)
    routines.tick()
    assert len(runs(conn, rid)) == 2                        # pausada não dispara
    routines.resume(conn, rid, actor="hil")
    r = routine(conn, rid)
    assert r["paused_at"] is None and r["fail_streak"] == 0


def test_success_resets_fail_streak(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY, max_retries=0)
    conn.execute("UPDATE routines SET fail_streak = 2 WHERE id = ?", (rid,))
    conn.commit()
    make_due(conn, rid)
    routines.tick()
    assert routine(conn, rid)["fail_streak"] == 0


def test_default_pause_after_three_failures(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY, max_retries=0)

    def boom(*a, **kw):
        raise ValueError("x")

    monkeypatch.setattr(routines.ACTIONS["despachar_tarefas"], "run", boom)
    for _ in range(3):
        make_due(conn, rid)
        routines.tick()
        clock.advance(minutes=1)
    assert routine(conn, rid)["paused_at"] is not None


# ------------------------------------------------------------------ eventos e configuração

def test_event_detail_is_json_and_portuguese_message(conn, clock, repos):
    rid = make_routine(conn)
    make_due(conn, rid)
    routines.tick()
    ev = evs(conn, "gate.passed", rid)[0]
    assert ev["severity"] == "info" and ev["message"].startswith("portão")
    json.loads(ev["detail_json"])


def test_settings_defaults_and_override(conn):
    s = routines.get_settings(conn)
    assert s == {"max_agent_jobs": 5, "max_script_jobs": 2, "heartbeat_timeout_min": 30, "max_retries": 3,
                 "retry_delays_min": [1, 5, 30], "max_fires_per_tick": 10}
    routines.set_settings(conn, {**s, "max_agent_jobs": 2}, actor="hil")
    assert routines.get_settings(conn)["max_agent_jobs"] == 2


def test_tick_fire_cap_leaves_rest_for_next_tick(conn, clock, repos):
    s = routines.get_settings(conn)
    routines.set_settings(conn, {**s, "max_fires_per_tick": 2}, actor="hil")
    ids = [make_routine(conn, name=f"r{i}") for i in range(5)]
    for i in ids:
        make_due(conn, i)
    assert len(routines.tick()["fired"]) == 2
    assert len(routines.tick()["fired"]) == 2
    assert len(routines.tick()["fired"]) == 1


def test_cli_tick_prints_json(conn, clock, repos, capsys):
    assert routines.main(["--tick"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "fired" in out and "elapsed_ms" in out


def test_tick_is_fast(conn, clock, repos):
    make_grant(conn)
    for _ in range(5):
        add_task(conn)
    for i in range(10):
        make_due(conn, make_routine(conn, name=f"r{i}"))
    res = routines.tick()
    assert res["elapsed_ms"] < 1000


# ------------------------------------------------------------------ rotas

@pytest.fixture
def hil(client, conn, local_mode):  # noqa: F811
    add_user(conn)
    return session_headers(client)


GOOD = {"name": "despachar-tarefas", "description": "pega tarefas prontas", "owner": "servidor",
        "trigger": {"kind": "cron", "expr": "*/10 * * * *", "timezone": "America/Sao_Paulo"},
        "action": {"kind": "despachar_tarefas", "params": {"max_jobs": 5}}}


def test_api_create_read_update_pause_resume_delete(client, conn, hil):
    r = client.post("/api/routines", json=GOOD, headers=hil)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert r.json()["next_due_at"] and r.json()["trigger"]["expr"] == "*/10 * * * *"
    assert client.get("/api/routines").json()["routines"][0]["name"] == "despachar-tarefas"
    assert client.get(f"/api/routines/{rid}").json()["action"]["params"] == {"max_jobs": 5}
    r = client.patch(f"/api/routines/{rid}", json={"trigger": {"kind": "cron", "expr": "0 7 * * *",
                                                              "timezone": "America/Sao_Paulo"}}, headers=hil)
    assert r.status_code == 200, r.text
    assert r.json()["trigger"]["expr"] == "0 7 * * *"
    assert client.post(f"/api/routines/{rid}/pause", headers=hil).json()["paused_at"]
    r = client.post(f"/api/routines/{rid}/resume", headers=hil)
    assert r.status_code == 200 and r.json()["paused_at"] is None
    assert client.delete(f"/api/routines/{rid}", headers=hil).status_code == 200
    assert client.get(f"/api/routines/{rid}").status_code == 404
    kinds = [e["kind"] for e in client.get("/api/pipeline-events").json()["events"]]
    for k in ("routine.created", "routine.updated", "routine.paused", "routine.resumed", "routine.deleted"):
        assert k in kinds


def test_api_name_free_again_after_delete(client, conn, hil):
    rid = client.post("/api/routines", json=GOOD, headers=hil).json()["id"]
    client.delete(f"/api/routines/{rid}", headers=hil)
    assert client.post("/api/routines", json=GOOD, headers=hil).status_code == 201


def test_api_rules_upsert_list_delete(client, conn, hil):
    rid = client.post("/api/routines", json=GOOD, headers=hil).json()["id"]
    body = {"routine_id": rid, "kind": "limite_dia", "params": {"max": 3}, "enabled": True}
    r = client.put("/api/gate-rules", json=body, headers=hil)
    assert r.status_code == 200, r.text
    r = client.put("/api/gate-rules", json={**body, "params": {"max": 4}}, headers=hil)
    assert r.json()["params"] == {"max": 4}
    rules = client.get(f"/api/gate-rules?routine_id={rid}").json()["rules"]
    assert len(rules) == 1 and rules[0]["params"] == {"max": 4}
    glob = client.put("/api/gate-rules", json={"routine_id": None, "kind": "janela", "enabled": True,
                                                "params": {"inicio": "08:00", "fim": "20:00", "dias": None,
                                                           "fuso": "America/Sao_Paulo"}}, headers=hil)
    assert glob.status_code == 200, glob.text
    assert client.delete(f"/api/gate-rules/{rules[0]['id']}", headers=hil).status_code == 200
    assert client.get(f"/api/gate-rules?routine_id={rid}").json()["rules"] == []


def test_api_runs_and_events_readable_anonymously(client, conn, clock, repos):
    rid = make_routine(conn)
    make_due(conn, rid)
    routines.tick()
    r = client.get(f"/api/routines/{rid}/runs")
    assert r.status_code == 200 and r.json()["runs"][0]["state"] == "concluido"
    ev = client.get(f"/api/pipeline-events?routine_id={rid}").json()["events"]
    assert ev and all("detail" in e for e in ev)
    assert client.get("/api/routines/catalog").json()["actions"]["despachar_tarefas"]["implemented"] is True


def test_api_settings(client, conn, hil):
    s = client.get("/api/routines/settings").json()
    assert s["max_agent_jobs"] == 5
    r = client.put("/api/routines/settings", json={**s, "max_script_jobs": 3}, headers=hil)
    assert r.status_code == 200, r.text
    assert client.get("/api/routines/settings").json()["max_script_jobs"] == 3


# ------------------------------------------------------------------ migração das tabelas antigas

def test_old_empty_tables_are_dropped(tmp_path):
    from server.db import connect, migrate

    path = str(tmp_path / "old.db")
    c = connect(path)
    c.executescript("""
        CREATE TABLE schedules (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE alerts (id INTEGER PRIMARY KEY, schedule_id INTEGER REFERENCES schedules(id), task_name TEXT);
        CREATE INDEX idx_alerts_visible ON alerts(task_name);
    """)
    c.close()
    migrate(path)
    c = connect(path)
    names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    c.close()
    assert "schedules" not in names
    assert {"routines", "routine_runs", "pipeline_events", "gate_rules", "routine_settings"} <= names
    c = connect(path)
    cols = {r[1] for r in c.execute("PRAGMA table_info(alerts)")}
    c.close()
    assert "schedule_id" not in cols and "fingerprint" in cols      # a antiga saiu; a da fase 2 entrou


def test_old_tables_with_rows_are_kept(tmp_path):
    from server.db import connect, migrate

    path = str(tmp_path / "old.db")
    c = connect(path)
    c.executescript("""
        CREATE TABLE schedules (id INTEGER PRIMARY KEY, name TEXT);
        INSERT INTO schedules (name) VALUES ('x');
        CREATE TABLE alerts (id INTEGER PRIMARY KEY, schedule_id INTEGER REFERENCES schedules(id), task_name TEXT);
    """)
    c.close()
    migrate(path)
    c = connect(path)
    names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    c.close()
    assert "schedules" in names                    # tem dado: não apaga sozinho


def test_manual_run_uses_tick_gate_without_changing_schedule(client, conn, clock, hil, monkeypatch, tmp_path):
    script = tmp_path / "weekly.sh"
    script.write_text("#!/bin/sh\nexit 0\n")
    script.chmod(0o755)
    config = tmp_path / "targets.json"
    config.write_text(json.dumps({"script": {"weekly": str(script)}}))
    monkeypatch.setenv("COCKPIT_JOB_TARGETS_FILE", str(config))
    rid = make_routine(conn, expr="0 0 1 1 *", action="script_zcron", params={"script": "weekly"})
    set_rule(conn, rid, "aprovacao", {"modo": "sempre_humana"})
    set_rule(conn, rid, "limite_dia", {"max": 1})
    before = routine(conn, rid)
    endpoint = f"/api/routines/{rid}/run-now"

    assert client.post(endpoint, json={"script": "outro"}, headers=hil).status_code == 422
    response = client.post(endpoint, headers=hil)
    assert response.status_code == 202
    run_id = response.json()["id"]
    assert response.json()["state"] == "pendente"
    assert client.post(endpoint, headers=hil).json()["id"] == run_id
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
    routines.tick()
    first = runs(conn, rid)[0]
    assert first["id"] == run_id and first["decision"] == "fila"
    job = conn.execute("SELECT kind, state, routine_run_id FROM jobs WHERE id = ?", (first["job_id"],)).fetchone()
    assert tuple(job) == ("script", "requested", run_id)
    assert runner.run_once(kinds=["script"]) == []
    assert client.post(f"/api/jobs/{first['job_id']}/approve", headers=hil).status_code == 200
    assert runner.run_once(kinds=["script"])[0]["state"] == "done"
    routines.tick()
    assert runs(conn, rid)[0]["state"] == "concluido"
    clock.advance(seconds=5)
    assert client.post(endpoint, headers=hil).status_code == 202
    routines.tick()
    assert runs(conn, rid)[-1]["decision"] == "pulou"
    after = routine(conn, rid)
    assert (after["next_due_at"], after["last_due_at"]) == (before["next_due_at"], before["last_due_at"])


def test_manual_run_requires_active_routine_and_keeps_pause(client, conn, clock, hil):
    rid = make_routine(conn, enabled=False)
    endpoint = f"/api/routines/{rid}"
    assert client.post(f"{endpoint}/run-now", headers=hil).status_code == 409
    assert client.patch(endpoint, json={"enabled": True}, headers=hil).json()["enabled"]
    assert client.post(f"{endpoint}/pause", headers=hil).json()["paused_at"]
    disabled = client.patch(endpoint, json={"enabled": False}, headers=hil).json()
    assert not disabled["enabled"] and disabled["paused_at"]
    assert client.post(f"{endpoint}/run-now", headers=hil).status_code == 409
    assert not runs(conn, rid)
    assert client.patch(endpoint, json={"enabled": True}, headers=hil).json()["paused_at"]
    assert client.post(f"{endpoint}/resume", headers=hil).json()["paused_at"] is None
    assert client.post(f"{endpoint}/run-now", headers=hil).status_code == 202
    assert client.patch(endpoint, json={"enabled": False}, headers=hil).status_code == 200
    routines.tick()
    assert runs(conn, rid)[0]["state"] == "cancelado"
