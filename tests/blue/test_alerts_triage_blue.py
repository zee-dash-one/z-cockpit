"""Azuis do detector `triagem.rodada`: evento aberto "[TR-..." do projeto da triagem vira alerta no sininho e
resolve junto com o evento."""

from __future__ import annotations

import pytest

from server import routines
from tests.alertkit import all_alerts, deliveries
from tests.routinekit import clock  # noqa: F401

KIND = "triagem.rodada_atrasada"
PROJECT = "preparo-urbano"
ROUND = "[TR-20261228-100000] rodada aberta há mais de 24 h; falta fechar a triagem no painel"


@pytest.fixture
def projects(conn):
    for slug in (PROJECT, "outro-projeto"):
        conn.execute("INSERT OR IGNORE INTO projects (slug, name) VALUES (?, ?)", (slug, slug))
    conn.commit()


def _event(conn, body=ROUND, *, project=PROJECT, kind="alert", severity="warning", resolved_at=None) -> int:
    eid = conn.execute(
        "INSERT INTO events (project_id, ts, kind, severity, body, resolved_at) VALUES "
        "((SELECT id FROM projects WHERE slug = ?), '2026-12-29T10:00:00Z', ?, ?, ?, ?)",
        (project, kind, severity, body, resolved_at)).lastrowid
    conn.commit()
    return eid


def _tick():
    res = routines.tick()
    assert "error" not in res.get("alerts", {}) and not res["alerts"].get("errors"), res


def test_event_reaches_the_bell_and_leaves_when_resolved_through_the_api(client, conn, clock, projects):
    ev = client.post("/api/events", headers={"X-Actor": "hil"}, json={
        "kind": "alert", "severity": "warning", "project": PROJECT, "body": ROUND})
    assert ev.status_code == 201, ev.text
    _tick()
    live = [a for a in client.get("/api/alerts").json()["alerts"] if a["kind"] == KIND]
    assert [(a["state"], a["severity"], a["project"], a["summary"]) for a in live] == [
        ("aberto", "aviso", PROJECT, ROUND)]
    assert [(d["channel_id"], d["state"]) for d in deliveries(conn, live[0]["id"])] == [(1, "enviada")]

    done = client.post(f"/api/events/{ev.json()['id']}/resolve", headers={"X-Actor": "hil"})
    assert done.status_code == 200, done.text
    _tick()
    assert [a["state"] for a in all_alerts(conn, KIND)] == ["resolvido"]
    assert client.get("/api/alerts").json()["live_counts"] == {}


def test_one_alert_per_event_without_duplicates_and_independent_resolution(conn, clock, projects):
    first = _event(conn)
    second = _event(conn, "[TR-20270104-100000] outra rodada")
    _tick()
    _tick()
    assert [(a["fingerprint"], a["state"], a["count"]) for a in all_alerts(conn, KIND)] == [
        (f"{KIND}:{first}", "aberto", 1), (f"{KIND}:{second}", "aberto", 1)]
    conn.execute("UPDATE events SET resolved_at = '2026-12-30T10:00:00Z' WHERE id = ?", (first,))
    conn.commit()
    _tick()
    assert [a["state"] for a in all_alerts(conn, KIND)] == ["resolvido", "aberto"]


@pytest.mark.parametrize("kw", [
    {"project": "outro-projeto"},
    {"project": None},
    {"kind": "note"},
    {"body": "[XX-1] outro prefixo"},
    {"body": "[tr-1] minúsculo"},
    {"body": "texto com [TR-1] no meio"},
    {"resolved_at": "2026-12-29T11:00:00Z"},
])
def test_other_events_do_not_alert(conn, clock, projects, kw):
    _event(conn, **kw)
    _tick()
    assert all_alerts(conn, KIND) == []


@pytest.mark.parametrize("event_severity, expected", [("info", "aviso"), ("warning", "aviso"), ("critical", "critico")])
def test_every_severity_reaches_the_bell(conn, clock, projects, event_severity, expected):
    _event(conn, severity=event_severity)       # info não teria canal nenhum: sobe para aviso
    _tick()
    a = all_alerts(conn, KIND)
    assert [x["severity"] for x in a] == [expected]
    assert 1 in {d["channel_id"] for d in deliveries(conn, a[0]["id"])}
