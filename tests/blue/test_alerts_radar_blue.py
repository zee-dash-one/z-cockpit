"""Azuis do detector `radar`: resumo semanal dos níveis (sininho, Telegram e e-mail) e lista mensal (só e-mail)."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from server import alert_detectors, alerts, notify, routines
from server.collectors import iso
from tests.alertkit import FakeTransport, FakeVault, add_channel, all_alerts, deliveries
from tests.routinekit import clock  # noqa: F401

TOP = {"reasoning": [{"model": "alpha-3.8", "score": 80.0, "providers": ["Groq", "OpenRouter"]}], "coding": []}
MODELS = [
    {"provider": "OpenRouter", "model": "a/off:free", "level": "off", "weeks": 4},
    {"provider": "Z.ai", "model": "b-yellow", "level": "yellow", "weeks": 1},
]


@pytest.fixture
def radar(tmp_path, monkeypatch, clock):
    path = tmp_path / "weekly.json"
    monkeypatch.setattr(alert_detectors, "RADAR_WEEKLY", path)

    def write(week="2027-W04", models=MODELS, top=TOP, age=timedelta(minutes=5), **extra):
        path.write_text(json.dumps({"at": iso(clock() - age), "week": week, "models": models, "top": top,
                                    "benchmark": "LiveBench 2.0", **extra}))
        return path

    return write


def _tick():
    res = routines.tick()
    assert "error" not in res.get("alerts", {}) and not res["alerts"].get("errors"), res


def _channels(conn, alert):
    return sorted(r["kind"] for r in conn.execute(
        "SELECT c.kind FROM deliveries d JOIN channels c ON c.id = d.channel_id WHERE d.alert_id = ?", (alert["id"],)))


def test_week_is_announced_once_on_every_channel_grouped_by_level(conn, radar):
    add_channel(conn, "telegram")
    add_channel(conn, "email")
    radar()
    _tick()
    _tick()
    (alert,) = all_alerts(conn, "radar.semana")
    assert (alert["severity"], alert["state"], alert["project"]) == ("critico", "resolvido", "huggin-radar")
    assert alert["summary"] == "Huggin Radar, semana 4 de 2027: 1 desativado, 1 amarelo"
    assert _channels(conn, alert) == ["email", "sininho", "telegram"]
    _, text = alerts.message_text(alert, alerts.default_settings())
    assert "Desativado no site: 4 semanas ou mais sem responder\n- a/off:free (OpenRouter)" in text
    assert "Amarelo: 1 semana sem responder\n- b-yellow (Z.ai)" in text
    assert "Laranja" not in text


def test_next_week_is_a_new_message_and_yellow_alone_is_a_warning(conn, radar):
    radar(models=MODELS[1:])
    _tick()
    radar(week="2027-W05", models=[{**MODELS[1], "level": "orange", "weeks": 2}])
    _tick()
    assert [(a["fingerprint"], a["severity"]) for a in all_alerts(conn, "radar.semana")] == [
        ("radar.semana:2027-W04", "aviso"), ("radar.semana:2027-W05", "aviso")]


@pytest.mark.parametrize("kw", [{"week": None}, {"models": []}, {"age": timedelta(hours=40)}])
def test_nothing_to_announce(conn, radar, kw):
    radar(**kw)
    _tick()
    assert all_alerts(conn, "radar.semana") == []


def test_monthly_list_waits_for_an_email_channel_and_goes_only_there_once(conn, radar, clock):
    add_channel(conn, "telegram")
    radar(models=[])
    _tick()
    assert all_alerts(conn, "radar.mensal") == []
    add_channel(conn, "email")
    _tick()
    _tick()
    (alert,) = all_alerts(conn, "radar.mensal")
    assert _channels(conn, alert) == ["email"]
    subject, text = alerts.message_text(alert, alerts.default_settings())
    assert "Raciocínio\n- 1. alpha-3.8: 80,0 (Groq, OpenRouter)" in text
    assert "Só 1 modelo gratuito tem nota neste ranking." in text
    assert "Coding\n- Nenhum modelo gratuito tem nota neste ranking." in text
    assert "LiveBench 2.0" in text
    clock.advance(days=32)
    radar(models=[])
    _tick()
    assert len(all_alerts(conn, "radar.mensal")) == 2


@pytest.mark.parametrize("body", ["", "[]", "{", '{"at": 3}', '{"at":"2027-01-01T00:00:00Z","week":7,"models":{}}'])
def test_broken_file_never_stops_the_clock(conn, radar, body):
    radar().write_text(body)
    _tick()
    assert all_alerts(conn, "radar.semana") == [] and all_alerts(conn, "radar.mensal") == []


def test_unknown_levels_and_hostile_text_do_not_reach_the_message(conn, radar):
    radar(models=[{"provider": "X", "model": "ok\nBcc: x", "level": "red", "weeks": 3},
                  {"provider": "X", "model": "n", "level": "purple", "weeks": 3}, "junk"])
    _tick()
    (alert,) = all_alerts(conn, "radar.semana")
    _, text = alerts.message_text(alert, alerts.default_settings())
    assert "- ok Bcc: x (X)" in text and "purple" not in text and "junk" not in text


def test_message_is_really_delivered(conn, radar):
    add_channel(conn, "telegram")
    radar()
    _tick()
    out = FakeTransport()
    notify.deliver(conn, transports={"telegram": out}, secret_getter=FakeVault())
    assert len(out.sent) == 1 and "semana 4 de 2027" in out.sent[0]["text"]
    assert {d["state"] for d in deliveries(conn)} == {"enviada"}
