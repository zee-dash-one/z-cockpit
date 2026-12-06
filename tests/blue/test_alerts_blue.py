"""Azuis do plano 09, fase 2: alertas por transição, dedupe, reaviso, detectores, entrega, resumo e rotas."""

from __future__ import annotations

import json
import sqlite3
from datetime import timedelta

import pytest

from server import alert_detectors, alerts, notify, routines
from server import jobs_core as jc
from server.collectors import iso
from tests.alertkit import (REF, FakeTransport, FakeVault, add_channel, all_alerts, collector_ok,  # noqa: F401
                            deliveries, raise_alert, set_settings)
from tests.authkit import add_user, local_mode, session_headers  # noqa: F401
from tests.routinekit import clock, evs, make_due, make_routine, repos, routine, runs, set_rule  # noqa: F401
from tests.taskcronkit import add_task

YEARLY = "0 0 1 1 *"


def _fail_action(monkeypatch, exc=ValueError("erro de lógica")):
    def boom(*a, **kw):
        raise exc
    monkeypatch.setattr(routines.ACTIONS["despachar_tarefas"], "run", boom)


def _fire(conn, rid):
    make_due(conn, rid)
    res = routines.tick()
    assert "error" not in res.get("alerts", {}), res
    assert not res["alerts"].get("errors"), res
    return res


# ------------------------------------------------------------------ tabelas e migração

def test_sininho_exists_and_tables_created(conn):
    row = conn.execute("SELECT * FROM channels WHERE id = 1").fetchone()
    assert row["kind"] == "sininho" and row["enabled"] == 1
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"alerts", "channels", "deliveries", "notify_rules", "alert_settings", "engine_state"} <= names


def test_migrate_is_idempotent(conn):
    from server.db import migrate

    migrate()
    migrate()
    assert conn.execute("SELECT COUNT(*) FROM channels WHERE kind = 'sininho'").fetchone()[0] == 1


def _old_schema_db(path):
    """Banco no formato da fase 1 (CHECK de ação sem resumo_diario), com rotina e disparo."""
    from server.db import SCHEMA_PATH, connect

    text = SCHEMA_PATH.read_text(encoding="utf-8").replace("'despachar_tarefas', 'resumo_diario', ",
                                                            "'despachar_tarefas', ")
    c = connect(path)
    c.executescript(text)
    c.execute("INSERT INTO routines (id, name, trigger_kind, trigger_expr, action_kind, created_by, created_at, "
              "updated_at) VALUES (7, 'antiga', 'cron', '0 7 * * *', 'despachar_tarefas', 'hil', 'x', 'x')")
    c.execute("INSERT INTO routine_runs (routine_id, scheduled_for, state, created_at) VALUES (7, 'x', 'pulado', 'x')")
    c.execute("INSERT INTO gate_rules (routine_id, kind, created_by, created_at, updated_at) VALUES "
              "(7, 'uma_por_vez', 'hil', 'x', 'x')")
    c.commit()
    c.close()


def test_migration_rebuilds_routines_check_keeping_ids(tmp_path):
    from server.db import connect, migrate

    path = str(tmp_path / "fase1.db")
    _old_schema_db(path)
    migrate(path)
    migrate(path)
    c = connect(path)
    assert c.execute("SELECT name FROM routines WHERE id = 7").fetchone()[0] == "antiga"
    assert c.execute("SELECT COUNT(*) FROM routine_runs WHERE routine_id = 7").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM gate_rules WHERE routine_id = 7").fetchone()[0] == 1
    c.execute("INSERT INTO routines (name, trigger_kind, trigger_expr, action_kind, created_by, created_at, "
              "updated_at) VALUES ('resumo', 'cron', '0 7 * * *', 'resumo_diario', 'hil', 'x', 'x')")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO routines (name, trigger_kind, trigger_expr, action_kind, created_by, created_at, "
                  "updated_at) VALUES ('mal', 'cron', '0 7 * * *', 'shell', 'hil', 'x', 'x')")
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    c.close()


def test_legacy_alerts_with_rows_are_renamed(tmp_path):
    from server.db import connect, migrate

    path = str(tmp_path / "old.db")
    c = connect(path)
    c.executescript("""
        CREATE TABLE schedules (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE alerts (id INTEGER PRIMARY KEY, schedule_id INTEGER REFERENCES schedules(id), task_name TEXT);
        CREATE INDEX idx_alerts_visible ON alerts(task_name);
        INSERT INTO alerts (task_name) VALUES ('x');
    """)
    c.close()
    migrate(path)
    c = connect(path)
    assert c.execute("SELECT task_name FROM alerts_legacy_v1").fetchone()[0] == "x"
    assert "fingerprint" in {r[1] for r in c.execute("PRAGMA table_info(alerts)")}
    c.close()


# ------------------------------------------------------------------ transição, dedupe e resolução

def test_final_failure_opens_alert_with_sininho_delivery(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY, max_retries=0)
    _fail_action(monkeypatch)
    _fire(conn, rid)
    a = all_alerts(conn, "rotina.falhou")
    assert len(a) == 1 and a[0]["state"] == "aberto" and a[0]["severity"] == "aviso" and a[0]["routine_id"] == rid
    d = deliveries(conn, a[0]["id"])
    assert [(x["channel_id"], x["state"]) for x in d] == [(1, "enviada")]
    assert evs(conn, "alert.raised")


def test_dedupe_counts_and_success_resolves_then_new_row(conn, clock, repos, monkeypatch):
    original = routines.ACTIONS["despachar_tarefas"].run
    rid = make_routine(conn, expr=YEARLY, max_retries=0)
    set_rule(conn, rid, "pausa_por_falha", {"falhas": None})
    _fail_action(monkeypatch)
    _fire(conn, rid)
    clock.advance(minutes=1)
    _fire(conn, rid)
    a = all_alerts(conn, "rotina.falhou")
    assert len(a) == 1 and a[0]["count"] == 2
    assert len(deliveries(conn)) == 1                                   # uma entrega por alerta e canal
    monkeypatch.setattr(routines.ACTIONS["despachar_tarefas"], "run", original)   # nunca undo(): desfaria o COCKPIT_DB
    clock.advance(minutes=1)
    _fire(conn, rid)                                                    # sucesso
    assert all_alerts(conn, "rotina.falhou")[0]["state"] == "resolvido"
    _fail_action(monkeypatch)
    clock.advance(minutes=1)
    _fire(conn, rid)
    a = all_alerts(conn, "rotina.falhou")
    assert [x["state"] for x in a] == ["resolvido", "aberto"]          # nova transição = nova linha


def test_transient_failure_with_retry_does_not_alert_until_final(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY, max_retries=1, retry_delays_min=[1])
    _fail_action(monkeypatch, sqlite3.OperationalError("database is locked"))
    _fire(conn, rid)
    assert all_alerts(conn, "rotina.falhou") == []
    clock.advance(minutes=2)
    _fire(conn, rid)
    assert len(all_alerts(conn, "rotina.falhou")) == 1


def test_routine_paused_by_gate_alerts_and_resume_resolves(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY, max_retries=0)
    set_rule(conn, rid, "pausa_por_falha", {"falhas": 1})
    _fail_action(monkeypatch)
    _fire(conn, rid)
    p = all_alerts(conn, "rotina.pausada")
    assert len(p) == 1 and p[0]["state"] == "aberto"
    routines.resume(conn, rid, actor="hil")
    routines.tick()
    assert all_alerts(conn, "rotina.pausada")[0]["state"] == "resolvido"


def test_paused_by_hil_does_not_alert(conn, clock):
    rid = make_routine(conn, expr=YEARLY)
    routines.pause(conn, rid, actor="hil")
    routines.tick()
    assert all_alerts(conn, "rotina.pausada") == []


def test_severity_change_resolves_old_and_opens_new(conn, clock):
    raise_alert(conn, "backup.atrasado", "aviso", fp="backup.atrasado:x")
    raise_alert(conn, "backup.atrasado", "critico", fp="backup.atrasado:x")
    a = all_alerts(conn, "backup.atrasado")
    assert [(x["severity"], x["state"]) for x in a] == [("aviso", "resolvido"), ("critico", "aberto")]


# ------------------------------------------------------------------ reaviso

def test_aviso_reminded_after_24h_on_same_channel(conn, clock):
    a = raise_alert(conn)
    clock.advance(hours=23)
    routines.tick()
    assert deliveries(conn, a["id"])[0]["round"] == 1
    clock.advance(hours=1, seconds=1)
    routines.tick()
    d = deliveries(conn, a["id"])
    assert len(d) == 1 and d[0]["round"] == 2
    assert all_alerts(conn)[0]["reminders"] == 1 and evs(conn, "alert.reminded")


def test_critico_reminded_every_4h_on_telegram(conn, clock):
    cid = add_channel(conn)
    a = raise_alert(conn, "servico.fora", "critico", fp="servico.fora:nginx")
    tg = [d for d in deliveries(conn, a["id"]) if d["channel_id"] == cid][0]
    assert tg["state"] == "pendente"
    notify.deliver(transports={"telegram": FakeTransport()}, secret_getter=FakeVault())
    clock.advance(hours=4, seconds=1)
    routines.tick()
    tg = [d for d in deliveries(conn, a["id"]) if d["channel_id"] == cid][0]
    assert tg["state"] == "pendente" and tg["round"] == 2


def test_reminder_configurable_by_type(conn, clock):
    set_settings(conn, reaviso={"aviso": 24, "critico": 4, "por_tipo": {"rotina.falhou": None}})
    raise_alert(conn)
    clock.advance(days=3)
    routines.tick()
    assert all_alerts(conn)[0]["reminders"] == 0


def test_info_never_reminded_and_has_no_channel(conn, clock):
    a = raise_alert(conn, "rotina.falhou", "info")
    assert deliveries(conn, a["id"]) == []
    clock.advance(days=5)
    routines.tick()
    assert all_alerts(conn)[0]["reminders"] == 0


def test_acknowledged_stops_reminders(conn, clock):
    cid = add_channel(conn)
    a = raise_alert(conn, "servico.fora", "critico", fp="servico.fora:nginx")
    alerts.acknowledge(conn, a["id"], actor="hil")
    tg = [d for d in deliveries(conn, a["id"]) if d["channel_id"] == cid][0]
    assert tg["state"] == "pulada"
    clock.advance(days=2)
    routines.tick()
    assert all_alerts(conn)[0]["reminders"] == 0 and all_alerts(conn)[0]["state"] == "reconhecido"


# ------------------------------------------------------------------ detectores

def test_tick_writes_heartbeat_and_status_route(client, conn, clock):
    routines.tick()
    r = client.get("/api/routines/status").json()
    assert r["last_tick_at"] == iso(clock()) and r["tick_age_s"] == 0 and r["stalled"] is False
    assert r["limits"] == {"max_agent_jobs": 1, "max_script_jobs": 2}
    assert r["running_agent_jobs"] == 0 and r["running_script_jobs"] == 0


def test_clock_stopped_detected_by_delivery_step_and_resolved_by_tick(conn, clock):
    assert notify.deliver(transports={}, secret_getter=FakeVault())["clock"]["raised"] == 0    # nunca rodou
    routines.tick()
    clock.advance(minutes=6)
    notify.deliver(transports={}, secret_getter=FakeVault())
    a = all_alerts(conn, "relogio.parado")
    assert len(a) == 1 and a[0]["severity"] == "critico" and a[0]["state"] == "aberto"
    routines.tick()
    assert all_alerts(conn, "relogio.parado")[0]["state"] == "resolvido"


def test_job_waiting_approval_over_4h(conn, clock):
    conn.execute("INSERT INTO jobs (kind, summary, payload_json, requested_by, requested_at) VALUES "
                 "('backup', 'x', '{}', 'hil', ?)", ((clock() - timedelta(hours=5)).strftime("%Y-%m-%d %H:%M:%S"),))
    conn.commit()
    routines.tick()
    a = all_alerts(conn, "job.aprovacao_atrasada")
    assert len(a) == 1 and a[0]["job_id"]
    conn.execute("UPDATE jobs SET state = 'rejected'")
    conn.commit()
    routines.tick()
    assert all_alerts(conn, "job.aprovacao_atrasada")[0]["state"] == "resolvido"


def test_publication_prod_ok_failed_and_recovered(conn, clock, pid):
    add_channel(conn)
    conn.execute("INSERT INTO deploys (project_id, ts, ok, env, ref) VALUES (?, ?, 1, 'prod', 'v1')",
                 (pid["alpha"], iso(clock())))
    conn.commit()
    routines.tick()
    ok = all_alerts(conn, "publicacao.prod.concluida")
    assert len(ok) == 1 and ok[0]["state"] == "resolvido" and ok[0]["oneshot"] == 1
    assert {d["state"] for d in deliveries(conn, ok[0]["id"])} == {"enviada", "pendente"}     # sininho + telegram
    conn.execute("INSERT INTO deploys (project_id, ts, ok, env) VALUES (?, ?, 0, 'prod')", (pid["alpha"], iso(clock())))
    conn.commit()
    routines.tick()
    f = all_alerts(conn, "publicacao.prod.falhou")
    assert len(f) == 1 and f[0]["severity"] == "critico" and f[0]["state"] == "aberto"
    conn.execute("INSERT INTO deploys (project_id, ts, ok, env) VALUES (?, ?, 1, 'prod')", (pid["alpha"], iso(clock())))
    conn.commit()
    routines.tick()
    assert all_alerts(conn, "publicacao.prod.falhou")[0]["state"] == "resolvido"
    assert len(all_alerts(conn, "publicacao.prod.concluida")) == 2


def test_publication_homol_from_project_changes_and_no_env_ignored(conn, clock, pid):
    conn.execute("INSERT INTO project_changes (project_id, occurred_at, env, kind, what_changed, actor) VALUES "
                 "(?, ?, 'homol', 'deploy', 'subiu', 'codex')", (pid["beta"], iso(clock())))
    conn.execute("INSERT INTO deploys (project_id, ts, ok) VALUES (?, ?, 0)", (pid["beta"], iso(clock())))
    conn.commit()
    routines.tick()
    assert len(all_alerts(conn, "publicacao.homol.concluida")) == 1
    assert all_alerts(conn, "publicacao.prod.falhou") == []


def test_task_danger_three_cases_and_resolution(conn, clock):
    old = (clock() - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")
    t1 = add_task(conn, code="01", priority="alta", assigned_to=None)
    t2 = add_task(conn, code="02", status="em_andamento")
    add_task(conn, code="03", status="aberta")
    t4 = add_task(conn, code="04", depends_on=["03"])
    conn.execute("UPDATE tasks SET updated_at = ?", (old,))
    conn.execute("UPDATE tasks SET updated_at = ? WHERE id = ?", (iso(clock()), t4))
    conn.commit()
    routines.tick()
    by = {a["fingerprint"]: a for a in all_alerts(conn, "tarefa.danger")}
    assert set(by) >= {f"tarefa.danger:{t1}", f"tarefa.danger:{t2}", f"tarefa.danger:{t4}"}
    assert "dependência" in by[f"tarefa.danger:{t4}"]["summary"]
    conn.execute("UPDATE tasks SET status = 'feita', updated_at = ? WHERE id = ?", (iso(clock()), t2))
    conn.commit()
    routines.tick()
    assert alerts.get_alert(conn, by[f"tarefa.danger:{t2}"]["id"])["state"] == "resolvido"


def test_task_danger_days_configurable(conn, clock):
    t = add_task(conn, code="01", status="em_andamento")
    conn.execute("UPDATE tasks SET updated_at = ?", ((clock() - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S"),))
    conn.commit()
    routines.tick()
    assert all_alerts(conn, "tarefa.danger") == []
    set_settings(conn, tarefas={"alta_sem_responsavel_dias": 3, "em_andamento_parada_dias": 1,
                                "bloqueada_parada_dias": 7})
    routines.tick()
    assert all_alerts(conn, "tarefa.danger")[0]["fingerprint"] == f"tarefa.danger:{t}"


def test_backup_uses_user_bands(conn, clock):
    collector_ok(conn, "backups")
    conn.execute("INSERT INTO backups (service, ts, ok) VALUES ('alpha', ?, 1)", (iso(clock() - timedelta(days=5)),))
    conn.commit()
    routines.tick()
    a = all_alerts(conn, "backup.atrasado")
    assert len(a) == 1 and a[0]["severity"] == "aviso"                  # faixa padrão do usuário: 3/7 dias
    from server import thresholds as thr

    conn.execute("INSERT INTO ui_settings (key, value_json) VALUES (?, ?)",
                 (thr.KEY, json.dumps({"backup": {"warn_days": 10, "danger_days": 20}})))
    conn.commit()
    routines.tick()
    assert all_alerts(conn, "backup.atrasado")[0]["state"] == "resolvido"


def test_backup_without_fresh_collector_keeps_state(conn, clock):
    raise_alert(conn, "backup.atrasado", "aviso", fp="backup.atrasado:alpha")
    conn.execute("UPDATE alerts SET source = 'backup'")
    conn.execute("INSERT INTO backups (service, ts, ok) VALUES ('alpha', ?, 1)", (iso(clock()),))
    conn.commit()
    routines.tick()                                                      # coletor nunca rodou: sem dado
    assert all_alerts(conn, "backup.atrasado")[0]["state"] == "aberto"


def test_cert_and_service_and_docker(conn, clock, pid):
    from tests.conftest import add_link

    add_link(conn, pid["alpha"], "https://alpha.example.com")
    collector_ok(conn, "tls")
    collector_ok(conn, "infra")
    collector_ok(conn, "docker", {"total": 2, "running": 1, "down": ["web"], "mapped": 0})
    conn.execute("INSERT INTO certs (host, ts, not_after, days_left) VALUES ('alpha.example.com', ?, ?, 5)",
                 (iso(clock()), iso(clock() + timedelta(days=5, hours=1))))
    conn.execute("INSERT INTO infra_samples (ts, services_json, ok) VALUES (?, ?, 1)",
                 (iso(clock()), json.dumps({"nginx": False, "ssh": True})))
    conn.commit()
    routines.tick()
    c = all_alerts(conn, "certificado.vencendo")
    assert len(c) == 1 and c[0]["severity"] == "critico"
    s = {a["fingerprint"] for a in all_alerts(conn, "servico.fora")}
    assert s == {"servico.fora:nginx", "servico.fora:docker:web"}


def test_quota_long_windows_only_by_default(conn, clock):
    collector_ok(conn, "quotas")
    t = iso(clock())
    conn.executemany("INSERT INTO quotas (provider, window, ts, used, lim) VALUES (?, ?, ?, ?, ?)",
                     [("claude:tokens", "weekly", t, 70, 100), ("claude:tokens", "daily", t, 99, 100),
                      ("codex:tokens", "monthly", t, 91, 100), ("gemini:requests", "1m", t, 100, 100)])
    conn.commit()
    routines.tick()
    got = {(a["fingerprint"], a["severity"]) for a in all_alerts(conn, "cota.agente")}
    assert got == {("cota.agente:claude:tokens:weekly", "aviso"), ("cota.agente:codex:tokens:monthly", "critico")}


def test_openrouter_per_account_daily(conn, clock):
    collector_ok(conn, "quotas")
    set_settings(conn, quota_contas={"provedores": {"openrouter": {"unidade": "requests", "contas": [
        {"nome": "a", "limite": 1000}, {"nome": "b", "limite": 1000}]}}})
    t = iso(clock())
    conn.executemany("INSERT INTO quotas (provider, window, ts, used, lim) VALUES (?, ?, ?, ?, ?)",
                     [("openrouter-a:requests", "daily", t, 950, 999999999),
                      ("openrouter-b:requests", "daily", t, 100, 999999999),
                      ("openrouter:requests", "daily", t, 1900, 2000)])
    conn.commit()
    routines.tick()
    a = all_alerts(conn, "cota.agente")
    assert [(x["fingerprint"], x["severity"]) for x in a] == [("cota.agente:openrouter-a:requests:daily", "critico")]
    assert "conta a" in a[0]["summary"]


def test_vault_broker_down_alerts_locked_alone_does_not(conn, clock):
    collector_ok(conn, "vault", {"vault": "locked", "mirrored": 3})
    routines.tick()
    assert all_alerts(conn) == []
    collector_ok(conn, "vault", {"vault": "error", "motivo": "broker_fora"}, ok=0)
    routines.tick()
    a = all_alerts(conn, "cofre.broker_fora")
    assert len(a) == 1 and a[0]["severity"] == "critico"
    collector_ok(conn, "vault", {"vault": "open"})
    routines.tick()
    assert all_alerts(conn, "cofre.broker_fora")[0]["state"] == "resolvido"


def test_vault_locked_alerts_when_a_routine_needs_it(conn, clock, monkeypatch):
    make_routine(conn, expr=YEARLY)
    monkeypatch.setattr(routines.ACTIONS["despachar_tarefas"], "uses_vault", True)
    collector_ok(conn, "vault", {"vault": "locked"})
    routines.tick()
    assert len(all_alerts(conn, "cofre.trancado_em_uso")) == 1


def test_vault_collector_tags_broker_down(conn, clock, tmp_path):
    from server.collectors import vault

    tok = tmp_path / "tok"
    import base64
    import os
    tok.write_text(base64.b64encode(b"x" * 32).decode())
    os.chmod(tok, 0o600)
    res = vault.run(conn, now=clock(), sources={"vault_token_file": str(tok),
                                                "vault_socket": str(tmp_path / "nao-existe.sock")})
    assert res.detail == {"vault": "error", "motivo": "broker_fora"}


def test_login_burst_critical_resolved_only_by_ack(conn, clock):
    t = clock().strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.executemany("INSERT INTO login_attempts (username, ip, at) VALUES (?, ?, ?)",
                     [("hil", f"10.0.0.{i % 3}", t) for i in range(10)])
    conn.commit()
    routines.tick()
    a = all_alerts(conn, "seguranca.login_serie")
    assert len(a) == 1 and a[0]["severity"] == "critico" and "3 IP" in a[0]["summary"]
    conn.execute("DELETE FROM login_attempts")
    conn.commit()
    clock.advance(hours=1)
    routines.tick()
    assert all_alerts(conn, "seguranca.login_serie")[0]["state"] == "aberto"     # não resolve sozinho
    alerts.acknowledge(conn, a[0]["id"], actor="hil")
    assert all_alerts(conn, "seguranca.login_serie")[0]["state"] == "resolvido"


def test_detector_failure_is_isolated(conn, clock, monkeypatch):
    def broken(ctx):
        raise RuntimeError("bug")

    monkeypatch.setattr(alert_detectors.REGISTRY[1], "run", broken)
    conn.execute("INSERT INTO jobs (kind, summary, payload_json, requested_by, requested_at) VALUES "
                 "('backup', 'x', '{}', 'hil', ?)", ((clock() - timedelta(hours=5)).strftime("%Y-%m-%d %H:%M:%S"),))
    conn.commit()
    res = routines.tick()
    assert res["alerts"]["errors"] == ["rotina.pausada: RuntimeError"]
    assert len(all_alerts(conn, "job.aprovacao_atrasada")) == 1


# ------------------------------------------------------------------ entrega

def test_delivery_sends_plain_text_with_secret_from_vault(conn, clock):
    cid = add_channel(conn)
    a = raise_alert(conn, "servico.fora", "critico", fp="servico.fora:nginx", summary="serviço nginx fora do ar")
    tr, vault = FakeTransport(), FakeVault()
    out = notify.deliver(transports={"telegram": tr}, secret_getter=vault)
    assert out["sent"] == 1 and vault.refs == [REF]
    msg = tr.sent[0]
    assert msg["config"] == {"chat_id": "-100123"} and "nginx" in msg["text"] and msg["timeout"] == 10
    assert f"alerta #{a['id']}" in msg["text"]
    d = [x for x in deliveries(conn, a["id"]) if x["channel_id"] == cid][0]
    assert d["state"] == "enviada" and d["attempts"] == 1 and d["sent_at"]
    assert notify.deliver(transports={"telegram": tr}, secret_getter=vault)["sent"] == 0      # não repete


def test_ack_link_only_opens_screen(conn, clock):
    add_channel(conn)
    set_settings(conn, entrega={"max_tentativas": 3, "esperas_min": [1, 5, 30], "timeout_s": 10, "lote": 20,
                                "link_base": "https://cockpit.example/cockpit"})
    a = raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    tr = FakeTransport()
    notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())
    assert f"https://cockpit.example/cockpit/#/notificacoes?alerta={a['id']}" in tr.sent[0]["text"]
    assert "token" not in tr.sent[0]["text"].lower()


def test_failed_delivery_retries_then_gives_up(conn, clock):
    add_channel(conn)
    raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    tr = FakeTransport(notify.DeliveryError("telegram: HTTP 502"))
    notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())
    d = [x for x in deliveries(conn) if x["channel_id"] != 1][0]
    assert d["state"] == "falhou" and d["attempts"] == 1 and d["error"] == "telegram: HTTP 502" and d["next_attempt_at"]
    for wait in (1, 5):
        clock.advance(minutes=wait, seconds=1)
        notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())
    d = [x for x in deliveries(conn) if x["channel_id"] != 1][0]
    assert d["attempts"] == 3 and d["next_attempt_at"] is None
    clock.advance(hours=1)
    assert notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())["claimed"] == 0
    assert evs(conn, "delivery.failed")


def test_night_silence_defers_aviso_but_critico_passes(conn, clock):
    from datetime import datetime, timezone

    clock.set(datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc))       # 23:00 em São Paulo
    add_channel(conn)
    raise_alert(conn, "publicacao.homol.falhou", "aviso", fp="publicacao.homol.falhou:alpha")
    raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    tr = FakeTransport()
    notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())
    assert len(tr.sent) == 1 and "CRÍTICO" in tr.sent[0]["text"]
    pend = [d for d in deliveries(conn) if d["state"] == "pendente"]
    assert len(pend) == 1 and pend[0]["next_attempt_at"] == "2026-12-08T09:00:00Z"    # 06:00 local
    clock.set(datetime(2026, 12, 8, 9, 0, 1, tzinfo=timezone.utc))
    notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())
    assert len(tr.sent) == 2


def test_temporary_silence_skips_external_channels(conn, clock):
    add_channel(conn)
    set_settings(conn, silencios={"itens": [{"tipo": "servico.fora", "rotina_id": None,
                                             "ate": iso(clock() + timedelta(hours=2))}]})
    a = raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    st = {d["channel_id"]: (d["state"], d["reason"]) for d in deliveries(conn, a["id"])}
    assert st[1][0] == "enviada" and st[2] == ("pulada", "silenciado (silêncio temporário)")


def test_notify_rule_routes_by_project(conn, clock):
    mail = add_channel(conn, "email", ref="z-vault://z-cockpit/prod/SMTP_PASSWORD")
    alerts.create_rule(conn, {"project": "alpha", "channels": [mail]}, actor="hil")
    a = raise_alert(conn, "backup.atrasado", "aviso", fp="backup.atrasado:alpha", project="alpha")
    b = raise_alert(conn, "backup.atrasado", "aviso", fp="backup.atrasado:beta", project="beta")
    assert [d["channel_id"] for d in deliveries(conn, a["id"])] == [mail]
    assert [d["channel_id"] for d in deliveries(conn, b["id"])] == [1]


def test_disabled_channel_delivery_is_skipped(conn, clock):
    cid = add_channel(conn, enabled=False)
    a = raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    d = [x for x in deliveries(conn, a["id"]) if x["channel_id"] == cid][0]
    assert d["state"] == "pulada" and d["reason"] == "canal desligado"


# ------------------------------------------------------------------ resumo diário

def test_daily_summary_routine_creates_one_per_day(conn, clock):
    mail = add_channel(conn, "email", ref="z-vault://z-cockpit/prod/SMTP_PASSWORD")
    raise_alert(conn, "tarefa.danger", "aviso", fp="tarefa.danger:1", summary="tarefa alpha#01 em danger")
    rid = make_routine(conn, name="resumo", action="resumo_diario", expr="0 7 * * *", tz="America/Sao_Paulo")
    _fire(conn, rid)
    s = all_alerts(conn, "resumo.diario")
    assert len(s) == 1 and s[0]["severity"] == "info" and s[0]["state"] == "resolvido"
    assert {d["channel_id"]: d["state"] for d in deliveries(conn, s[0]["id"])} == {1: "enviada", mail: "pendente"}
    det = json.loads(s[0]["detail_json"])
    assert any("alpha#01" in ln for sec in det["secoes"] for ln in sec["linhas"])
    clock.advance(minutes=1)
    _fire(conn, rid)
    assert len(all_alerts(conn, "resumo.diario")) == 1                  # idempotente no dia
    assert runs(conn, rid)[-1]["state"] == "concluido"
    tr = FakeTransport()
    notify.deliver(transports={"email": tr}, secret_getter=FakeVault())
    assert tr.sent and tr.sent[0]["subject"] == "[z-cockpit] info Resumo diário"


def test_daily_summary_routine_via_api(client, conn, clock, local_mode):  # noqa: F811
    add_user(conn)
    h = session_headers(client)
    body = {"name": "resumo-diario", "trigger": {"kind": "cron", "expr": "0 7 * * *",
                                                 "timezone": "America/Sao_Paulo"},
            "action": {"kind": "resumo_diario", "params": {}}}
    r = client.post("/api/routines", json=body, headers=h)
    assert r.status_code == 201, r.text
    cat = client.get("/api/routines/catalog").json()["actions"]["resumo_diario"]
    assert cat["implemented"] and not cat["uses_agent"]


# ------------------------------------------------------------------ retenção

def test_retention_deletes_old_dismissed_and_events(conn, clock):
    from server import collect

    a = raise_alert(conn)
    alerts.dismiss(conn, a["id"], actor="hil")
    b = raise_alert(conn, fp="rotina.falhou:outro")
    conn.execute("UPDATE alerts SET dismissed_at = ? WHERE id = ?", (iso(clock() - timedelta(days=91)), a["id"]))
    conn.execute("INSERT INTO pipeline_events (ts, kind, message) VALUES (?, 'tick.slow', 'velho')",
                 (iso(clock() - timedelta(days=120)),))      # o trigger do banco usa o relógio real
    conn.commit()
    collect.apply_retention(conn, clock())
    assert [x["id"] for x in all_alerts(conn)] == [b["id"]]
    assert deliveries(conn, a["id"]) == []
    assert conn.execute("SELECT COUNT(*) FROM pipeline_events WHERE message = 'velho'").fetchone()[0] == 0


# ------------------------------------------------------------------ rotas

@pytest.fixture
def hil(client, conn, local_mode):  # noqa: F811
    add_user(conn)
    return session_headers(client)


def test_api_alert_list_ack_dismiss(client, conn, clock, hil):
    a = raise_alert(conn)
    r = client.get("/api/alerts?state=vivos").json()
    assert r["alerts"][0]["id"] == a["id"] and r["live_counts"] == {"aberto:aviso": 1} and "clock" in r
    assert client.get(f"/api/alerts/{a['id']}").json()["deliveries"][0]["state"] == "enviada"
    r = client.post(f"/api/alerts/{a['id']}/ack", headers=hil)
    assert r.status_code == 200 and r.json()["state"] == "reconhecido" and r.json()["acked_by"] == "hil"
    r = client.post(f"/api/alerts/{a['id']}/dismiss", headers=hil)
    assert r.status_code == 200 and r.json()["dismissed_at"]
    assert client.get("/api/alerts").json()["alerts"] == []
    assert len(client.get("/api/alerts?include_dismissed=true").json()["alerts"]) == 1
    assert client.post("/api/alerts/999/ack", headers=hil).status_code == 404


def test_api_channels_create_disabled_enable_test(client, conn, clock, hil):
    body = {"kind": "telegram", "name": "meu-telegram", "config": {"chat_id": "-100123"}, "secret_ref": REF}
    r = client.post("/api/alert-channels", json=body, headers=hil)
    assert r.status_code == 201, r.text
    ch = r.json()
    assert ch["enabled"] is False and ch["secret_ref"] == REF
    r = client.patch(f"/api/alert-channels/{ch['id']}", json={"enabled": True}, headers=hil)
    assert r.status_code == 200 and r.json()["enabled"] is True
    r = client.post(f"/api/alert-channels/{ch['id']}/test", headers=hil)
    assert r.status_code == 202 and r.json()["delivery"]["state"] == "pendente"
    tr = FakeTransport()
    assert notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())["sent"] == 1
    assert len(client.get("/api/alert-channels").json()["channels"]) == 2
    assert client.get(f"/api/alert-deliveries?channel_id={ch['id']}").json()["deliveries"][0]["state"] == "enviada"


def test_api_rules_and_settings(client, conn, clock, hil):
    r = client.post("/api/notify-rules", json={"severity": "critico", "kind": "cota.*", "channels": [1]}, headers=hil)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert client.patch(f"/api/notify-rules/{rid}", json={"enabled": False}, headers=hil).json()["enabled"] is False
    assert client.get("/api/notify-rules").json()["rules"][0]["kind"] == "cota.*"
    assert client.delete(f"/api/notify-rules/{rid}", headers=hil).status_code == 200
    r = client.put("/api/alerts/settings", json={"quota_alert_windows": {"padrao": ["monthly"], "por_provedor": {}}},
                   headers=hil)
    assert r.status_code == 200 and r.json()["effective"]["quota_alert_windows"]["padrao"] == ["monthly"]
    s = client.get("/api/alerts/settings").json()
    assert s["defaults"]["reaviso"] == {"aviso": 24, "critico": 4, "por_tipo": {}}
    assert s["defaults"]["quota_alert_windows"]["por_provedor"] == {"openrouter": ["daily"]}
    cat = client.get("/api/alerts/catalog").json()
    assert "rotina.falhou" in cat["kinds"] and cat["not_implemented"]


def test_api_routines_list_has_last_run_and_used_today(client, conn, clock, repos):
    rid = make_routine(conn, expr=YEARLY)
    make_due(conn, rid)
    routines.tick()
    r = client.get("/api/routines").json()["routines"][0]
    assert r["last_state"] == "concluido" and r["last_run_at"] and r["used_today"] == 1


def test_api_pipeline_events_severity_and_before_id(client, conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY, max_retries=0)
    _fail_action(monkeypatch)
    _fire(conn, rid)
    allev = client.get("/api/pipeline-events?limit=500").json()["events"]
    av = client.get("/api/routines/pipeline-events?severity=aviso").json()["events"]
    assert av and all(e["severity"] == "aviso" for e in av)
    page = client.get("/api/pipeline-events?limit=2").json()
    assert len(page["events"]) == 2 and page["next_before_id"] == page["events"][-1]["id"]
    nxt = client.get(f"/api/pipeline-events?limit=500&before_id={page['next_before_id']}").json()["events"]
    assert [e["id"] for e in nxt] == [e["id"] for e in allev[2:]]


def test_tick_stays_fast_with_alerts(conn, clock, repos):
    for i in range(30):
        raise_alert(conn, fp=f"rotina.falhou:{i}")
    for i in range(10):
        make_due(conn, make_routine(conn, name=f"r{i}"))
    res = routines.tick()
    assert res["elapsed_ms"] < 1000 and "error" not in res["alerts"]


def test_empty_tick_under_1s(conn, clock):
    res = routines.tick()
    assert res["elapsed_ms"] < 1000 and res["alerts"]["errors"] == []
