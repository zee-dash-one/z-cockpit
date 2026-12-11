"""Codex: conta paga usa as janelas da conta (5 h e semanal); sem elas vale o teto local mensal. Uma regra para o coletor e para
todo leitor de cotas (overview, Infra, alertas, pior cota)."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone

import pytest

from server import alert_detectors, derive
from server.collectors import quotas

CONTROL = ("  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT\n"
           "  codex    | monthly | tokens   |     364000 |    1000000 |  36%\n"
           "  codex    | monthly | requests |         55 |       1000 |   5%\n"
           "  claude   | monthly | tokens   |        100 |       1000 |  10%\n")
RATE = "  codex    | tokens   | 1m: 5 / 100 | 30m: 9 / 900\n"


@pytest.fixture
def snap(tmp_path, monkeypatch):
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(tmp_path))
    return tmp_path


def write_snapshot(dir_, windows, age=0):
    now = int(time.time()) - age
    path = dir_ / "codex-quota.json"
    path.write_text(json.dumps({"sampled_at": now, "windows": windows}))
    os.utime(path, (now, now))


PAID = [{"minutes": 300, "used_pct": 27, "resets_at": int(time.time()) + 3600},
        {"minutes": 10080, "used_pct": 20, "resets_at": int(time.time()) + 86400}]
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


def seed_old_monthly(conn):
    ts = "2026-12-10T12:00:00Z"
    for provider, used, lim in (("codex:tokens", 364000, 1000000), ("codex:requests", 55, 1000), ("claude:tokens", 100, 1000)):
        conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES (?, 'monthly', ?, ?, ?)", (provider, ts, used, lim))
    conn.commit()


def test_collector_paid_account_does_not_store_the_local_cap_but_keeps_the_rest(conn):
    quotas.run(conn, now=NOW, sources={"quotas_agent_control": lambda: CONTROL, "quotas_rate_limiter": lambda: RATE,
                                       "quotas_opencode": lambda: (_ for _ in ()).throw(OSError("sem")),
                                       "codex_local_applies": lambda: False})
    rows = {(r["provider"], r["window"]) for r in conn.execute("SELECT * FROM quotas")}
    assert ("codex:tokens", "monthly") not in rows and ("codex:requests", "monthly") not in rows
    assert ("claude:tokens", "monthly") in rows                       # outros agentes seguem
    assert ("codex:tokens", "1m") in rows                             # a janela de taxa local fica


def test_collector_without_a_paid_account_stores_the_local_cap(conn):
    quotas.run(conn, now=NOW, sources={"quotas_agent_control": lambda: CONTROL, "quotas_rate_limiter": lambda: RATE,
                                       "quotas_opencode": lambda: (_ for _ in ()).throw(OSError("sem")),
                                       "codex_local_applies": lambda: True})
    rows = {(r["provider"], r["window"]) for r in conn.execute("SELECT * FROM quotas")}
    assert {("codex:tokens", "monthly"), ("codex:requests", "monthly")} <= rows


def test_readers_ignore_old_local_rows_when_the_account_is_paid(client, conn, snap):
    seed_old_monthly(conn)                                            # linhas gravadas antes de o plano ser pago
    write_snapshot(snap, PAID)
    quota = client.get("/api/agents/overview").json()["quota"]
    assert {q["provider"] for q in quota} == {"claude:tokens"}
    assert {(r["provider"]) for r in alert_detectors.quota_rows(conn)} == {"claude:tokens"}
    states = {"quotas": {"state": "ok"}}
    worst = derive.quota_overview(conn, states)
    assert worst["value"] is None or worst["value"]["provider"] == "claude:tokens"


def test_readers_keep_the_local_cap_when_the_account_has_no_windows(client, conn, snap):
    seed_old_monthly(conn)
    write_snapshot(snap, [])                                          # plano gratuito: o CLI não devolve janelas
    quota = client.get("/api/agents/overview").json()["quota"]
    assert {q["provider"] for q in quota} == {"codex:tokens", "codex:requests", "claude:tokens"}


def test_a_stale_snapshot_with_a_running_window_still_counts_as_paid(client, conn, snap):
    seed_old_monthly(conn)
    write_snapshot(snap, PAID, age=3 * 3600)                          # coletor falhou há 3 h: a janela ainda não renovou
    quota = client.get("/api/agents/overview").json()["quota"]
    assert "codex:tokens" not in {q["provider"] for q in quota}


def test_infra_quotas_screen_follows_the_same_rule(client, conn, snap):
    seed_old_monthly(conn)
    write_snapshot(snap, PAID)
    providers = {q["provider"] for q in client.get("/api/infra").json()["quotas"]}
    assert "codex:tokens" not in providers and "claude:tokens" in providers
    write_snapshot(snap, [])
    providers = {q["provider"] for q in client.get("/api/infra").json()["quotas"]}
    assert "codex:tokens" in providers
