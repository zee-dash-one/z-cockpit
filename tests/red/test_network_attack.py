"""Vermelhos da tarefa 15 (rede): SSRF no cadastro, DNS e retrato hostis, tempo, vazamento, permissões, concorrência."""

from __future__ import annotations

import json
import os
import random
import shutil
import socket
import sqlite3
import subprocess
import threading
import time
from datetime import timedelta
from pathlib import Path

import pytest

from server import collect, derive, netreg
from server.collectors import iso, rede
from server.collectors._util import read_snapshot
from server.db import connect
from server.dbreg import RegError
from tests.authkit import ALL, add_agent, bearer, local_mode  # noqa: F401  (local_mode é fixture)
from tests.blue.test_network_blue import items_by_id, seed_ok
from tests.netkit import (GOOD_TS, add_sample, add_target, add_ts_sample, fake_sources, mark, old_file, snap_reader,
                          tailscale_text)

OWNER = {"X-Actor": "hil"}
ROOT = Path(__file__).resolve().parent.parent.parent


def post(client, **body):
    return client.post("/api/network/targets", json={"label": "x", "kind": "tcp", "port": 443, **body}, headers=OWNER)


def count_targets(conn):
    return conn.execute("SELECT COUNT(*) FROM net_targets").fetchone()[0]


# ------------------------------------------------------------------ SSRF e entrada hostil no cadastro

BAD_HOSTS = [
    "localhost", "LOCALHOST", "foo.localhost", "localhost.", "127.0.0.1", "127.1", "2130706433", "0x7f000001",
    "0177.0.0.1", "0.0.0.0", "::1", "::", "169.254.169.254", "fe80::1", "::ffff:127.0.0.1", "::ffff:169.254.169.254", "::ffff:7f00:1", "::127.0.0.1", "2002:7f00:1::1",
    "2002:a9fe:a9fe::1",
    "224.0.0.1", "240.0.0.1", "file:///etc/passwd", "file://x", "http://x@y", "user:pw@host.example", "x@y.example",
    "a b.example", "a\x00b.example", "a\x1b[31mb.example", "\x1b[0m", "..", "a..b.example", "../etc/passwd",
    "ex%41mple.org", "[::1]", "a/b.example", "evil.example#@127.0.0.1", "1.2.3.4.5", "a\nb.example", "a\tb.example",
    "xn--.", "-bad.example", "bad-.example", "ех­ample.com", "пример.рф", "", " ", "x" * 300, ("a" * 64) + ".example",
    "fe80::1%eth0", "a.example:80", "http://example.org", "example.org/path", "example.org?x=1", " x.example",
]


@pytest.mark.parametrize("host", BAD_HOSTS)
def test_ssrf_and_hostile_hosts_refused_for_tcp(client, conn, host):
    r = post(client, host=host)
    assert r.status_code == 422, (host, r.status_code, r.text)
    assert count_targets(conn) == 0


@pytest.mark.parametrize("host", ["10.0.0.1", "93.184.216.34", "::1", "localhost", "169.254.169.254"])
def test_dns_kind_refuses_ip_literals_and_local_names(client, conn, host):
    r = client.post("/api/network/targets", json={"label": "x", "kind": "dns", "host": host}, headers=OWNER)
    assert r.status_code == 422 and count_targets(conn) == 0


@pytest.mark.parametrize("port", [0, 70000, 65536, -1, True, False, "443", 443.5, None, [443], {"p": 1}])
def test_bad_ports_refused(client, conn, port):
    assert post(client, host="example.org", port=port).status_code == 422
    assert count_targets(conn) == 0


@pytest.mark.parametrize("label", ["", " ", "x" * 81, "a\x00b", "a\x1b[31mb", "a\nb", 123, None, ["x"]])
def test_bad_labels_refused(client, conn, label):
    r = client.post("/api/network/targets", json={"label": label, "kind": "tcp", "host": "example.org", "port": 1},
                    headers=OWNER)
    assert r.status_code == 422 and count_targets(conn) == 0


@pytest.mark.parametrize("body", [
    {"label": "x", "kind": "tcp", "host": "example.org", "port": 1, "extra": 1},
    {"label": "x", "kind": "tcp", "host": "example.org", "port": 1, "id": 5},
    {"label": "x", "kind": "http", "host": "example.org", "port": 1},
    {"label": "x", "kind": "tcp", "host": "example.org", "port": 1, "enabled": "yes"},
    {"label": "x", "kind": "tcp", "host": 123, "port": 1},
    {"kind": "tcp", "host": "example.org", "port": 1},
])
def test_extra_wrong_type_and_missing_fields_are_422(client, conn, body):
    assert client.post("/api/network/targets", json=body, headers=OWNER).status_code == 422
    assert count_targets(conn) == 0


def test_patch_cannot_change_kind_or_add_fields_and_revalidates(client, conn):
    t = add_target(conn)
    assert client.patch(f"/api/network/targets/{t}", json={"kind": "dns"}, headers=OWNER).status_code == 422
    assert client.patch(f"/api/network/targets/{t}", json={"host": "127.0.0.1"}, headers=OWNER).status_code == 422
    assert client.patch(f"/api/network/targets/{t}", json={"port": 0}, headers=OWNER).status_code == 422
    assert client.patch(f"/api/network/targets/{t}", json={"host": None}, headers=OWNER).status_code == 422
    assert client.patch(f"/api/network/targets/{t}", json={"enabled": "no"}, headers=OWNER).status_code == 422
    row = conn.execute("SELECT * FROM net_targets WHERE id = ?", (t,)).fetchone()
    assert (row["kind"], row["host"], row["port"]) == ("tcp", "example.org", 443)


def test_twenty_first_target_is_409_through_api(client, conn):
    for i in range(20):
        assert post(client, host=f"h{i}.example.org").status_code == 201
    assert post(client, host="h20.example.org").status_code == 409
    assert count_targets(conn) == 20


def test_two_creates_at_nineteen_never_exceed_twenty(conn, tmp_path):
    for i in range(19):
        netreg.add_target(conn, label="x", kind="tcp", host=f"h{i}.example.org", port=80)
    results = []

    def go(i):
        c = connect()
        try:
            netreg.add_target(c, label="x", kind="tcp", host=f"n{i}.example.org", port=80)
            results.append("ok")
        except RegError as exc:
            results.append(exc.status)
        finally:
            c.close()

    ths = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    assert count_targets(conn) == 20 and results.count("ok") == 1


def test_no_handler_resolves_names_or_opens_sockets(client, conn, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("handler tocou a rede")

    monkeypatch.setattr(socket, "getaddrinfo", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket.socket, "connect", boom)
    t = post(client, host="example.org")
    assert t.status_code == 201
    tid = t.json()["id"]
    for method, url in (("get", "/api/network"), ("get", "/api/infra"), ("get", "/api/infra/summary"),
                        ("get", "/api/today"), ("post", f"/api/network/targets/{tid}/check"),
                        ("patch", f"/api/network/targets/{tid}"), ("delete", f"/api/network/targets/{tid}")):
        kw = {"json": {"label": "novo"}} if method == "patch" else {}
        assert getattr(client, method)(url, **kw).status_code in (200, 202), url


# ------------------------------------------------------------------ permissões

def writes(tid):
    return [("post", "/api/network/targets", {"json": {"label": "x", "kind": "tcp", "host": "example.org", "port": 1}}),
            ("patch", f"/api/network/targets/{tid}", {"json": {"label": "y"}}),
            ("delete", f"/api/network/targets/{tid}", {}),
            ("post", f"/api/network/targets/{tid}/check", {})]


def test_agent_with_all_grants_cannot_write(conn, client):
    tid = add_target(conn)
    tok = add_agent(conn, "tudo", [("projetos", None, ALL), ("servidor", None, ALL)])
    for method, url, kw in writes(tid):
        assert getattr(client, method)(url, headers=bearer(tok), **kw).status_code == 403, (method, url)
    assert count_targets(conn) == 1 and conn.execute("SELECT label FROM net_targets").fetchone()[0] == "t1"
    assert conn.execute("SELECT COUNT(*) FROM collect_requests").fetchone()[0] == 0


def test_non_owner_human_cannot_write(conn, client):
    tid = add_target(conn)
    for method, url, kw in writes(tid):
        assert getattr(client, method)(url, headers={"X-Actor": "alguem"}, **kw).status_code == 403


def test_no_session_is_401(conn, client, local_mode):  # noqa: F811
    tid = add_target(conn)
    for method, url, kw in writes(tid):
        assert getattr(client, method)(url, **kw).status_code == 401, (method, url)
    assert count_targets(conn) == 1


def test_agent_token_can_still_read(conn, client):
    tok = add_agent(conn, "leitor", [("projetos", None, ["editar"])])
    assert client.get("/api/network", headers=bearer(tok)).status_code == 200
    assert client.get("/api/infra/summary", headers=bearer(tok)).status_code == 200


def test_readonly_mode_blocks_target_writes(conn, client, monkeypatch):
    monkeypatch.setenv("COCKPIT_READONLY", "1")
    tid = add_target(conn)
    for method, url, kw in writes(tid):
        assert getattr(client, method)(url, **kw).status_code == 403


# ------------------------------------------------------------------ faixas

@pytest.mark.parametrize("patch", [
    {"latency_warn_ms": 500, "latency_danger_ms": 500}, {"latency_warn_ms": 900, "latency_danger_ms": 100},
    {"warn_failures": 3, "danger_failures": 3}, {"warn_failures": 5, "danger_failures": 2},
    {"latency_danger_ms": 3001}, {"stale_after_s": 60}, {"stale_after_s": 999999}, {"latency_warn_ms": 0},
    {"latency_warn_ms": "100"}, {"warn_failures": 1.5}, {"warn_failures": True}, {"stale_after_s": 300.5},
    {"nope": 1}, {"latency_warn_ms": -5}, {"latency_warn_ms": 1e12},
])
def test_threshold_put_invalid_is_422_and_saves_nothing(client, conn, patch):
    r = client.put("/api/settings/thresholds", json={"network": patch})
    assert r.status_code == 422, (patch, r.text)
    assert client.get("/api/settings/thresholds").json()["overrides"] == {}


def test_threshold_put_nan_and_inf_and_agent_refused(client, conn):
    for raw in ('{"network": {"latency_warn_ms": NaN}}', '{"network": {"latency_danger_ms": Infinity}}'):
        assert client.put("/api/settings/thresholds", content=raw, headers={"Content-Type": "application/json"}).status_code == 422
    tok = add_agent(conn, "tudo", [("servidor", None, ALL)])
    assert client.put("/api/settings/thresholds", json={"network": {"stale_after_s": 600}},
                      headers=bearer(tok)).status_code == 403


def test_user_threshold_is_the_only_source_of_levels(client, conn):
    """Faixa vem do usuário: com aviso 1 ms e perigo 2 ms, 5 ms é vermelho."""
    ts = derive._utcnow()
    mark(conn, "rede", ts)
    t = add_target(conn)
    add_sample(conn, t, ts, latency=5)
    client.put("/api/settings/thresholds", json={"network": {"latency_warn_ms": 1, "latency_danger_ms": 2}})
    assert next(x for x in client.get("/api/network").json()["targets"] if x["id"] == t)["level"] == "red"


# ------------------------------------------------------------------ sondas: DNS hostil, rebinding, tempo

GARBAGE = [None, [], "93.184.216.34", [1, 2], ["not-an-ip"], ["93.184.216.34\n"], [b"1.2.3.4"], {"a": 1},
           ["x" * 100], ["93.184.216.34"] * 1000, [None], [["1.2.3.4"]], 42, True, ["999.1.1.1"], [""]]


@pytest.mark.parametrize("answer", GARBAGE, ids=[repr(g)[:30] for g in GARBAGE])
@pytest.mark.parametrize("kind", ["tcp", "dns"])
def test_dns_garbage_is_a_failed_sample_not_a_crash(conn, now, answer, kind):
    t = add_target(conn, kind=kind, port=443 if kind == "tcp" else None)
    calls = []
    res = rede.run(conn, now=now, sources=fake_sources(resolve=lambda host: answer,
                                                       connect=lambda ip, p, to: calls.append(ip),
                                                       ts=lambda: (_ for _ in ()).throw(FileNotFoundError())))
    r = conn.execute("SELECT * FROM net_samples WHERE target_id = ?", (t,)).fetchone()
    assert r["ok"] == 0 and r["error"] and not calls and res.status == "ok"
    assert "1.2.3.4" not in r["error"] and "93.184" not in r["error"]


def test_resolver_exception_with_ip_in_message_does_not_leak(conn, now):
    t = add_target(conn)

    def bad_connect(ip, port, timeout):
        raise OSError(113, "No route to host 203.0.113.77")

    rede.run(conn, now=now, sources=fake_sources(connect=bad_connect))
    r = conn.execute("SELECT error FROM net_samples WHERE target_id = ?", (t,)).fetchone()
    assert "203.0.113" not in r["error"] and r["error"] == "sem rota"
    rede.run(conn, now=now + timedelta(seconds=61),
             sources=fake_sources(connect=lambda ip, p, to: (_ for _ in ()).throw(RuntimeError("segredo 10.1.2.3"))))
    e = conn.execute("SELECT error FROM net_samples WHERE target_id = ? ORDER BY id DESC", (t,)).fetchone()["error"]
    assert "10.1.2.3" not in e and "segredo" not in e


@pytest.mark.parametrize("answers", [["127.0.0.1"], ["::1"], ["169.254.169.254"], ["93.184.216.34", "127.0.0.1"],
                                     ["::ffff:127.0.0.1"], ["0.0.0.0"], ["fe80::1"]])
def test_dns_rebinding_to_local_address_is_refused_before_connect(conn, now, answers):
    t = add_target(conn)
    calls = []
    rede.run(conn, now=now, sources=fake_sources(resolve=lambda h: answers, connect=lambda *a: calls.append(a)))
    r = conn.execute("SELECT * FROM net_samples WHERE target_id = ?", (t,)).fetchone()
    assert r["ok"] == 0 and "recusado" in r["error"] and not calls


def test_ip_literal_in_db_edited_to_loopback_is_still_refused(conn, now):
    t = add_target(conn, host="127.0.0.1")           # editado direto no banco, fora da API
    calls = []
    rede.run(conn, now=now, sources={"net_connect": lambda *a: calls.append(a)})
    assert conn.execute("SELECT ok FROM net_samples WHERE target_id = ?", (t,)).fetchone()["ok"] == 0 and not calls


def test_default_path_refuses_loopback_even_with_a_listening_server(conn, now):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    t = add_target(conn, host="127.0.0.1", port=srv.getsockname()[1])
    rede.run(conn, now=now, sources={})
    srv.settimeout(0.2)
    with pytest.raises(OSError):
        srv.accept()                                  # nunca chegou conexão
    srv.close()
    assert conn.execute("SELECT ok FROM net_samples WHERE target_id = ?", (t,)).fetchone()["ok"] == 0


def test_connect_uses_the_validated_ip_without_second_resolution(conn, now):
    add_target(conn)
    resolved, connected = [], []
    rede.run(conn, now=now, sources=fake_sources(resolve=lambda h: resolved.append(h) or ["93.184.216.34"],
                                                 connect=lambda ip, p, to: connected.append((ip, p))))
    assert resolved == ["example.org"] and connected == [("93.184.216.34", 443)]


def test_target_that_never_answers_respects_timeout_and_collector_finishes(conn, now, monkeypatch):
    monkeypatch.setattr(rede, "TCP_TIMEOUT", 0.3)
    monkeypatch.setattr(rede, "TARGET_HARD_S", 2.0)
    t = add_target(conn)
    release = threading.Event()
    t0 = time.monotonic()
    res = rede.run(conn, now=now, sources=fake_sources(connect=lambda ip, p, to: release.wait(30)))
    took = time.monotonic() - t0
    release.set()
    r = conn.execute("SELECT * FROM net_samples WHERE target_id = ?", (t,)).fetchone()
    assert took < 2.5 and res.ok and r["ok"] == 0 and r["error"] == "tempo esgotado"


def test_resolver_that_hangs_is_bounded(conn, now, monkeypatch):
    monkeypatch.setattr(rede, "DNS_TIMEOUT", 0.3)
    t = add_target(conn, kind="dns", port=None)
    release = threading.Event()
    t0 = time.monotonic()
    rede.run(conn, now=now, sources=fake_sources(resolve=lambda h: release.wait(30)))
    release.set()
    assert time.monotonic() - t0 < 2.0
    assert conn.execute("SELECT error FROM net_samples WHERE target_id = ?", (t,)).fetchone()["error"] == "tempo esgotado"


def test_twenty_hung_targets_finish_in_parallel_within_deadline(conn, now, monkeypatch):
    monkeypatch.setattr(rede, "TCP_TIMEOUT", 0.3)
    monkeypatch.setattr(rede, "TARGET_HARD_S", 1.0)
    monkeypatch.setattr(rede, "DEADLINE_S", 2.0)
    for i in range(20):
        add_target(conn, label=f"t{i}", host=f"h{i}.example.org")
    release = threading.Event()
    t0 = time.monotonic()
    res = rede.run(conn, now=now, sources=fake_sources(connect=lambda ip, p, to: release.wait(30)))
    took = time.monotonic() - t0
    release.set()
    assert took < 4.0 and res.items >= 20
    assert conn.execute("SELECT COUNT(*) FROM net_samples WHERE ok = 0").fetchone()[0] == 20


def test_executor_survives_collector_that_raises(conn, now):
    add_target(conn)
    res = collect.execute("rede", now, fake_sources(resolve=lambda h: 1 / 0), timeout=5)
    assert res.status in ("ok", "failed")


def test_probe_exception_in_one_target_does_not_stop_the_others(conn, now):
    a, b = add_target(conn, label="a", host="a.example.org"), add_target(conn, label="b", host="b.example.org")

    def res(host):
        if host == "a.example.org":
            raise RuntimeError("boom")
        return ["93.184.216.34"]

    rede.run(conn, now=now, sources=fake_sources(resolve=res))
    rows = {r["target_id"]: r["ok"] for r in conn.execute("SELECT target_id, ok FROM net_samples")}
    assert rows[a] == 0 and rows[b] == 1


# ------------------------------------------------------------------ retrato do Tailscale hostil

BAD_SNAPSHOTS = [
    "", "not json", "[]", "null", "42", '"Running"', "{}",
    json.dumps({**GOOD_TS, "peers_total": True}), json.dumps({**GOOD_TS, "peers_online": True}),
    json.dumps({**GOOD_TS, "peers_total": 5, "peers_online": 6}), json.dumps({**GOOD_TS, "peers_total": -1}),
    json.dumps({**GOOD_TS, "peers_total": 1.5}), json.dumps({**GOOD_TS, "peers_total": "27"}),
    json.dumps({**GOOD_TS, "peers_total": 10**9, "peers_online": 1}),
    '{"backend_state": "Running", "self_online": true, "hostname": "h", "peers_total": NaN, "peers_online": 0}',
    json.dumps({**GOOD_TS, "backend_state": "Hacked"}), json.dumps({**GOOD_TS, "backend_state": None}),
    json.dumps({**GOOD_TS, "backend_state": ["Running"]}), json.dumps({**GOOD_TS, "self_online": "true"}),
    json.dumps({**GOOD_TS, "self_online": 1}), json.dumps({**GOOD_TS, "hostname": "a b"}),
    json.dumps({**GOOD_TS, "hostname": "a\nb"}), json.dumps({**GOOD_TS, "hostname": "\x1b[31mred"}),
    json.dumps({**GOOD_TS, "hostname": "x" * 200}), json.dumps({**GOOD_TS, "hostname": ""}),
    json.dumps({**GOOD_TS, "hostname": "100.64.0.1/../x"}), json.dumps({**GOOD_TS, "hostname": 7}),
    "[" * 50000, '{"a":' * 20000,
]


@pytest.mark.parametrize("text", BAD_SNAPSHOTS, ids=[repr(s)[:28] for s in BAD_SNAPSHOTS])
def test_malformed_snapshot_is_failed_never_ok(conn, now, text):
    res = rede.run(conn, now=now, sources={"tailscale_snapshot": snap_reader(text)})
    rows = conn.execute("SELECT * FROM net_samples WHERE target_id IS NULL").fetchall()
    assert len(rows) == 1 and rows[0]["ok"] == 0 and rows[0]["detail"] is None
    assert "100.64" not in (rows[0]["error"] or "") and "\x1b" not in (rows[0]["error"] or "")
    assert res.status == "ok" or res.status == "unavailable"


def test_malformed_snapshot_shows_as_failed_in_api(client, conn):
    mark(conn, "rede", derive._utcnow())
    rede.run(conn, now=derive._utcnow(), sources={"tailscale_snapshot": snap_reader("lixo")})
    ts = client.get("/api/network").json()["tailscale"]
    assert ts["state"] == "failed" and ts["level"] == "unknown" and ts["peers_total"] is None
    assert items_by_id(client)["rede"]["level"] != "green"


def test_snapshot_with_extra_keys_only_allowed_fields_survive(conn, client, caplog):
    peers = {"nodekey:SECRET": {"HostName": "laptop-do-fulano", "TailscaleIPs": ["100.101.102.103"], "Online": True}}
    raw = json.dumps({**GOOD_TS, "Peer": peers, "TailscaleIPs": ["100.64.0.1"], "AuthURL": "https://login.example/x",
                      "extra": {"a": "peer-secret-name"}, "Self": {"PublicKey": "mkey:abc"}})
    mark(conn, "rede", derive._utcnow())
    with caplog.at_level("DEBUG"):
        rede.run(conn, now=derive._utcnow(), sources={"tailscale_snapshot": snap_reader(raw)})
        bodies = [json.dumps(client.get(u).json()) for u in ("/api/network", "/api/infra", "/api/infra/summary",
                                                            "/api/today", "/api/collect/status")]
    dump = json.dumps([dict(r) for r in conn.execute("SELECT * FROM net_samples")]) + \
        json.dumps([dict(r) for r in conn.execute("SELECT * FROM collector_runs")]) + " ".join(bodies) + caplog.text
    for secret in ("100.101.102.103", "100.64.0.1", "laptop-do-fulano", "nodekey", "SECRET", "login.example",
                   "peer-secret-name", "mkey"):
        assert secret not in dump, secret
    assert client.get("/api/network").json()["tailscale"]["peers_online"] == 12


def test_stale_snapshot_file_makes_no_row_and_goes_stale(conn, client, tmp_path, monkeypatch):
    d = tmp_path / "host"
    d.mkdir()
    f = d / "tailscale.json"
    f.write_text(tailscale_text())
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(d))
    old_file(f, 3600)
    res = rede.run(conn, now=derive._utcnow(), sources={})
    assert conn.execute("SELECT COUNT(*) FROM net_samples").fetchone()[0] == 0
    assert res.status == "unavailable" and any("ausente ou velho" in w for w in res.warnings)
    mark(conn, "rede", derive._utcnow(), ok=0)
    assert items_by_id(client)["rede"]["level"] != "green"


def test_green_tailscale_sample_ages_into_stale(client, conn):
    now = derive._utcnow()
    mark(conn, "rede", now)
    add_ts_sample(conn, now - timedelta(seconds=1200))
    ts = client.get("/api/network").json()["tailscale"]
    assert ts["state"] == "stale" and ts["level"] == "unknown"
    assert items_by_id(client)["rede"]["state"] == "stale"


def test_symlink_giant_and_fifo_snapshots_are_refused(conn, now, tmp_path, monkeypatch):
    d = tmp_path / "host"
    d.mkdir()
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(d))
    secret = tmp_path / "secret.json"
    secret.write_text(tailscale_text())
    (d / "tailscale.json").symlink_to(secret)
    assert rede.run(conn, now=now, sources={}).status == "unavailable"
    (d / "tailscale.json").unlink()
    (d / "tailscale.json").write_text(" " * 300_000 + tailscale_text())
    assert rede.run(conn, now=now, sources={}).status == "unavailable"
    (d / "tailscale.json").unlink()
    os.mkfifo(d / "tailscale.json")
    assert rede.run(conn, now=now, sources={}).status == "unavailable"
    assert conn.execute("SELECT COUNT(*) FROM net_samples").fetchone()[0] == 0


# ------------------------------------------------------------------ filtro jq do host-snapshot.sh (fronteira de privacidade)

def _jq_filter() -> str:
    text = (ROOT / "deploy" / "bin" / "host-snapshot.sh").read_text(encoding="utf-8")
    start = text.index("TS_FILTER='") + len("TS_FILTER='")
    return text[start:text.index("\n'", start)]


@pytest.mark.skipif(shutil.which("jq") is None, reason="jq ausente")
class TestJqFilter:
    def run(self, doc, tmp_path):
        f = tmp_path / "f.jq"
        f.write_text(_jq_filter())
        return subprocess.run(["jq", "-ec", "-f", str(f)], input=json.dumps(doc) if not isinstance(doc, str) else doc,
                              capture_output=True, text=True, timeout=10)

    def test_only_safe_fields_leave_the_pipe(self, tmp_path):
        doc = {"BackendState": "Running", "AuthURL": "https://login.example/secret", "TailscaleIPs": ["100.64.0.1"],
               "Self": {"Online": True, "HostName": "z-server-01", "PublicKey": "nodekey:SELF", "TailscaleIPs": ["100.64.0.1"]},
               "Peer": {"nodekey:AAA": {"HostName": "laptop-fulano", "TailscaleIPs": ["100.64.0.2"], "Online": True},
                        "nodekey:BBB": {"HostName": "phone-sicrano", "TailscaleIPs": ["100.64.0.3"], "Online": False}},
               "User": {"1": {"LoginName": "pessoa@example.org"}}, "CertDomains": ["x.ts.net"]}
        p = self.run(doc, tmp_path)
        assert p.returncode == 0, p.stderr
        out = json.loads(p.stdout)
        assert out == {"v": 1, "backend_state": "Running", "self_online": True, "hostname": "z-server-01",
                       "peers_total": 2, "peers_online": 1}
        for secret in ("100.64", "nodekey", "laptop", "phone", "login.example", "pessoa", "ts.net"):
            assert secret not in p.stdout

    def test_output_is_accepted_by_the_collector_parser(self, tmp_path):
        p = self.run({"BackendState": "Running", "Self": {"Online": True, "HostName": "h1"}, "Peer": {}}, tmp_path)
        assert rede.parse_tailscale(p.stdout)["hostname"] == "h1"

    @pytest.mark.parametrize("doc", [{"BackendState": "Weird"}, {}, {"BackendState": None}, [], "not json", ""])
    def test_bad_input_fails_so_old_file_is_kept(self, doc, tmp_path):
        assert self.run(doc, tmp_path).returncode != 0

    @pytest.mark.parametrize("peer", [None, [], "x", 5, {"a": 1}, {"a": None}])
    def test_odd_peer_shapes_do_not_crash_or_leak(self, peer, tmp_path):
        p = self.run({"BackendState": "NeedsLogin", "Self": None, "Peer": peer}, tmp_path)
        assert p.returncode == 0, p.stderr
        out = json.loads(p.stdout)
        assert out["self_online"] is False and out["peers_online"] <= out["peers_total"]

    def test_hostile_hostname_is_replaced(self, tmp_path):
        p = self.run({"BackendState": "Running", "Self": {"Online": True, "HostName": "a b\x1b[0m/../100.64.0.1"}}, tmp_path)
        assert json.loads(p.stdout)["hostname"] == "desconhecido"

    def test_script_syntax_and_write_pattern(self):
        assert subprocess.run(["sh", "-n", str(ROOT / "deploy" / "bin" / "host-snapshot.sh")]).returncode == 0
        text = (ROOT / "deploy" / "bin" / "host-snapshot.sh").read_text()
        assert "runuser -u melchior -- tailscale status --json" in text and "tailscale.json" in text
        assert "> \"$OUT/tailscale" not in text         # o JSON bruto nunca é redirecionado direto para o disco


# ------------------------------------------------------------------ vazamento geral

def test_no_ip_or_peer_name_in_any_response_log_or_row(conn, client, caplog):
    now = derive._utcnow()
    mark(conn, "rede", now)
    t = add_target(conn, label="Meu alvo")
    secrets = ["203.0.113.50", "198.51.100.7", "peer-oculto", "nodekey:K"]

    def connect(ip, port, timeout):
        raise OSError(111, f"Connection refused by {secrets[0]} ({secrets[2]})")

    raw = json.dumps({**GOOD_TS, "Peer": {secrets[3]: {"HostName": secrets[2], "TailscaleIPs": [secrets[1]]}}})
    with caplog.at_level("DEBUG"):
        rede.run(conn, now=now, sources=fake_sources(resolve=lambda h: [secrets[0]], connect=connect,
                                                     ts=raw))
        collect.record_run(conn, "rede", now, now, collect.CollectResult(status="ok"))
        urls = ["/api/network", "/api/infra", "/api/infra/summary", "/api/today", "/api/collect/status",
                f"/api/network/targets/{t}/check"]
        bodies = [client.get(u).text if not u.endswith("check") else client.post(u).text for u in urls]
    dump = "".join(bodies) + caplog.text + json.dumps([dict(r) for r in conn.execute("SELECT * FROM net_samples")]) + \
        json.dumps([dict(r) for r in conn.execute("SELECT * FROM collector_runs")]) + \
        json.dumps([dict(r) for r in conn.execute("SELECT * FROM events")])
    for s in secrets:
        assert s not in dump, s


# ------------------------------------------------------------------ relógio, banco travado, concorrência

def test_sample_from_the_future_is_stale_not_fresh(client, conn):
    now = derive._utcnow()
    mark(conn, "rede", now)
    t = add_target(conn)
    add_sample(conn, t, now + timedelta(hours=5))
    add_ts_sample(conn, now + timedelta(days=2))
    d = client.get("/api/network").json()
    item = d["targets"][0]
    assert item["state"] == "stale" and item["level"] == "unknown" and "relógio" in item["reason"]
    assert d["tailscale"]["state"] == "stale"
    rede_item = items_by_id(client)["rede"]
    assert rede_item["state"] == "stale" and rede_item["level"] != "green"


def test_small_clock_skew_is_tolerated(client, conn):
    now = derive._utcnow()
    mark(conn, "rede", now)
    add_ts_sample(conn, now + timedelta(seconds=30))
    assert client.get("/api/network").json()["tailscale"]["state"] == "ok"


def test_future_collector_run_is_stale_in_every_item(client, conn, pid):
    now = derive._utcnow()
    seed_ok(conn, pid, now)
    conn.execute("UPDATE collector_runs SET started_at = ?, ended_at = ?", (iso(now + timedelta(days=3)),) * 2)
    conn.commit()
    for i in items_by_id(client).values():
        assert i["state"] in ("stale", "na") and i["level"] != "green", i


def test_collector_runs_again_after_clock_goes_back(conn, now):
    conn.execute("INSERT INTO collector_runs (collector, started_at, ended_at, ok) VALUES ('rede', ?, ?, 1)",
                 (iso(now + timedelta(days=1)),) * 2)
    conn.commit()
    assert collect.is_due(conn, "rede", now)
    t = add_target(conn)
    rede.run(conn, now=now, sources=fake_sources(ts=tailscale_text()))
    assert conn.execute("SELECT COUNT(*) FROM net_samples WHERE target_id = ?", (t,)).fetchone()[0] == 1


def locked_db():
    c = sqlite3.connect(os.environ["COCKPIT_DB"], timeout=0.1)
    c.execute("BEGIN EXCLUSIVE")
    return c


def test_locked_database_collector_fails_fast_and_api_answers_503(conn, client, now):
    add_target(conn)
    other = locked_db()
    try:
        t0 = time.monotonic()
        res = collect.execute("rede", now, fake_sources(ts=tailscale_text()), timeout=10)
        assert res.status == "failed" and time.monotonic() - t0 < 5
        assert client.post("/api/network/targets", json={"label": "x", "kind": "tcp", "host": "n.example.org",
                                                        "port": 1}, headers=OWNER).status_code == 503
        assert client.delete("/api/network/targets/1", headers=OWNER).status_code == 503
        assert client.post("/api/network/targets/1/check", headers=OWNER).status_code == 503
        assert client.get("/api/network").status_code == 200          # leitura segue (WAL)
        assert client.get("/api/infra/summary").status_code == 200
    finally:
        other.rollback()
        other.close()


def test_two_simultaneous_checks_create_one_request(conn, client):
    tid = add_target(conn)
    out = []

    def go():
        out.append(client.post(f"/api/network/targets/{tid}/check", headers=OWNER).json())

    ths = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    assert len({o["id"] for o in out}) == 1 and sum(1 for o in out if not o["deduped"]) == 1
    assert conn.execute("SELECT COUNT(*) FROM collect_requests WHERE state = 'requested'").fetchone()[0] == 1


def test_two_executors_claim_a_check_only_once(conn, now):
    tid = add_target(conn)
    conn.execute("INSERT INTO collect_requests (collector, net_target_id, requested_by) VALUES ('rede', ?, 'hil')", (tid,))
    conn.commit()
    calls = []
    src = fake_sources(connect=lambda ip, p, to: calls.append(1))

    def go():
        c = connect()
        try:
            collect.process_requests(c, now, src, 10)
        finally:
            c.close()

    ths = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    assert len(calls) == 1
    assert conn.execute("SELECT state FROM collect_requests").fetchone()["state"] == "done"


def test_check_for_target_deleted_meanwhile_fails_cleanly(conn, now):
    tid = add_target(conn)
    conn.execute("INSERT INTO collect_requests (collector, net_target_id, requested_by) VALUES ('rede', ?, 'hil')", (tid,))
    conn.commit()
    conn.execute("DELETE FROM net_targets")          # CASCADE apaga o pedido junto
    conn.commit()
    assert collect.process_requests(conn, now, {}, 5) == []


def test_check_for_target_disabled_meanwhile_fails_cleanly(conn, now):
    tid = add_target(conn)
    conn.execute("INSERT INTO collect_requests (collector, net_target_id, requested_by) VALUES ('rede', ?, 'hil')", (tid,))
    conn.execute("UPDATE net_targets SET enabled = 0")
    conn.commit()
    collect.process_requests(conn, now, fake_sources(), 5)
    r = conn.execute("SELECT state, error FROM collect_requests").fetchone()
    assert r["state"] == "failed" and "desligado" in r["error"]


def test_deleting_target_mid_probe_does_not_crash_collector(conn, now):
    t = add_target(conn)

    def connect(ip, port, timeout):
        c = connect_db()
        c.execute("DELETE FROM net_targets")
        c.commit()
        c.close()

    connect_db = connect_fn()
    res = collect.execute("rede", now, fake_sources(connect=connect), timeout=10)
    assert res.status in ("ok", "failed")                  # nunca exceção solta; FK impede amostra órfã
    assert conn.execute("SELECT COUNT(*) FROM net_samples WHERE target_id = ?", (t,)).fetchone()[0] == 0


def connect_fn():
    from server.db import connect as _c

    return _c


# ------------------------------------------------------------------ InfraPulse: invariante em todas as combinações

COLLECTORS = {"rede": "rede", "backups": "backup", "sqlite": "bancos", "tls": "certificados", "quotas": "quotas"}


def test_summary_invariant_never_green_unless_ok_over_random_combinations(client, conn, pid):
    rng = random.Random(15)
    now = derive._utcnow()
    for _ in range(40):
        for t in ("collector_runs", "net_samples", "backups", "quotas", "certs", "db_stats", "databases",
                  "project_links", "net_targets"):
            conn.execute(f"DELETE FROM {t}")
        conn.commit()
        seed_ok(conn, pid, now)
        for name in COLLECTORS:
            mode = rng.choice(["ok", "never", "stale", "failed", "future"])
            conn.execute("DELETE FROM collector_runs WHERE collector = ?", (name,))
            if mode == "stale":
                mark(conn, name, now - timedelta(days=9))
            elif mode == "failed":
                mark(conn, name, now, ok=0, error="x")
            elif mode == "future":
                mark(conn, name, now + timedelta(days=9))
            elif mode == "ok":
                mark(conn, name, now)
        if rng.random() < 0.4:
            conn.execute("DELETE FROM net_samples")
        if rng.random() < 0.4:
            conn.execute("DELETE FROM quotas")
        if rng.random() < 0.3:
            conn.execute("DELETE FROM backups")
        if rng.random() < 0.3:
            conn.execute("DELETE FROM certs")
        if rng.random() < 0.3:
            conn.execute("DELETE FROM db_stats")
        if rng.random() < 0.3:
            conn.execute("DELETE FROM project_links")
        conn.commit()
        for it in client.get("/api/infra/summary").json()["items"]:
            assert it["state"] in ("ok", "unknown", "stale", "failed", "na")
            assert it["level"] in ("green", "yellow", "red", "unknown")
            if it["state"] != "ok":
                assert it["level"] != "green", it
            if it["state"] == "na":
                assert it["level"] == "unknown"
            assert it["reason"]


def test_pulse_item_builder_rejects_unknown_state_and_caps_green():
    from server.api_infra import pulse_item

    for state in ("unknown", "stale", "failed", "na"):
        assert pulse_item("x", "X", state, "green", "r", None, None, "#/x")["level"] != "green"
    assert pulse_item("x", "X", "ok", "green", "r", "t", 1, "#/x")["level"] == "green"
    assert pulse_item("x", "X", "ok", "bogus", "r", None, None, "#/x")["level"] == "unknown"
    with pytest.raises(ValueError):
        pulse_item("x", "X", "fresh", "green", "r", None, None, "#/x")


def test_summary_with_corrupt_rows_does_not_crash(client, conn, pid):
    now = derive._utcnow()
    seed_ok(conn, pid, now)
    conn.execute("UPDATE certs SET not_after = 'lixo'")
    conn.execute("UPDATE net_samples SET detail = '{{{', ts = 'ontem'")
    conn.execute("UPDATE quotas SET used = NULL, lim = 0")
    conn.execute("UPDATE backups SET ts = 'x'")
    conn.commit()
    r = client.get("/api/infra/summary")
    assert r.status_code == 200
    assert all(i["level"] != "green" or i["state"] == "ok" for i in r.json()["items"])
    assert client.get("/api/network").status_code == 200 and client.get("/api/today").status_code == 200


# ------------------------------------------------------------------ linkreg hostil

@pytest.mark.parametrize("url", [
    "http://a.example.org", "file:///etc/passwd", "ftp://a.example.org", "https://user:pw@a.example.org",
    "https://@a.example.org", "https://a.example.org:99999", "https://a.example.org:abc", "https://",
    "https://localhost", "https://LOCALHOST:8443", "https://x.localhost", "https://127.0.0.1", "https://[::1]/",
    "https://169.254.169.254/latest", "https://0.0.0.0", "https://a b.example.org", "https://a\x00.example.org",
    "https://a.example.org/\x1b[31m", "", "x" * 3000, "//a.example.org", "a.example.org",
])
def test_linkreg_refuses_hostile_urls(conn, pid, url):
    from server import linkreg

    with pytest.raises(RegError):
        linkreg.add_link(conn, "alpha", url)
    assert conn.execute("SELECT COUNT(*) FROM project_links").fetchone()[0] == 0


@pytest.mark.parametrize("url", ["https://user:pw@a.example.org", "http://a.example.org", "file:///x", "https://a b.example"])
def test_linkreg_internal_flag_does_not_relax_scheme_or_credentials(conn, pid, url):
    from server import linkreg

    with pytest.raises(RegError):
        linkreg.add_link(conn, "alpha", url, internal=True)


def test_linkreg_bad_slug_env_kind(conn, pid):
    from server import linkreg

    for kw in ({"slug": "../x"}, {"slug": "Alpha"}, {"slug": "alpha", "env": "staging"}, {"slug": "alpha", "kind": "x"},
               {"slug": "nope"}):
        slug = kw.pop("slug")
        with pytest.raises(RegError):
            linkreg.add_link(conn, slug, "https://ok.example.org", **kw)
