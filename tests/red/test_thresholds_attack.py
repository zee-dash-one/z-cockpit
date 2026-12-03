"""Vermelhos: ataques à régua de faixas (validação, autorização, corrupção, concorrência)."""

from __future__ import annotations

import json
import logging
import threading

import pytest

from server import thresholds
from tests.authkit import (ALL, add_agent, add_user, bearer, local_mode, session_headers, fake_clock)  # noqa: F401

URL = "/api/settings/thresholds"
JSON_H = {"Content-Type": "application/json"}


def raw_put(client, text, headers=None):
    return client.put(URL, content=text, headers={**JSON_H, **(headers or {})})


def untouched(client):
    r = client.get(URL).json()
    assert r["overrides"] == {} and r["effective"] == r["defaults"]


def fields_of(resp):
    return {e["field"] for e in resp.json()["detail"]}


@pytest.mark.parametrize("body", [
    {"quota": {"warn_pct": 90, "danger_pct": 90}},
    {"quota": {"warn_pct": 95, "danger_pct": 90}},
    {"commit": {"warn_days": 14, "danger_days": 7}},
    {"backup": {"warn_days": 5, "danger_days": 5}},
    {"uptime": {"warn_failures": 3, "danger_failures": 3}},
    {"database": {"warn_budget_pct": 100, "danger_budget_pct": 80}},
    {"secrets_rotation": {"warn_pct": 100, "danger_pct": 100}},
])
def test_warn_not_before_danger_is_422_in_portuguese(client, body):
    r = client.put(URL, json=body)
    assert r.status_code == 422
    assert "precisa ser menor que" in r.json()["detail"][0]["message"]
    untouched(client)


@pytest.mark.parametrize("warn,danger", [(7, 14), (7, 7), (3, 7)])
def test_cert_wrong_direction_is_422(client, warn, danger):
    r = client.put(URL, json={"cert": {"warn_days_left": warn, "danger_days_left": danger}})
    assert r.status_code == 422 and "menos dias é pior" in r.json()["detail"][0]["message"]
    untouched(client)


@pytest.mark.parametrize("text", [
    '{"quota": {"warn_pct": NaN}}',
    '{"quota": {"warn_pct": Infinity}}',
    '{"quota": {"danger_pct": -Infinity}}',
    '{"quota": {"warn_pct": -1}}',
    '{"commit": {"warn_days": -5}}',
    '{"quota": {"warn_pct": "50"}}',
    '{"quota": {"warn_pct": null}}',
    '{"quota": {"warn_pct": true}}',
    '{"quota": {"warn_pct": [50]}}',
    '{"quota": {"danger_pct": 100000000000000000000}}',
    '{"quota": {"danger_pct": 1e400}}',
    '{"quota": {"danger_pct": 1' + '0' * 400 + '}}',
    '{"commit": {"danger_days": 3651}}',
    '{"uptime": {"warn_failures": 0}}',
    '{"uptime": {"danger_failures": 101}}',
    '{"uptime": {"warn_failures": 1.5}}',
    '{"quota": {"enabled": "false"}}',
    '{"quota": {"enabled": 0}}',
    '{"quota": null}',
    '{"quota": 5}',
    '{"quota": []}',
    '[]', '"x"', '5', 'null', 'não é json', '',
    '{"quota": {"warn_pct": 1}',
])
def test_bad_values_never_land(client, text):
    r = raw_put(client, text)
    assert r.status_code == 422, (text, r.status_code)
    untouched(client)


def test_errors_are_per_field(client):
    r = client.put(URL, json={"quota": {"warn_pct": -1}, "commit": {"danger_days": "x"}})
    assert r.status_code == 422
    assert {"quota.warn_pct", "commit.danger_days"} <= fields_of(r)
    assert all(e["message"] for e in r.json()["detail"])


def test_extra_field_and_unknown_signal(client):
    assert client.put(URL, json={"quota": {"warn_pct": 50, "bonus": 1}}).status_code == 422
    r = client.put(URL, json={"disco": {"warn_pct": 50}})
    assert r.status_code == 422 and "disco" in fields_of(r)
    assert client.put(URL, json={"__proto__": {"x": 1}}).status_code == 422
    untouched(client)


def test_swapped_unit_and_wrong_signal_fields(client):
    r = client.put(URL, json={"quota": {"unit": "dias", "warn_pct": 50}})
    assert r.status_code == 422 and "unidade" in r.json()["detail"][0]["message"]
    r = client.put(URL, json={"quota": {"warn_days": 5}})        # campo de outra unidade
    assert r.status_code == 422
    assert client.put(URL, json={"cert": {"warn_pct": 5}}).status_code == 422
    untouched(client)


def test_one_megabyte_body_rejected_and_nothing_stored(client):
    r = raw_put(client, json.dumps({"quota": {"warn_pct": 50}, "lixo": "x" * 1_000_000}))
    assert r.status_code == 413
    untouched(client)


def test_deeply_nested_json_is_422_not_500(client):
    r = raw_put(client, '{"quota":' * 5000 + "1" + "}" * 5000)
    assert r.status_code in (413, 422)
    untouched(client)


def test_atomic_all_or_nothing(client):
    r = client.put(URL, json={"commit": {"warn_days": 3, "danger_days": 5}, "quota": {"warn_pct": 99}})
    assert r.status_code == 422
    untouched(client)


# ---- autorização --------------------------------------------------------------------------------

def test_agent_with_every_grant_cannot_put_or_delete(client, conn):
    token = add_agent(conn, "codex", [("servidor", None, ALL), ("projetos", None, ALL)])
    h = bearer(token)
    assert client.put(URL, json={"quota": {"warn_pct": 50}}, headers=h).status_code == 403
    assert client.delete(URL, headers=h).status_code == 403
    assert client.get(URL, headers=h).status_code == 200
    untouched(client)
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0


def test_non_owner_human_is_403(client, conn, local_mode):
    add_user(conn, "bob")
    h = session_headers(client, "bob")
    assert client.put(URL, json={"quota": {"warn_pct": 50}}, headers=h).status_code == 403
    assert client.delete(URL, headers=h).status_code == 403


def test_no_session_is_401(client, conn, local_mode):
    assert client.put(URL, json={"quota": {"warn_pct": 50}}).status_code == 401
    assert client.delete(URL).status_code == 401


def test_owner_with_session_can_write(client, conn, local_mode):
    add_user(conn, "hil")
    h = session_headers(client)
    assert client.put(URL, json={"quota": {"warn_pct": 50}}, headers=h).status_code == 200
    assert client.delete(URL, headers=h).status_code == 200


def test_readonly_mode_blocks_writes(client, monkeypatch):
    monkeypatch.setenv("COCKPIT_READONLY", "1")
    assert client.put(URL, json={"quota": {"warn_pct": 50}}).status_code == 403
    assert client.delete(URL).status_code == 403


# ---- valor salvo corrompido ---------------------------------------------------------------------

@pytest.mark.parametrize("stored", [
    "não é json", "[]", "5", "null", '{"quota": "x"}', '{"quota": {"warn_pct": 95, "danger_pct": 90}}',
    '{"quota": {"warn_pct": "NaN"}}', '{"quota": {"bonus": 1}}', '{"inexistente": {}}', "", '{"quota": {"warn_pct": 1e999}}',
])
def test_corrupt_stored_value_falls_back_with_warning(client, conn, caplog, stored):
    conn.execute("INSERT INTO ui_settings (key, value_json) VALUES ('signal_thresholds', ?)", (stored,))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="z-cockpit.thresholds"):
        r = client.get(URL)
        infra = client.get("/api/infra")
        proj = client.get("/api/projects")
    assert r.status_code == 200 and infra.status_code == 200 and proj.status_code == 200
    body = r.json()
    assert body["effective"] == body["defaults"] and body["overrides"] == {}
    assert any("padrão de fábrica" in rec.getMessage() for rec in caplog.records)


def test_put_over_corrupt_value_recovers(client, conn):
    conn.execute("INSERT INTO ui_settings (key, value_json) VALUES ('signal_thresholds', 'lixo')")
    conn.commit()
    r = client.put(URL, json={"quota": {"warn_pct": 50}})
    assert r.status_code == 200 and r.json()["overrides"] == {"quota": {"warn_pct": 50}}


# ---- concorrência e idempotência ----------------------------------------------------------------

def test_concurrent_puts_keep_a_valid_consistent_state(client, conn):
    results = []

    def go(i):
        body = {"quota": {"warn_pct": 10 + i, "danger_pct": 50 + i}}
        results.append(client.put(URL, json=body).status_code)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert set(results) <= {200, 503}
    assert results.count(200) >= 1
    q = client.get(URL).json()["effective"]["quota"]
    assert q["danger_pct"] - q["warn_pct"] == 40          # nunca um par misturado de dois PUTs
    thresholds.validate(client.get(URL).json()["effective"])


def test_concurrent_disjoint_puts_both_land(client):
    def a():
        client.put(URL, json={"commit": {"warn_days": 3, "danger_days": 5}})

    def b():
        client.put(URL, json={"backup": {"warn_days": 1, "danger_days": 2}})

    ts = [threading.Thread(target=a), threading.Thread(target=b)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    ov = client.get(URL).json()["overrides"]
    assert set(ov) == {"commit", "backup"}


def test_delete_without_override_is_ok_and_silent(client, conn):
    r = client.delete(URL)
    assert r.status_code == 200 and r.json()["overrides"] == {}
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0
    assert client.delete(URL).status_code == 200


def test_event_body_resists_markup_and_stays_bounded(client, conn):
    r = client.put(URL, json={"quota": {"warn_pct": 50}}, headers={"X-Actor": "hil"})
    assert r.status_code == 200
    body = conn.execute("SELECT body FROM events").fetchone()[0]
    assert len(body) < 4000 and "\x00" not in body


def test_get_is_open_without_session(client, conn, local_mode):
    assert client.get(URL).status_code == 200
