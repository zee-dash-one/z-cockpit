"""Azuis da tarefa 15 (rede): alvos, coletor, Tailscale, níveis, API, InfraPulse e faixas do usuário."""

from __future__ import annotations

import json
import os
import socket
import sqlite3
import threading
import time
from datetime import timedelta

import pytest

from server import collect, db as dbmod, derive, linkreg, netreg, thresholds
from server.collectors import iso
from server.collectors import rede
from server.dbreg import RegError
from tests.netkit import (GOOD_TS, add_sample, add_target, add_ts_sample, fake_sources, mark, snap_reader,
                          tailscale_text)

OWNER = {"X-Actor": "hil"}


def run_rede(conn, now, **kw):
    return rede.run(conn, now=now, sources=fake_sources(**kw))


def level_of(client, target_id):
    return next(t for t in client.get("/api/network").json()["targets"] if t["id"] == target_id)


# ------------------------------------------------------------------ migração e schema

def test_migration_adds_column_and_tables_idempotently(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    monkeypatch.setenv("COCKPIT_DB", str(path))
    c = sqlite3.connect(str(path))
    c.execute("CREATE TABLE collect_requests (id INTEGER PRIMARY KEY, collector TEXT NOT NULL, database_id INTEGER, "
              "requested_by TEXT NOT NULL, requested_at TEXT NOT NULL DEFAULT (datetime('now')), "
              "state TEXT NOT NULL DEFAULT 'requested', started_at TEXT, ended_at TEXT, error TEXT)")
    c.execute("INSERT INTO collect_requests (collector, requested_by) VALUES ('all', 'hil')")
    c.commit()
    c.close()
    dbmod.migrate()
    dbmod.migrate()
    c = dbmod.connect()
    cols = {r[1] for r in c.execute("PRAGMA table_info(collect_requests)")}
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "net_target_id" in cols and {"net_targets", "net_samples"} <= tables
    assert c.execute("SELECT COUNT(*) FROM collect_requests").fetchone()[0] == 1
    c.close()


def test_deleting_target_cascades_its_samples_but_not_tailscale(conn, now):
    t = add_target(conn)
    add_sample(conn, t, now)
    add_ts_sample(conn, now)
    conn.execute("DELETE FROM net_targets WHERE id = ?", (t,))
    conn.commit()
    rows = conn.execute("SELECT target_id FROM net_samples").fetchall()
    assert [r["target_id"] for r in rows] == [None]


# ------------------------------------------------------------------ validação de alvo

@pytest.mark.parametrize("kind,host,port", [
    ("tcp", "example.org", 443), ("tcp", "Example.ORG.", 22), ("tcp", "10.0.0.5", 5432), ("tcp", "100.64.1.2", 22),
    ("tcp", "2001:4860:4860::8888", 53), ("dns", "example.org", None), ("tcp", "a-b.c-d.example", 65535),
])
def test_valid_targets_accepted(conn, kind, host, port):
    rec = netreg.add_target(conn, label="x", kind=kind, host=host, port=port)
    assert rec["id"] and rec["enabled"] is True


def test_host_is_normalized(conn):
    assert netreg.add_target(conn, label="x", kind="tcp", host="Example.ORG.", port=1)["host"] == "example.org"


def test_label_trimmed_and_limit_20(conn):
    for i in range(20):
        netreg.add_target(conn, label=f"  l{i} ", kind="tcp", host=f"h{i}.example.org", port=80)
    assert netreg.list_targets(conn)[0]["label"] == "l0"
    with pytest.raises(RegError) as e:
        netreg.add_target(conn, label="x", kind="tcp", host="h99.example.org", port=80)
    assert e.value.status == 409


def test_duplicate_is_409(conn):
    netreg.add_target(conn, label="a", kind="tcp", host="example.org", port=443)
    with pytest.raises(RegError) as e:
        netreg.add_target(conn, label="b", kind="tcp", host="EXAMPLE.org", port=443)
    assert e.value.status == 409
    netreg.add_target(conn, label="c", kind="tcp", host="example.org", port=444)   # outra porta é outro alvo
    netreg.add_target(conn, label="d", kind="dns", host="example.org")


# ------------------------------------------------------------------ API de alvos

def test_api_crud_and_check_flow(client, conn):
    r = client.post("/api/network/targets", json={"label": "Cloudflare DNS", "kind": "tcp", "host": "one.one.one.one",
                                                  "port": 443}, headers=OWNER)
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    assert client.patch(f"/api/network/targets/{tid}", json={"label": "CF"}, headers=OWNER).json()["label"] == "CF"
    assert client.patch(f"/api/network/targets/{tid}", json={}, headers=OWNER).status_code == 400
    assert client.patch("/api/network/targets/9999", json={"label": "x"}, headers=OWNER).status_code == 404
    c1 = client.post(f"/api/network/targets/{tid}/check", headers=OWNER)
    c2 = client.post(f"/api/network/targets/{tid}/check", headers=OWNER)
    assert c1.status_code == 202 and c2.json()["deduped"] is True and c1.json()["id"] == c2.json()["id"]
    assert client.get("/api/network").json()["targets"][0]["check_pending"] is True
    assert client.delete(f"/api/network/targets/{tid}", headers=OWNER).json()["removed"] is True
    assert client.delete(f"/api/network/targets/{tid}", headers=OWNER).status_code == 404
    assert client.post(f"/api/network/targets/{tid}/check", headers=OWNER).status_code == 404


def test_check_of_disabled_target_is_422(client, conn):
    t = add_target(conn, enabled=0)
    assert client.post(f"/api/network/targets/{t}/check").status_code == 422


def test_patch_host_clears_samples(client, conn, now):
    t = add_target(conn)
    add_sample(conn, t, now)
    client.patch(f"/api/network/targets/{t}", json={"label": "novo nome"})
    assert conn.execute("SELECT COUNT(*) FROM net_samples").fetchone()[0] == 1
    client.patch(f"/api/network/targets/{t}", json={"host": "other.example.org"})
    assert conn.execute("SELECT COUNT(*) FROM net_samples").fetchone()[0] == 0


def test_dns_target_rejects_port_and_tcp_requires_it(client):
    assert client.post("/api/network/targets", json={"label": "x", "kind": "dns", "host": "example.org",
                                                     "port": 53}).status_code == 422
    assert client.post("/api/network/targets", json={"label": "x", "kind": "tcp", "host": "example.org"}).status_code == 422


# ------------------------------------------------------------------ coletor: tcp, dns, tempo

def test_tcp_probe_records_latency(conn, now):
    t = add_target(conn)
    res = run_rede(conn, now)
    r = conn.execute("SELECT * FROM net_samples WHERE target_id = ?", (t,)).fetchone()
    assert res.ok and r["ok"] == 1 and r["latency_ms"] is not None and r["error"] is None


def test_tcp_probe_against_real_local_server_sends_nothing(conn, now):
    """Servidor TCP falso local (só com o ajuste de teste que permite loopback): connect e close, sem enviar bytes."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    port = srv.getsockname()[1]
    got = []

    def serve():
        conn_, _ = srv.accept()
        conn_.settimeout(1.0)
        try:
            got.append(conn_.recv(10))
        except OSError:
            got.append(b"timeout")
        conn_.close()

    th = threading.Thread(target=serve, daemon=True)
    th.start()
    # IP literal no registro direto do banco (a API recusaria loopback); a sonda real usa socket de verdade.
    t = add_target(conn, host="127.0.0.1", port=port)
    res = rede.run(conn, now=now, sources={"net_allow_local": True})
    th.join(3)
    srv.close()
    r = conn.execute("SELECT * FROM net_samples WHERE target_id = ?", (t,)).fetchone()
    assert res.ok and r["ok"] == 1 and got == [b""]          # o cliente fechou sem enviar nada


def test_tcp_connection_refused_category(conn, now):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                                                  # porta fechada
    t = add_target(conn, host="127.0.0.1", port=port)
    rede.run(conn, now=now, sources={"net_allow_local": True})
    r = conn.execute("SELECT * FROM net_samples WHERE target_id = ?", (t,)).fetchone()
    assert r["ok"] == 0 and r["error"] == "conexão recusada" and r["latency_ms"] is None


def test_dns_probe_ok_and_failure(conn, now):
    ok = add_target(conn, label="d", kind="dns", host="example.org", port=None)
    run_rede(conn, now)
    assert conn.execute("SELECT ok FROM net_samples WHERE target_id = ?", (ok,)).fetchone()["ok"] == 1

    def boom(host):
        raise socket.gaierror(-2, "Name or service not known")

    run_rede(conn, now + timedelta(seconds=61), resolve=boom)
    r = conn.execute("SELECT * FROM net_samples WHERE target_id = ? ORDER BY id DESC", (ok,)).fetchone()
    assert r["ok"] == 0 and r["error"] == "nome não resolve"


def test_same_ts_updates_instead_of_duplicating(conn, now):
    t = add_target(conn)
    run_rede(conn, now)
    run_rede(conn, now, connect=lambda ip, port, timeout: (_ for _ in ()).throw(ConnectionRefusedError("x")))
    rows = conn.execute("SELECT ok FROM net_samples WHERE target_id = ?", (t,)).fetchall()
    assert len(rows) == 1 and rows[0]["ok"] == 0


def test_disabled_target_is_not_probed(conn, now):
    t = add_target(conn, enabled=0)
    calls = []
    run_rede(conn, now, connect=lambda ip, port, timeout: calls.append(1))
    assert not calls and conn.execute("SELECT COUNT(*) FROM net_samples WHERE target_id = ?", (t,)).fetchone()[0] == 0


def test_nothing_to_observe_is_unavailable(conn, now):
    res = rede.run(conn, now=now, sources={"tailscale_snapshot": lambda: (_ for _ in ()).throw(FileNotFoundError())})
    assert res.status == "unavailable"


def test_check_request_measures_only_that_target(conn, now):
    a, b = add_target(conn, label="a"), add_target(conn, label="b", host="b.example.org")
    conn.execute("INSERT INTO collect_requests (collector, net_target_id, requested_by) VALUES ('rede', ?, 'hil')", (b,))
    conn.commit()
    collect.process_requests(conn, now, fake_sources(ts=tailscale_text()), 20)
    assert conn.execute("SELECT state FROM collect_requests").fetchone()["state"] == "done"
    ids = {r["target_id"] for r in conn.execute("SELECT target_id FROM net_samples")}
    assert ids == {b}
    # o check de um alvo não conta como execução do coletor
    assert conn.execute("SELECT COUNT(*) FROM collector_runs WHERE collector = 'rede'").fetchone()[0] == 0


def test_sync_all_includes_rede_and_dedupe_ignores_target_checks(client, conn):
    t = add_target(conn)
    client.post(f"/api/network/targets/{t}/check")
    r = client.post("/api/sync", json={"collector": "rede"})
    assert r.status_code == 202 and r.json()["deduped"] is False


def test_collector_registered_with_60s_interval():
    from server.collectors import INTERVALS, get_collector

    assert INTERVALS["rede"] == 60 and get_collector("rede").run


# ------------------------------------------------------------------ Tailscale

def test_tailscale_snapshot_stored_with_safe_fields_only(conn, now):
    raw = json.dumps({**GOOD_TS, "peers": [{"name": "peer-a", "ip": "100.64.0.9"}], "key": "nodekey:abc",
                      "TailscaleIPs": ["100.100.100.100"]})
    res = rede.run(conn, now=now, sources={"tailscale_snapshot": snap_reader(raw)})
    row = conn.execute("SELECT * FROM net_samples WHERE target_id IS NULL").fetchone()
    assert res.ok and row["ok"] == 1
    assert set(json.loads(row["detail"])) == {"backend_state", "self_online", "hostname", "peers_total", "peers_online"}
    dump = " ".join(str(tuple(r)) for r in conn.execute("SELECT * FROM net_samples"))
    assert "100.64" not in dump and "peer-a" not in dump and "nodekey" not in dump


def test_tailscale_snapshot_read_from_host_dir(conn, now, tmp_path, monkeypatch):
    d = tmp_path / "host"
    d.mkdir()
    (d / "tailscale.json").write_text(tailscale_text())
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(d))
    assert rede.run(conn, now=now, sources={}).ok
    assert conn.execute("SELECT COUNT(*) FROM net_samples WHERE target_id IS NULL").fetchone()[0] == 1


@pytest.mark.parametrize("state,online,level", [("Running", True, "green"), ("Starting", True, "yellow"),
                                                ("Stopped", False, "red"), ("NeedsLogin", False, "red"),
                                                ("Running", False, "red")])
def test_tailscale_levels(client, conn, now, state, online, level):
    ts = derive._utcnow()
    mark(conn, "rede", ts)
    add_ts_sample(conn, ts, backend_state=state, self_online=online)
    ov = client.get("/api/network").json()
    assert ov["tailscale"]["state"] == "ok" and ov["tailscale"]["level"] == level


# ------------------------------------------------------------------ níveis (régua do usuário)

def _fresh(conn):
    ts = derive._utcnow()
    mark(conn, "rede", ts)
    return ts


def test_latency_levels_follow_user_thresholds(client, conn):
    ts = _fresh(conn)
    t = add_target(conn)
    for ms, expected in ((50, "green"), (300, "yellow"), (2500, "yellow"), (2501, "red")):
        conn.execute("DELETE FROM net_samples")
        add_sample(conn, t, ts, latency=ms)
        assert level_of(client, t)["level"] == expected, ms
    client.put("/api/settings/thresholds", json={"network": {"latency_warn_ms": 10, "latency_danger_ms": 20}})
    conn.execute("DELETE FROM net_samples")
    add_sample(conn, t, ts, latency=15)
    assert level_of(client, t)["level"] == "yellow"


def test_failure_hysteresis(client, conn):
    ts = _fresh(conn)
    t = add_target(conn)
    add_sample(conn, t, ts - timedelta(seconds=180))
    add_sample(conn, t, ts - timedelta(seconds=120), ok=0, latency=None, error="tempo esgotado")
    assert level_of(client, t)["level"] == "yellow"            # 1 falha: aviso
    add_sample(conn, t, ts - timedelta(seconds=60), ok=0, latency=None, error="tempo esgotado")
    assert level_of(client, t)["level"] == "yellow"            # 2 falhas
    add_sample(conn, t, ts, ok=0, latency=None, error="tempo esgotado")
    item = level_of(client, t)
    assert item["level"] == "red" and item["consecutive_failures"] == 3 and "tempo esgotado" in item["reason"]
    add_sample(conn, t, ts + timedelta(seconds=1), latency=10)
    assert level_of(client, t)["level"] == "green"


def test_old_sample_is_stale_never_green(client, conn):
    mark(conn, "rede", derive._utcnow())
    t = add_target(conn)
    add_sample(conn, t, derive._utcnow() - timedelta(seconds=900))
    item = level_of(client, t)
    assert item["state"] == "stale" and item["level"] == "unknown" and item["sample"]["age_s"] >= 900


def test_never_measured_is_unknown(client, conn):
    t = add_target(conn)
    item = level_of(client, t)
    assert item["state"] == "unknown" and item["level"] == "unknown" and item["sample"] is None


def test_disabled_target_listed_but_off(client, conn):
    t = add_target(conn, enabled=0)
    item = level_of(client, t)
    assert item["enabled"] is False and item["level"] == "unknown" and item["reason"] == "desligado"


def test_network_get_shape(client, conn):
    ts = _fresh(conn)
    t = add_target(conn)
    add_sample(conn, t, ts)
    add_ts_sample(conn, ts)
    d = client.get("/api/network").json()
    assert {"sampled_at", "state", "level", "reason", "observed_at", "age_s", "stale", "tailscale", "targets", "count",
            "max_targets", "collector"} <= set(d)
    assert d["state"] == "ok" and d["level"] == "green" and d["stale"] is False and d["max_targets"] == 20
    assert d["tailscale"]["peers_online"] == 12 and d["tailscale"]["hostname"] == "z-server-01"


def test_observed_at_is_the_stalest_component(client, conn):
    now = derive._utcnow()
    mark(conn, "rede", now)
    t = add_target(conn)
    old = now - timedelta(seconds=100)
    add_sample(conn, t, old)
    add_ts_sample(conn, now)
    d = client.get("/api/network").json()
    assert d["observed_at"] == iso(old)


# ------------------------------------------------------------------ faixas na API

def test_thresholds_network_section_present_and_editable(client):
    d = client.get("/api/settings/thresholds").json()
    n = d["effective"]["network"]
    assert n == {"enabled": True, "latency_warn_ms": 300, "latency_danger_ms": 2500, "warn_failures": 1,
                 "danger_failures": 3, "stale_after_s": 300}
    assert d["units"]["network"]["stale_after_s"] == "s"
    r = client.put("/api/settings/thresholds", json={"network": {"stale_after_s": 600, "latency_warn_ms": 100}})
    assert r.status_code == 200 and r.json()["effective"]["network"]["stale_after_s"] == 600
    assert client.delete("/api/settings/thresholds").json()["effective"]["network"]["stale_after_s"] == 300


def test_config_page_has_network_fields():
    html = open(os.path.join(os.path.dirname(__file__), "..", "..", "web", "config", "index.html"), encoding="utf-8").read()
    for f in ("latency_warn_ms", "latency_danger_ms", "warn_failures", "stale_after_s"):
        assert f in html
    assert '["network"' in html


# ------------------------------------------------------------------ InfraPulse

def items_by_id(client):
    d = client.get("/api/infra/summary").json()
    assert [i["id"] for i in d["items"]] == ["rede", "backup", "bancos", "certificados", "quotas", "cofre"]
    return {i["id"]: i for i in d["items"]}


def test_summary_shape_and_all_unknown_on_empty_db(client):
    d = client.get("/api/infra/summary").json()
    assert set(d) == {"sampled_at", "items"}
    for i in d["items"]:
        assert set(i) == {"id", "label", "state", "level", "reason", "observed_at", "age_s", "detail_href"}
        assert i["level"] != "green"
    by = {i["id"]: i for i in d["items"]}
    assert by["rede"]["state"] == "unknown"
    assert by["certificados"]["state"] == "na" and by["certificados"]["reason"] == "nenhum certificado monitorado"
    assert by["bancos"]["state"] == "na" and by["bancos"]["detail_href"] == "#/bancos"


def seed_ok(conn, pid, now):
    """Dado fresco e saudável em todas as fontes."""
    for name in ("rede", "backups", "sqlite", "tls", "quotas"):
        mark(conn, name, now)
    conn.execute("INSERT INTO collector_runs (collector, started_at, ended_at, ok, items, detail) "
                 "VALUES ('vault', ?, ?, 1, 0, '{\"vault\": \"open\"}')", (iso(now), iso(now)))
    add_ts_sample(conn, now)
    add_sample(conn, add_target(conn, label="seed", host="seed.example.org"), now)
    conn.execute("INSERT INTO backups (service, ts, ok, size) VALUES ('alpha', ?, 1, 10)", (iso(now - timedelta(hours=2)),))
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('claude', 'daily', ?, 10, 100)", (iso(now),))
    conn.execute("INSERT INTO project_links (project_id, kind, url, env) VALUES (?, 'deploy', 'https://a.example.org', 'prod')",
                 (pid["alpha"],))
    conn.execute("INSERT INTO certs (host, ts, not_after, days_left) VALUES ('a.example.org', ?, ?, 80)",
                 (iso(now), iso(now + timedelta(days=80))))
    conn.execute("INSERT INTO databases (label, engine, scope, path) VALUES ('d', 'sqlite', 'local', '/x/d.db')")
    conn.execute("INSERT INTO db_stats (database_id, ts, ok, size_bytes, wal_bytes, shm_bytes, page_count, freelist_count) "
                 "VALUES (1, ?, 1, 1000, 0, 0, 10, 0)", (iso(now),))
    conn.commit()


def test_summary_all_green_only_with_fresh_good_data(client, conn, pid):
    seed_ok(conn, pid, derive._utcnow())
    by = items_by_id(client)
    for k, i in by.items():
        assert (i["state"], i["level"]) == ("ok", "green"), (k, i)
        assert i["observed_at"] and i["age_s"] is not None


@pytest.mark.parametrize("collector,item", [("rede", "rede"), ("backups", "backup"), ("sqlite", "bancos"),
                                            ("tls", "certificados"), ("quotas", "quotas"), ("vault", "cofre")])
@pytest.mark.parametrize("mode", ["never", "stale", "failed"])
def test_summary_never_green_without_fresh_data(client, conn, pid, collector, item, mode):
    now = derive._utcnow()
    seed_ok(conn, pid, now)
    conn.execute("DELETE FROM collector_runs WHERE collector = ?", (collector,))
    if collector == "rede" and mode == "never":
        conn.execute("DELETE FROM net_samples")       # sem execução do coletor não há medição (só o check por alvo grava solto)
    if mode == "stale":
        mark(conn, collector, now - timedelta(days=3))
    elif mode == "failed":
        mark(conn, collector, now, ok=0, error="boom")
    conn.commit()
    got = items_by_id(client)[item]
    expected = {"never": "unknown", "stale": "stale", "failed": "failed"}[mode]
    assert got["state"] == expected and got["level"] != "green"


def test_summary_old_data_with_red_underneath_keeps_red_not_green(client, conn, pid):
    now = derive._utcnow()
    seed_ok(conn, pid, now)
    conn.execute("DELETE FROM quotas")
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('claude', 'daily', ?, 99, 100)", (iso(now),))
    conn.commit()
    q = items_by_id(client)["quotas"]
    assert q["state"] == "ok" and q["level"] == "red" and "claude" in q["reason"]


def test_summary_quota_is_worst_provider(client, conn, pid):
    now = derive._utcnow()
    seed_ok(conn, pid, now)
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('codex', 'monthly', ?, 75, 100)", (iso(now),))
    conn.commit()
    q = items_by_id(client)["quotas"]
    assert q["level"] == "yellow" and "codex" in q["reason"]


def test_summary_certs_without_links_is_na_even_with_old_cert_rows(client, conn):
    now = derive._utcnow()
    mark(conn, "tls", now)
    conn.execute("INSERT INTO certs (host, ts, not_after, days_left) VALUES ('old.example.org', ?, ?, 80)",
                 (iso(now), iso(now + timedelta(days=80))))
    conn.commit()
    c = items_by_id(client)["certificados"]
    assert c["state"] == "na" and c["level"] == "unknown"


def test_summary_certs_ignore_non_prod_and_non_https_and_archived(client, conn, pid):
    for url, env in (("http://a.example.org", "prod"), ("https://p.example.org", "preview")):
        conn.execute("INSERT INTO project_links (project_id, kind, url, env) VALUES (?, 'deploy', ?, ?)", (pid["alpha"], url, env))
    conn.commit()
    assert items_by_id(client)["certificados"]["state"] == "na"


def test_summary_cert_host_without_reading_is_unknown(client, conn, pid):
    now = derive._utcnow()
    mark(conn, "tls", now)
    conn.execute("INSERT INTO project_links (project_id, kind, url, env) VALUES (?, 'deploy', 'https://n.example.org', 'prod')",
                 (pid["alpha"],))
    conn.commit()
    c = items_by_id(client)["certificados"]
    assert c["state"] == "unknown" and c["level"] == "unknown"


def test_summary_cert_near_expiry_is_red(client, conn, pid):
    now = derive._utcnow()
    seed_ok(conn, pid, now)
    conn.execute("UPDATE certs SET not_after = ?, days_left = 3", (iso(now + timedelta(days=3)),))
    conn.commit()
    c = items_by_id(client)["certificados"]
    assert c["state"] == "ok" and c["level"] == "red" and "a.example.org" in c["reason"]


def test_summary_database_in_red_makes_item_red(client, conn, pid):
    now = derive._utcnow()
    seed_ok(conn, pid, now)
    conn.execute("UPDATE db_stats SET ok = 0, error = 'arquivo ausente'")
    conn.commit()
    b = items_by_id(client)["bancos"]
    assert b["level"] == "red" and "arquivo ausente" in b["reason"]


def test_summary_rule_off_is_na(client, conn, pid):
    seed_ok(conn, pid, derive._utcnow())
    client.put("/api/settings/thresholds", json={"network": {"enabled": False}, "backup": {"enabled": False}})
    by = items_by_id(client)
    assert by["rede"]["state"] == "na" and by["backup"]["state"] == "na"
    assert by["rede"]["level"] == "unknown"


def test_summary_rede_probe_down_is_red_with_fresh_state(client, conn, pid):
    now = derive._utcnow()
    seed_ok(conn, pid, now)
    t = add_target(conn)
    for k in (2, 1, 0):
        add_sample(conn, t, now - timedelta(seconds=k * 10), ok=0, latency=None, error="conexão recusada")
    r = items_by_id(client)["rede"]
    assert r["state"] == "ok" and r["level"] == "red" and "conexão recusada" in r["reason"]


def test_infra_has_network_block_and_keeps_old_keys(client, conn):
    d = client.get("/api/infra").json()
    for k in ("host", "services", "backups", "certs", "quotas", "docker", "deploys", "databases", "free_tiers", "dns",
              "terminal_web", "cofre"):
        assert k in d
    assert {"state", "level", "reason", "targets", "tailscale"} <= set(d["network"])


# ------------------------------------------------------------------ RAG / Hoje

def test_network_red_goes_to_today_and_server_health_not_to_projects(client, conn, pid):
    now = derive._utcnow()
    seed_ok(conn, pid, now)
    t = add_target(conn, label="Banco externo")
    for k in (2, 1, 0):
        add_sample(conn, t, now - timedelta(seconds=k * 10), ok=0, latency=None, error="tempo esgotado")
    today = client.get("/api/today").json()
    assert any("Rede em vermelho: Banco externo" in w for w in today["warnings"])
    assert today["network_alerts"][0]["label"] == "Banco externo"
    for p in today["active"]:                      # o projeto não cai por causa da rede
        assert "infra.network" not in p["rag_detail"]["operation"]["signals"]
        assert "rede" not in p["rag_detail"]["reason"].lower()
    h = derive.server_health(conn)
    assert h["state"] == "degraded" and h["network"]["level"] == "red"


def test_network_unknown_does_not_degrade_or_alert(client, conn):
    today = client.get("/api/today").json()
    assert today["network_alerts"] == []
    assert derive.server_health(conn)["network"]["level"] == "unknown"


# ------------------------------------------------------------------ retenção

def test_retention_thins_net_samples_per_target_and_day(conn, now):
    t = add_target(conn)
    old = now - timedelta(days=40)
    for h in range(5):
        add_sample(conn, t, old + timedelta(hours=h))
        add_ts_sample(conn, old + timedelta(hours=h))
    add_sample(conn, t, now - timedelta(days=1))
    add_sample(conn, t, now - timedelta(days=400))
    collect.thin_net_samples(conn, now)
    conn.commit()
    rows = conn.execute("SELECT target_id, ts FROM net_samples ORDER BY id").fetchall()
    old_rows = [r for r in rows if r["ts"] < iso(now - timedelta(days=30))]
    assert sorted(r["target_id"] is None for r in old_rows) == [False, True]      # 1 do alvo + 1 do Tailscale
    assert len(rows) == 3 and all(r["ts"] > iso(now - timedelta(days=365)) for r in rows)


def test_apply_retention_runs_thin_net(conn, now):
    t = add_target(conn)
    add_sample(conn, t, now - timedelta(days=500))
    collect.apply_retention(conn, now)
    assert conn.execute("SELECT COUNT(*) FROM net_samples").fetchone()[0] == 0


# ------------------------------------------------------------------ linkreg

def test_linkreg_add_list_remove(conn, pid, capsys):
    rec = linkreg.add_link(conn, "alpha", "https://a.example.org/", env="prod")
    assert rec["internal"] is False and rec["env"] == "prod"
    assert linkreg.list_links(conn, "alpha")[0]["url"] == "https://a.example.org/"
    with pytest.raises(RegError) as e:
        linkreg.add_link(conn, "alpha", "https://a.example.org/")
    assert e.value.status == 409
    assert linkreg.remove_link(conn, rec["id"]) and not linkreg.remove_link(conn, rec["id"])


def test_linkreg_internal_allows_loopback(conn, pid):
    assert linkreg.add_link(conn, "alpha", "https://127.0.0.1:8443/", internal=True)["internal"] is True


def test_linkreg_cli(conn, pid, capsys):
    assert linkreg.main(["add", "alpha", "https://cli.example.org", "--label", "cli"]) == 0
    assert "cli.example.org" in capsys.readouterr().out
    assert linkreg.main(["add", "alpha", "http://cli.example.org"]) == 2
    assert linkreg.main(["add", "nope", "https://cli.example.org"]) == 2
    assert linkreg.main(["list"]) == 0
    assert linkreg.main(["remove", "9999"]) == 1


# ------------------------------------------------------------------ sem sonda cadastrada

def test_tailscale_only_is_never_green(client, conn):
    """Spec do Hil: rede sem alvos = unknown/na, nunca verde (estado típico logo depois do deploy)."""
    now = derive._utcnow()
    mark(conn, "rede", now)
    add_ts_sample(conn, now)
    d = client.get("/api/network").json()
    assert d["state"] == "ok" and d["level"] == "unknown" and "nenhuma sonda cadastrada" in d["reason"]
    assert d["tailscale"]["level"] == "green"                      # o componente em si segue verde
    r = items_by_id(client)["rede"]
    assert r["level"] == "unknown" and "nenhuma sonda cadastrada" in r["reason"]
    assert client.get("/api/infra").json()["network"]["level"] == "unknown"
    h = derive.server_health(conn)
    assert h["network"]["level"] == "unknown" and h["signals"]["infra.network"]["level"] == "unknown"


def test_tailscale_only_red_still_surfaces(client, conn):
    now = derive._utcnow()
    mark(conn, "rede", now)
    add_ts_sample(conn, now, backend_state="Stopped", self_online=False)
    assert items_by_id(client)["rede"]["level"] == "red"


def test_disabled_targets_only_counts_as_no_probes(client, conn):
    now = derive._utcnow()
    mark(conn, "rede", now)
    add_ts_sample(conn, now)
    add_target(conn, enabled=0)
    assert items_by_id(client)["rede"]["level"] == "unknown"


def test_server_health_exposes_infra_network_signal(conn):
    h = derive.server_health(conn)
    assert set(h["signals"]) == {"infra.network"} and set(h["signals"]["infra.network"]) == {"level", "value", "reason"}
