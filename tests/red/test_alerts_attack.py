"""Vermelhos do plano 09, fase 2: segredo de canal, escrita só do hil local, sem escalada, sem envio duplicado,
corridas, falha de transporte, cota por conta e texto hostil."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from datetime import timedelta

import pytest

from server import alerts, notify, routines
from server import jobs_core as jc
from server.collectors import iso
from server.db import connect
from tests.alertkit import (REF, SECRET, FakeTransport, FakeVault, add_channel, all_alerts, collector_ok,
                            deliveries, dump_db, raise_alert, set_settings)
from tests.authkit import ORIGIN, add_agent, add_user, bearer, local_mode, session_headers  # noqa: F401
from tests.routinekit import clock, make_due, make_routine, repos  # noqa: F401
from tests.taskcronkit import add_task

YEARLY = "0 0 1 1 *"


# ------------------------------------------------------------------ segredo nunca sai

def test_secret_never_in_db_events_logs_or_responses(client, conn, clock, caplog):
    caplog.set_level(logging.DEBUG)
    cid = add_channel(conn)
    a = raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    leaky = RuntimeError(f"POST https://api.telegram.org/bot{SECRET}/sendMessage falhou; token={SECRET}")
    out = notify.deliver(transports={"telegram": FakeTransport(leaky)}, secret_getter=FakeVault())
    assert out["failed"] == 1
    d = [x for x in deliveries(conn, a["id"]) if x["channel_id"] == cid][0]
    assert d["state"] == "falhou" and d["error"] == "telegram: erro inesperado (RuntimeError)"
    # erro de categoria que por acaso carregue o segredo também é limpo
    clock.advance(minutes=2)
    notify.deliver(transports={"telegram": FakeTransport(notify.DeliveryError(f"telegram: {SECRET}"))},
                   secret_getter=FakeVault())
    texts = [dump_db(conn), caplog.text]
    for url in ("/api/alerts?include_dismissed=true", f"/api/alerts/{a['id']}", "/api/alert-channels",
                "/api/alert-deliveries", "/api/notify-rules", "/api/alerts/settings", "/api/pipeline-events?limit=500",
                "/api/alerts/catalog", "/api/routines/status"):
        texts.append(client.get(url).text)
    for t in texts:
        assert SECRET not in t and "AAH-sentinela" not in t


@pytest.mark.parametrize("body", [
    {"kind": "telegram", "name": "t", "config": {"chat_id": "-1"}, "secret_ref": SECRET},
    {"kind": "telegram", "name": "tg", "config": {"chat_id": "-1", "token": SECRET}, "secret_ref": REF},
    {"kind": "telegram", "name": "tg", "config": {"chat_id": SECRET}, "secret_ref": REF},
    {"kind": "telegram", "name": "tg", "config": {"chat_id": "-1"}, "secret_ref": REF, "secret": SECRET},
    {"kind": "email", "name": "em", "config": {"para": "a@b.co", "de": "a@b.co", "smtp_host": "h.co",
                                               "smtp_porta": 465, "smtp_usuario": "u", "tls": "ssl",
                                               "smtp_senha": "hunter2hunter2"}, "secret_ref": REF},
])
def test_channel_refuses_raw_secret_and_never_echoes_it(conn, clock, body):
    with pytest.raises(alerts.AlertError) as e:
        alerts.create_channel(conn, body, actor="hil")
    assert SECRET not in json.dumps(e.value.errors) and "hunter2" not in json.dumps(e.value.errors)
    assert conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0] == 1
    assert SECRET not in dump_db(conn)


@pytest.mark.parametrize("ref", ["", "z-vault://x/prod", "z-vault://../prod/K", "z-vault://ns/staging/K",
                                 "https://evil/x", "z-vault://ns/prod/k-minusculo", "z-vault://ns/prod/K\n"])
def test_bad_secret_ref_refused(conn, clock, ref):
    with pytest.raises(alerts.AlertError):
        alerts.create_channel(conn, {"kind": "telegram", "name": "tg", "config": {"chat_id": "-1"},
                                     "secret_ref": ref}, actor="hil")


def test_external_channel_is_born_disabled_and_enabled_field_refused(conn, clock):
    with pytest.raises(alerts.AlertError):
        alerts.create_channel(conn, {"kind": "telegram", "name": "tg", "config": {"chat_id": "-1"},
                                     "secret_ref": REF, "enabled": True}, actor="hil")
    cid = alerts.create_channel(conn, {"kind": "telegram", "name": "tg", "config": {"chat_id": "-1"},
                                       "secret_ref": REF}, actor="hil")
    assert conn.execute("SELECT enabled FROM channels WHERE id = ?", (cid,)).fetchone()[0] == 0


def test_sininho_cannot_be_deleted_disabled_or_created(conn, clock):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM channels WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE channels SET enabled = 0 WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO channels (kind, name, created_by, created_at, updated_at) VALUES "
                     "('sininho', 'outro', 'x', 'x', 'x')")
    conn.rollback()
    with pytest.raises(alerts.AlertError):
        alerts.update_channel(conn, 1, {"enabled": False}, actor="hil")
    with pytest.raises(alerts.AlertError):
        alerts.create_channel(conn, {"kind": "sininho", "name": "s2", "config": {}, "secret_ref": REF}, actor="hil")


def test_vault_error_during_send_is_fixed_message(conn, clock):
    add_channel(conn)
    raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")

    def locked(ref):
        raise notify.DeliveryError("cofre trancado")

    notify.deliver(transports={"telegram": FakeTransport()}, secret_getter=locked)
    assert [d["error"] for d in deliveries(conn) if d["channel_id"] != 1] == ["cofre trancado"]


def test_real_telegram_transport_hides_token_on_error(monkeypatch):
    import urllib.error
    import urllib.request

    seen = {}

    def fake_urlopen(req, timeout):
        seen["url"], seen["data"] = req.full_url, req.data.decode()
        raise urllib.error.URLError(f"falha em {req.full_url}")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(notify.DeliveryError) as e:
        notify.TelegramTransport().send(config={"chat_id": "-1"}, secret=SECRET, subject="s",
                                        text="<b>x</b>", timeout=3)
    assert e.value.category == "telegram: falha de rede" and SECRET not in str(e.value)
    assert "parse_mode" not in seen["data"]                          # texto puro, nada interpretado


def test_real_email_transport_plain_text_no_header_injection(monkeypatch):
    import smtplib

    sent = {}

    class FakeSMTP:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, user, pw):
            sent["pw"] = pw

        def send_message(self, msg):
            sent["msg"] = msg

    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    cfg = {"para": "hil@example.com", "de": "c@example.com", "smtp_host": "smtp.example.com", "smtp_porta": 465,
           "smtp_usuario": "c@example.com", "tls": "ssl"}
    notify.EmailTransport().send(config=cfg, secret="pw", subject="[z-cockpit] x\r\nBcc: evil@x.com",
                                 text="<script>alert(1)</script>", timeout=3)
    m = sent["msg"]
    assert m.get_content_type() == "text/plain" and m["Bcc"] is None and "\n" not in m["Subject"]


# ------------------------------------------------------------------ sem escalada, sem duplicado

def test_no_escalation_channel_set_fixed_at_raise(conn, clock):
    add_channel(conn)
    a = raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    before = {d["channel_id"] for d in deliveries(conn, a["id"])}
    add_channel(conn, "email", ref="z-vault://z-cockpit/prod/SMTP_PASSWORD")   # canal novo depois
    alerts.create_rule(conn, {"severity": "critico", "channels": [1, 2, 3]}, actor="hil")
    for _ in range(12):
        clock.advance(hours=5)
        routines.tick()
        notify.deliver(transports={"telegram": FakeTransport(), "email": FakeTransport()}, secret_getter=FakeVault())
    assert {d["channel_id"] for d in deliveries(conn, a["id"])} == before == {1, 2}
    assert all_alerts(conn)[0]["severity"] == "critico"


def test_aviso_never_gets_telegram_by_reminder(conn, clock):
    add_channel(conn)
    a = raise_alert(conn, "tarefa.danger", "aviso", fp="tarefa.danger:1")
    for _ in range(5):
        clock.advance(days=1, seconds=1)
        routines.tick()
    assert [d["channel_id"] for d in deliveries(conn, a["id"])] == [1]


def test_delivery_unique_per_alert_and_channel(conn, clock):
    a = raise_alert(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO deliveries (alert_id, channel_id, created_at, updated_at) VALUES (?, 1, 'x', 'x')",
                     (a["id"],))


def test_two_delivery_workers_send_once(conn, clock):
    add_channel(conn)
    for i in range(5):
        raise_alert(conn, "servico.fora", "critico", fp=f"servico.fora:{i}")
    tr = FakeTransport()
    barrier = threading.Barrier(3)

    def go():
        barrier.wait()
        try:
            notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())
        except sqlite3.OperationalError:
            pass

    ts = [threading.Thread(target=go) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())
    assert len(tr.sent) == 5                                            # cada alerta uma vez


def test_two_ticks_racing_open_one_alert(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY, max_retries=0)

    def boom(*a, **kw):
        raise ValueError("x")

    monkeypatch.setattr(routines.ACTIONS["despachar_tarefas"], "run", boom)
    make_due(conn, rid)
    conn.execute("INSERT INTO jobs (kind, summary, payload_json, requested_by, requested_at) VALUES "
                 "('backup', 'x', '{}', 'hil', ?)", ((clock() - timedelta(hours=5)).strftime("%Y-%m-%d %H:%M:%S"),))
    conn.commit()
    barrier = threading.Barrier(4)

    def go():
        barrier.wait()
        routines.tick()

    ts = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    routines.tick()
    assert len(all_alerts(conn, "rotina.falhou")) == 1
    assert len(all_alerts(conn, "job.aprovacao_atrasada")) == 1
    assert conn.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0] == 2


def test_live_alert_unique_per_fingerprint_in_db(conn, clock):
    raise_alert(conn, fp="x:1")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO alerts (fingerprint, source, kind, severity, summary, first_at, last_at) VALUES "
                     "('x:1', 't', 'rotina.falhou', 'aviso', 's', 'x', 'x')")


def test_engine_does_not_feed_on_its_own_events(conn, clock, repos, monkeypatch):
    rid = make_routine(conn, expr=YEARLY, max_retries=0)
    monkeypatch.setattr(routines.ACTIONS["despachar_tarefas"], "run", lambda *a, **k: (_ for _ in ()).throw(
        ValueError("x")))
    make_due(conn, rid)
    routines.tick()
    n_alerts = len(all_alerts(conn))
    for _ in range(5):
        clock.advance(minutes=1)
        routines.tick()
    assert len(all_alerts(conn)) == n_alerts == 1


# ------------------------------------------------------------------ reconhecido, desligado, falha de transporte

def test_acknowledged_alert_uses_no_other_channel(conn, clock):
    add_channel(conn)
    a = raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    alerts.acknowledge(conn, a["id"], actor="hil")
    tr = FakeTransport()
    notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())
    assert tr.sent == []


def test_disabling_channel_skips_pending_and_never_sends(conn, clock):
    cid = add_channel(conn)
    raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    alerts.update_channel(conn, cid, {"enabled": False}, actor="hil")
    tr, vault = FakeTransport(), FakeVault()
    notify.deliver(transports={"telegram": tr}, secret_getter=vault)
    assert tr.sent == [] and vault.refs == []                           # nem buscou o segredo


def test_transport_failure_does_not_stop_others(conn, clock):
    add_channel(conn)
    add_channel(conn, "email", ref="z-vault://z-cockpit/prod/SMTP_PASSWORD")
    alerts.create_rule(conn, {"severity": "critico", "channels": [2, 3]}, actor="hil")
    raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    mail = FakeTransport()
    out = notify.deliver(transports={"telegram": FakeTransport(TimeoutError("t")), "email": mail},
                         secret_getter=FakeVault())
    assert out["failed"] == 1 and out["sent"] == 1 and len(mail.sent) == 1


def test_delivery_budget_releases_claims(conn, clock):
    add_channel(conn)
    for i in range(3):
        raise_alert(conn, "servico.fora", "critico", fp=f"servico.fora:{i}")
    ticks = iter([0.0, 0.0, 100.0, 100.0, 100.0, 100.0])
    tr = FakeTransport()
    out = notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault(), budget_s=1,
                         clock=lambda: next(ticks))
    assert out.get("budget_exhausted") and len(tr.sent) == 1
    assert conn.execute("SELECT COUNT(*) FROM deliveries WHERE claim_id IS NOT NULL").fetchone()[0] == 0
    notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())
    assert len(tr.sent) == 3


def test_tampered_channel_config_in_db_is_not_sent(conn, clock):
    cid = add_channel(conn)
    conn.execute("UPDATE channels SET config_json = ? WHERE id = ?", (json.dumps({"chat_id": "x\nBcc: y"}), cid))
    conn.commit()
    raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    tr = FakeTransport()
    notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())
    assert tr.sent == []


# ------------------------------------------------------------------ silêncio

def test_silence_longer_than_24h_refused(conn, clock):
    with pytest.raises(alerts.AlertError):
        set_settings(conn, silencios={"itens": [{"tipo": "servico.fora", "rotina_id": None,
                                                 "ate": iso(clock() + timedelta(hours=25))}]})


def test_tampered_long_silence_in_db_is_ignored(conn, clock):
    add_channel(conn)
    conn.execute("INSERT INTO alert_settings (key, value_json, updated_by, updated_at) VALUES ('silencios', ?, 'x', "
                 "'x')", (json.dumps({"itens": [{"tipo": "servico.fora", "rotina_id": None,
                                                 "ate": iso(clock() + timedelta(days=30))}]}),))
    conn.commit()
    a = raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    assert {d["state"] for d in deliveries(conn, a["id"])} == {"enviada", "pendente"}


def test_night_silence_never_blocks_critico(conn, clock):
    from datetime import datetime, timezone

    clock.set(datetime(2026, 12, 8, 4, 0, tzinfo=timezone.utc))       # 01:00 em São Paulo
    add_channel(conn)
    raise_alert(conn, "servico.fora", "critico", fp="servico.fora:x")
    tr = FakeTransport()
    notify.deliver(transports={"telegram": tr}, secret_getter=FakeVault())
    assert len(tr.sent) == 1


# ------------------------------------------------------------------ cota

def test_quota_total_of_account_provider_never_alerts(conn, clock):
    """O total nunca alerta; unidade errada não alerta. Conta ativa fora do cadastro ENTRA (Hil, 06/12/2026): quem
    grava a linha é o coletor ninerouter, só para contas ativas, com o limite dele."""
    collector_ok(conn, "quotas")
    set_settings(conn, quota_contas={"provedores": {"openrouter": {"unidade": "requests", "contas": [
        {"nome": "a", "limite": 1000}]}}})
    t = iso(clock())
    conn.executemany("INSERT INTO quotas (provider, window, ts, used, lim) VALUES (?, ?, ?, ?, ?)",
                     [("openrouter:requests", "daily", t, 1990, 2000),
                      ("openrouter-z:requests", "daily", t, 10, 1000),           # conta fora do cadastro, abaixo da faixa
                      ("openrouter-a:tokens", "daily", t, 999, 1000)])           # unidade errada
    conn.commit()
    routines.tick()
    assert all_alerts(conn, "cota.agente") == []


def test_quota_daily_and_rate_windows_ignored_unless_configured(conn, clock):
    collector_ok(conn, "quotas")
    t = iso(clock())
    conn.executemany("INSERT INTO quotas (provider, window, ts, used, lim) VALUES (?, ?, ?, ?, ?)",
                     [("codex:tokens", "daily", t, 99, 100), ("codex:tokens", "1m", t, 100, 100),
                      ("codex:tokens", "30m", t, 100, 100)])
    conn.commit()
    routines.tick()
    assert all_alerts(conn, "cota.agente") == []
    set_settings(conn, quota_alert_windows={"padrao": ["daily"], "por_provedor": {}})
    routines.tick()
    assert [a["fingerprint"] for a in all_alerts(conn, "cota.agente")] == ["cota.agente:codex:tokens:daily"]


def test_quota_band_lives_only_in_thresholds(conn, clock):
    """Régua única: a faixa própria dos alertas (quota_faixa) saiu. Gravar recusa; linha antiga no banco é ignorada."""
    with pytest.raises(alerts.AlertError) as exc:
        set_settings(conn, quota_faixa={"aviso_pct": 10, "critico_pct": 20})
    assert exc.value.errors == [{"field": "quota_faixa", "message": "campo desconhecido"}]
    conn.execute("INSERT INTO alert_settings (key, value_json, updated_by, updated_at) VALUES "
                 "('quota_faixa', '{\"aviso_pct\": 1, \"critico_pct\": 2}', 'hil', ?)", (iso(clock()),))
    collector_ok(conn, "quotas")
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('codex:tokens', 'monthly', ?, 30, 100)",
                 (iso(clock()),))
    conn.commit()
    routines.tick()
    assert all_alerts(conn, "cota.agente") == []                        # 30% < 70 (padrão da régua do usuário)


# ------------------------------------------------------------------ texto hostil

HOSTILE = "<script>alert(1)</script>\r\nBcc: evil@x.com‮*negrito* [link](javascript:x) token=abc123"


def test_hostile_text_in_summary_is_plain_and_bounded(conn, clock, pid):
    add_channel(conn, "email", ref="z-vault://z-cockpit/prod/SMTP_PASSWORD")
    add_task(conn, code="01", title=HOSTILE, status="em_andamento")
    conn.execute("UPDATE tasks SET updated_at = ?", ((clock() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S"),))
    conn.execute("INSERT INTO project_changes (project_id, occurred_at, env, kind, what_changed, actor) VALUES "
                 "(?, ?, 'repo', 'push', ?, 'codex')", (pid["alpha"], iso(clock()), HOSTILE * 50))
    conn.commit()
    routines.tick()
    rid = make_routine(conn, name="resumo", action="resumo_diario", expr=YEARLY)
    make_due(conn, rid)
    routines.tick()
    tr = FakeTransport()
    notify.deliver(transports={"email": tr}, secret_getter=FakeVault())
    msg = tr.sent[0]
    assert "\r" not in msg["text"] and "‮" not in msg["text"] and "\r" not in msg["subject"]
    assert "\n" not in msg["subject"] and "Bcc" not in msg["subject"] and "abc123" not in msg["text"]
    assert len(msg["text"]) <= 3800
    assert max(len(ln) for ln in msg["text"].split("\n")) <= 310


def test_login_burst_acknowledged_does_not_reopen_for_same_failures(conn, clock):
    t = iso(clock())
    conn.executemany("INSERT INTO login_attempts (username, ip, at) VALUES ('x', '1.2.3.4', ?)", [(t,)] * 12)
    conn.commit()
    routines.tick()
    a = all_alerts(conn, "seguranca.login_serie")
    alerts.acknowledge(conn, a[0]["id"], actor="hil")
    clock.advance(minutes=1)
    routines.tick()
    assert len(all_alerts(conn, "seguranca.login_serie")) == 1          # a série reconhecida não reabre
    later = iso(clock() + timedelta(seconds=30))
    conn.executemany("INSERT INTO login_attempts (username, ip, at) VALUES ('x', '5.6.7.8', ?)", [(later,)] * 10)
    conn.commit()
    clock.advance(minutes=1)
    routines.tick()
    assert [x["state"] for x in all_alerts(conn, "seguranca.login_serie")] == ["resolvido", "aberto"]


def test_login_burst_summary_never_contains_attempted_username(conn, clock):
    t = iso(clock())
    conn.executemany("INSERT INTO login_attempts (username, ip, at) VALUES (?, ?, ?)",
                     [("minha-senha-secreta<script>", "1.2.3.4", t)] * 12)
    conn.commit()
    routines.tick()
    a = all_alerts(conn, "seguranca.login_serie")[0]
    assert "minha-senha" not in a["summary"] and "minha-senha" not in (a["detail_json"] or "")


# ------------------------------------------------------------------ rotas: só o hil com sessão local

def _writes(aid, cid, rid):
    ch = {"kind": "telegram", "name": "novo", "config": {"chat_id": "-1"}, "secret_ref": REF}
    return [
        ("post", f"/api/alerts/{aid}/ack", None),
        ("post", f"/api/alerts/{aid}/dismiss", None),
        ("post", f"/api/alerts/{aid}/task", None),
        ("post", "/api/alert-channels", ch),
        ("patch", f"/api/alert-channels/{cid}", {"enabled": True}),
        ("post", f"/api/alert-channels/{cid}/test", None),
        ("post", "/api/notify-rules", {"channels": [1]}),
        ("patch", f"/api/notify-rules/{rid}", {"enabled": False}),
        ("delete", f"/api/notify-rules/{rid}", None),
        ("put", "/api/alerts/settings", {"prazos": {"aprovacao_horas": 1, "relogio_parado_min": 5, "login_falhas": 10, "login_janela_min": 15}}),
    ]


def _call(client, method, url, body, headers):
    if method == "delete":
        return client.delete(url, headers=headers)
    kw = {"headers": headers}
    if body is not None:
        kw["json"] = body
    return getattr(client, method)(url, **kw)


@pytest.fixture
def seeded(conn, clock):
    a = raise_alert(conn)
    cid = add_channel(conn, enabled=False)
    rid = alerts.create_rule(conn, {"channels": [1]}, actor="hil")
    return a["id"], cid, rid


def _unchanged(conn, aid, cid):
    a = alerts.get_alert(conn, aid)
    assert a["state"] == "aberto" and a["dismissed_at"] is None
    assert conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0] == 2
    assert conn.execute("SELECT enabled FROM channels WHERE id = ?", (cid,)).fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM notify_rules WHERE enabled = 1").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM alert_settings").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM alerts WHERE kind = 'canal.teste'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0
    assert alerts.get_alert(conn, aid)["task_id"] is None


def test_agent_cannot_ack_or_create_channel(client, conn, local_mode, seeded):  # noqa: F811
    token = add_agent(conn, "codex", grants=[("servidor", None, ["criar", "concluir", "editar"])])
    for method, url, body in _writes(*seeded):
        r = _call(client, method, url, body, bearer(token))
        assert r.status_code == 403, (method, url, r.text)
    _unchanged(conn, *seeded[:2])


def test_stub_hil_is_not_local_session(client, conn, seeded):
    for method, url, body in _writes(*seeded):
        assert _call(client, method, url, body, {"X-Actor": "hil"}).status_code == 403, url
    _unchanged(conn, *seeded[:2])


def test_no_session_is_401(client, conn, local_mode, seeded):  # noqa: F811
    for method, url, body in _writes(*seeded):
        assert _call(client, method, url, body, ORIGIN).status_code == 401, url
    _unchanged(conn, *seeded[:2])


def test_other_human_is_403(client, conn, local_mode, seeded):  # noqa: F811
    add_user(conn, "maria")
    h = session_headers(client, "maria")
    for method, url, body in _writes(*seeded):
        assert _call(client, method, url, body, h).status_code == 403, url
    _unchanged(conn, *seeded[:2])


def test_loaned_session_cannot_ack_or_dismiss(client, conn, local_mode, seeded, monkeypatch):  # noqa: F811
    add_user(conn)
    h = session_headers(client)
    from server import api_secrets
    monkeypatch.setattr(api_secrets, "_is_loaned_session", lambda request, conn: True)
    for method, url, body in _writes(*seeded):
        assert _call(client, method, url, body, h).status_code == 403, url
    _unchanged(conn, *seeded[:2])


def test_cross_origin_csrf_is_403(client, conn, local_mode, seeded):  # noqa: F811
    add_user(conn)
    h = session_headers(client)
    h["Origin"] = "http://evil.example"
    for method, url, body in _writes(*seeded):
        assert _call(client, method, url, body, h).status_code == 403, url
    h.pop("Origin")
    assert client.post(f"/api/alerts/{seeded[0]}/ack", headers=h).status_code == 403     # sem Origin nem Referer
    _unchanged(conn, *seeded[:2])


def test_ack_link_cannot_act_without_auth(client, conn, local_mode, seeded):  # noqa: F811
    aid = seeded[0]
    assert client.get(f"/api/alerts/{aid}/ack").status_code in (404, 405)
    assert client.get(f"/api/alerts/{aid}/ack?token=x").status_code in (404, 405)
    assert client.post(f"/api/alerts/{aid}/ack?token=x&session=x", headers=ORIGIN).status_code == 401
    assert alerts.get_alert(conn, aid)["state"] == "aberto"


def test_agent_can_read_alerts(client, conn, local_mode, seeded):  # noqa: F811
    token = add_agent(conn, "codex")
    for url in ("/api/alerts", "/api/alert-channels", "/api/alert-deliveries", "/api/notify-rules"):
        assert client.get(url, headers=bearer(token)).status_code == 200


@pytest.fixture
def hil(client, conn, local_mode):  # noqa: F811
    add_user(conn)
    return session_headers(client)


GOOD_CH = {"kind": "telegram", "name": "tg", "config": {"chat_id": "-100"}, "secret_ref": REF}


@pytest.mark.parametrize("url,body", [
    ("/api/alert-channels", {**GOOD_CH, "extra": 1}),
    ("/api/alert-channels", {**GOOD_CH, "kind": "slack"}),
    ("/api/alert-channels", {**GOOD_CH, "name": "../x"}),
    ("/api/alert-channels", {**GOOD_CH, "config": {"chat_id": "-100", "parse_mode": "HTML"}}),
    ("/api/alert-channels", {**GOOD_CH, "created_by": "codex"}),
    ("/api/alert-channels", [GOOD_CH]),
    ("/api/notify-rules", {"channels": [1], "extra": True}),
    ("/api/notify-rules", {"channels": [1], "kind": "shell"}),
    ("/api/notify-rules", {"channels": [999]}),
    ("/api/notify-rules", {"channels": [1], "agent": "malice"}),
    ("/api/notify-rules", {"channels": "1"}),
    ("/api/notify-rules", {}),
])
def test_strict_bodies_422_portuguese(client, conn, hil, url, body):
    r = client.post(url, json=body, headers=hil)
    assert r.status_code == 422, (body, r.text)
    detail = r.json()["detail"]
    assert isinstance(detail, list) and all("field" in d and "message" in d for d in detail)
    msgs = " ".join(d["message"] for d in detail)
    for english in ("Field required", "Input should", "Extra inputs", "Value error"):
        assert english not in msgs


@pytest.mark.parametrize("body", [{"desconhecido": {}}, {}, {"reaviso": {"aviso": 0}},
                                  {"reaviso": {"por_tipo": {"inventado": 2}}}, {"prazos": {"relogio_parado_min": 1}},
                                  {"entrega": {"link_base": "http://x/"}}, {"entrega": {"link_base": "https://x/?t=1"}},
                                  {"silencio_noturno": {"fuso": "Mars/Base"}}, {"quota_contas": {"provedores": {
                                      "open-router": {"contas": [{"nome": "a", "limite": 1}]}}}}])
def test_settings_strict(client, conn, hil, body):
    r = client.put("/api/alerts/settings", json=body, headers=hil)
    assert r.status_code == 422, (body, r.text)
    assert conn.execute("SELECT COUNT(*) FROM alert_settings").fetchone()[0] == 0


def test_body_over_16kb_is_413(client, conn, hil):
    r = client.post("/api/alert-channels", content=b"{" + b" " * 20000 + b"}",
                    headers={**hil, "Content-Type": "application/json"})
    assert r.status_code == 413


def test_ack_resolved_is_409_and_dismiss_unknown_404(client, conn, clock, hil):
    a = raise_alert(conn)
    conn.execute("UPDATE alerts SET state = 'resolvido' WHERE id = ?", (a["id"],))
    conn.commit()
    assert client.post(f"/api/alerts/{a['id']}/ack", headers=hil).status_code == 409
    assert client.post("/api/alerts/999/dismiss", headers=hil).status_code == 404


def test_test_route_does_not_send_from_handler(client, conn, clock, hil, monkeypatch):
    cid = add_channel(conn, enabled=False)
    called = []
    monkeypatch.setattr(notify, "DEFAULT_TRANSPORTS", {"telegram": type("T", (), {
        "send": lambda self, **kw: called.append(1)})()})
    assert client.post(f"/api/alert-channels/{cid}/test", headers=hil).status_code == 202
    assert called == []


def test_clock_check_does_not_depend_on_tick(conn, clock):
    from server import alerts as al

    conn.execute("BEGIN IMMEDIATE")
    al.state_set(conn, "tick_last_at", iso(clock() - timedelta(hours=1)), clock())
    conn.commit()
    notify.deliver(transports={}, secret_getter=FakeVault())             # só o passo de entrega roda
    assert len(all_alerts(conn, "relogio.parado")) == 1


def test_routines_status_route_open_read_and_concurrency(client, conn, clock):
    conn.execute("INSERT INTO jobs (kind, summary, payload_json, requested_by, state) VALUES "
                 "('run_agent', 'x', '{}', 'hil', 'running')")
    conn.execute("INSERT INTO jobs (kind, summary, payload_json, requested_by, state) VALUES "
                 "('backup', 'x', '{}', 'hil', 'running')")
    conn.commit()
    r = client.get("/api/routines/status").json()
    assert r["running_agent_jobs"] == 1 and r["running_script_jobs"] == 1 and r["last_tick_at"] is None
