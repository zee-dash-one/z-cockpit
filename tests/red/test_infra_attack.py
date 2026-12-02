"""Vermelhos da tarefa 04: ataque e cenários inusitados contra infra, conhecimento e eventos."""

from __future__ import annotations

import json
import os
import time
from datetime import timedelta

import pytest

from server import derive
from server.collectors import infra, iso, knowledge
from server.collectors._util import redact
from tests.blue.test_collectors_blue import mark_run
from tests.blue.test_infra_blue import GOOD, snap
from tests.blue.test_knowledge_blue import put
from tests.conftest import add_access


def sample(conn):
    return conn.execute("SELECT * FROM infra_samples ORDER BY id DESC LIMIT 1").fetchone()


# ---------------------------------------------------------------- snapshot

def test_snapshot_503_is_unavailable_not_crash(conn, now):
    res = infra.run(conn, now=now, sources=snap({"error": "metrics_unavailable"}, 503))
    assert res.status == "unavailable" and sample(conn)["ok"] == 0


@pytest.mark.parametrize("raw", [b"", b"not json", b"{", b"[1,2,3]", b'"str"', b"null", b"\xff\xfe\x00bad",
                                 b"[" * 200_000])
def test_snapshot_invalid_json_fails_cleanly(conn, now, raw):
    res = infra.run(conn, now=now, sources=snap(raw))
    assert res.status == "unavailable" and sample(conn)["ok"] == 0 and sample(conn)["cpu_percent"] is None


def test_snapshot_10mb_response_rejected(conn, now):
    res = infra.run(conn, now=now, sources=snap(b" " * (10 * 1024 * 1024)))
    assert res.status == "unavailable" and "256 KB" in res.error
    assert sample(conn)["ok"] == 0


def test_snapshot_exactly_over_limit_by_one_byte(conn, now):
    body = json.dumps(GOOD).encode()
    pad = b" " * (infra.MAX_BODY + 1 - len(body))
    assert infra.run(conn, now=now, sources=snap(body + pad)).status == "unavailable"


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity"])
def test_snapshot_nan_infinity_become_null(conn, now, literal):
    raw = ('{"schema":1,"cpu_percent":%s,"memory":{"percent":%s},"uptime_seconds":%s,'
           '"disks":{"a":{"percent":%s,"total":%s}}}' % ((literal,) * 5)).encode()
    res = infra.run(conn, now=now, sources=snap(raw))
    r = sample(conn)
    assert res.ok and r["cpu_percent"] is None and r["mem_percent"] is None and r["uptime_s"] is None
    assert json.loads(r["disks_json"])["a"] == {"total": None, "available": None, "used": None, "percent": None}


@pytest.mark.parametrize("pct", [-1, -0.001, 100.01, 1e308, 10 ** 400, 1e999])
def test_snapshot_percent_out_of_range_becomes_null(conn, now, pct):
    raw = json.dumps({"schema": 1, "cpu_percent": pct, "memory": {"percent": pct},
                      "disks": {"d": {"percent": pct}}}).replace("Infinity", "1e999").encode()
    assert infra.run(conn, now=now, sources=snap(raw)).ok
    r = sample(conn)
    assert r["cpu_percent"] is None and r["mem_percent"] is None
    assert json.loads(r["disks_json"])["d"]["percent"] is None


def test_snapshot_boundary_percent_0_and_100_kept(conn, now):
    infra.run(conn, now=now, sources=snap({"schema": 1, "cpu_percent": 0, "memory": {"percent": 100}}))
    assert sample(conn)["cpu_percent"] == 0 and sample(conn)["mem_percent"] == 100


def test_snapshot_disks_null_and_null_entries(conn, now):
    infra.run(conn, now=now, sources=snap({"schema": 1, "disks": None}))
    assert sample(conn)["disks_json"] is None
    infra.run(conn, now=now, sources=snap({"schema": 1, "disks": {"data": None, "x": 5, "y": [], "z": "s"}}))
    assert json.loads(sample(conn)["disks_json"]) == {"data": None, "x": None, "y": None, "z": None}


def test_snapshot_schema_2_warns(conn, now):
    res = infra.run(conn, now=now, sources=snap({**GOOD, "schema": 2}))
    assert res.ok and res.warnings and sample(conn)["ok"] == 1
    res = infra.run(conn, now=now, sources=snap({k: v for k, v in GOOD.items() if k != "schema"}))
    assert res.ok and res.warnings


def test_snapshot_swapped_types_never_crash(conn, now):
    bad = {"schema": "1", "cpu_percent": "12", "cpu_count": [], "memory": [1], "disks": [],
           "uptime_seconds": {"a": 1}, "services": ["a"]}
    assert infra.run(conn, now=now, sources=snap(bad)).ok
    r = sample(conn)
    assert (r["cpu_percent"], r["mem_percent"], r["disks_json"], r["uptime_s"], r["services_json"]) == (None,) * 5
    bad2 = {"schema": 1, "cpu_percent": True, "memory": {"percent": False}, "uptime_seconds": True,
            "services": {"a": "yes", "b": 1, 5: True, "c": None, "d": True}}
    assert infra.run(conn, now=now, sources=snap(bad2)).ok
    r = sample(conn)
    assert r["cpu_percent"] is None and r["mem_percent"] is None and r["uptime_s"] is None
    assert json.loads(r["services_json"]) == {"a": None, "b": None, "c": None, "d": True, "5": True}


def test_snapshot_huge_uptime_and_ints_do_not_overflow_sqlite(conn, now):
    raw = ('{"schema":1,"uptime_seconds":%s,"cpu_percent":1}' % ("9" * 400)).encode()
    assert infra.run(conn, now=now, sources=snap(raw)).ok
    assert sample(conn)["uptime_s"] is None


def test_snapshot_many_and_giant_names_are_capped(conn, now):
    disks = {("d" * 300 + str(i)): {"percent": 1} for i in range(500)}
    infra.run(conn, now=now, sources=snap({"schema": 1, "disks": disks}))
    got = json.loads(sample(conn)["disks_json"])
    assert len(got) <= infra.MAX_DISKS and all(len(k) <= infra.NAME_MAX for k in got)


def test_snapshot_control_chars_in_names_stripped(conn, now):
    infra.run(conn, now=now, sources=snap({"schema": 1, "services": {"a\x1b[31mb\x00": True}}))
    names = list(json.loads(sample(conn)["services_json"]))
    assert names == ["ab"]


def test_snapshot_timeout_and_connection_errors(conn, now):
    def timeout(url, t):
        raise TimeoutError("lento")

    def refused(url, t):
        raise ConnectionRefusedError("token=SEGREDO123 recusado")

    for f in (timeout, refused):
        res = infra.run(conn, now=now, sources={"infra_fetch": f, "infra_url": "http://127.0.0.1:9087/snapshot"})
        assert res.status == "unavailable" and "SEGREDO123" not in (res.error or "")
        assert sample(conn)["ok"] == 0


def test_snapshot_non_bytes_body_or_odd_status(conn, now):
    ok_url = "http://127.0.0.1:9087/snapshot"
    assert infra.run(conn, now=now, sources={"infra_fetch": lambda u, t: (200, "texto"), "infra_url": ok_url}).status == "unavailable"
    assert infra.run(conn, now=now, sources={"infra_fetch": lambda u, t: ("x", b"{}"), "infra_url": ok_url}).status == "unavailable"
    assert infra.run(conn, now=now, sources={"infra_fetch": lambda u, t: (302, b"{}"), "infra_url": ok_url}).status == "unavailable"


@pytest.mark.parametrize("url", [
    "http://example.com/snapshot", "http://10.0.0.5:9087/snapshot", "http://192.168.1.10/s", "http://169.254.169.254/",
    "http://0.0.0.0:9087/s", "https://127.0.0.1:9087/s", "file:///etc/passwd", "ftp://127.0.0.1/", "http://localhost.evil.com/s",
    "http://127.0.0.1.evil.com/s", "http://user:pw@127.0.0.1:9087/s", "http://127.0.0.1@evil.com/", "http://[::ffff:8.8.8.8]/",
    "", "http://", "http://127.0.0.1:99999999/s", "http://127.0.0.1/\r\nHost: x", "gopher://127.0.0.1/", "http://2130706433.evil/",
])
def test_snapshot_url_outside_loopback_refused_without_request(conn, now, url):
    calls = []
    res = infra.run(conn, now=now, sources={"infra_fetch": lambda u, t: calls.append(u) or (200, b"{}"), "infra_url": url})
    assert res.status == "unavailable" and calls == []
    assert "pw@" not in (res.error or "")


def test_snapshot_url_env_outside_loopback_refused(conn, now, monkeypatch):
    monkeypatch.setenv("COCKPIT_ZLAB_SNAPSHOT_URL", "http://8.8.8.8/snapshot")
    calls = []
    res = infra.run(conn, now=now, sources={"infra_fetch": lambda u, t: calls.append(u) or (200, b"{}")})
    assert res.status == "unavailable" and "recusada" in res.error and calls == []


@pytest.mark.parametrize("url", ["http://127.0.0.1:9087/snapshot", "http://127.5.5.5/s", "http://[::1]:9087/s", "http://localhost/s"])
def test_loopback_urls_accepted(url):
    assert infra.validate_url(url).startswith("http://")


def test_real_fetch_does_not_follow_redirect_or_use_proxy(monkeypatch):
    import http.server as hs
    import threading

    hits = []

    class H(hs.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            if self.path == "/redir":
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:1/x")
                self.end_headers()
            else:
                body = b"x" * 400_000
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = hs.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        status, body = infra._real_fetch(base + "/redir", 2)
        assert status == 302
        status, body = infra._real_fetch(base + "/big", 2)
        assert status == 200 and len(body) == infra.MAX_BODY + 1       # lê no máximo limite+1
    finally:
        srv.shutdown()


# ---------------------------------------------------------------- cert, backup

def test_cert_expired_in_past_negative_days_red_no_crash(client, conn, now, monkeypatch):
    monkeypatch.setattr(derive, "_utcnow", lambda: now)
    mark_run(conn, "tls", now)
    conn.execute("INSERT INTO certs (host, ts, not_after, days_left) VALUES ('velho.example',?,?,?)",
                 (iso(now), iso(now - timedelta(days=40)), 0))
    conn.execute("INSERT INTO certs (host, ts, not_after, days_left) VALUES ('lixo.example',?,?,?)",
                 (iso(now), "isto-nao-e-data", -5))
    conn.commit()
    certs = {c["host"]: c for c in client.get("/api/infra").json()["certs"]}
    assert certs["velho.example"]["days_left"] == -40 and certs["velho.example"]["level"] == "red"
    assert "vencido" in certs["velho.example"]["reason"]
    assert certs["lixo.example"]["days_left"] == -5 and certs["lixo.example"]["level"] == "red"


def test_cert_far_future_year_9999_no_overflow(client, conn, now, monkeypatch):
    monkeypatch.setattr(derive, "_utcnow", lambda: now)
    mark_run(conn, "tls", now)
    conn.execute("INSERT INTO certs (host, ts, not_after, days_left) VALUES ('x.example',?,?,?)",
                 (iso(now), "9999-12-31T23:59:59Z", 3000000))
    conn.commit()
    c = client.get("/api/infra").json()["certs"][0]
    assert c["level"] == "green"


def test_backup_mtime_in_future_is_flagged_not_green(client, conn, now, monkeypatch):
    monkeypatch.setattr(derive, "_utcnow", lambda: now)
    mark_run(conn, "backups", now)
    conn.execute("INSERT INTO backups (service, ts, path, size, ok) VALUES ('alpha',?,?,?,1)",
                 (iso(now + timedelta(days=365)), "alpha.db", 5))
    conn.commit()
    b = client.get("/api/infra").json()["backups"][0]
    assert b["level"] == "yellow" and "futuro" in b["reason"] and b["value"]["age_days"] == 0.0


def test_backup_small_clock_skew_still_green(conn, now):
    mark_run(conn, "backups", now)
    conn.execute("INSERT INTO backups (service, ts, path, size, ok) VALUES ('alpha',?,?,?,1)",
                 (iso(now + timedelta(seconds=30)), "a", 5))
    conn.commit()
    assert derive.backup_signal(conn, "alpha", now, derive.collector_states(conn, now))["level"] == "green"


def test_backup_empty_file_is_red_even_if_recent(conn, now):
    mark_run(conn, "backups", now)
    conn.execute("INSERT INTO backups (service, ts, path, size, ok) VALUES ('alpha',?,?,0,0)", (iso(now), "a"))
    conn.commit()
    assert derive.backup_signal(conn, "alpha", now, derive.collector_states(conn, now))["level"] == "red"


def test_infra_view_with_stale_collectors_never_green(client, conn, now, monkeypatch):
    monkeypatch.setattr(derive, "_utcnow", lambda: now)
    old = now - timedelta(days=2)
    for n in ("backups", "tls", "quotas"):
        mark_run(conn, n, old)
    conn.execute("INSERT INTO backups (service, ts, path, size, ok) VALUES ('alpha',?,?,5,1)", (iso(now), "a"))
    conn.execute("INSERT INTO certs (host, ts, not_after, days_left) VALUES ('h',?,?,60)", (iso(now), iso(now + timedelta(days=60))))
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('p','daily',?,1,100)", (iso(now),))
    conn.commit()
    body = client.get("/api/infra").json()
    assert body["backups"][0]["level"] == "unknown" and body["certs"][0]["level"] == "unknown"
    assert body["quotas"][0]["level"] == "unknown"


# ---------------------------------------------------------------- conhecimento

@pytest.fixture
def repo(conn, pid, tmp_path):
    root = tmp_path / "alpha"
    root.mkdir()
    add_access(conn, pid["alpha"], root)
    return root


def titles(conn):
    return [r["title"] for r in conn.execute("SELECT title FROM knowledge_docs")]


def test_doc_with_giant_title_is_capped(conn, repo, now):
    put(repo, ".docs/a.md", "# " + "X" * 900_000 + "\n")
    knowledge.run(conn, now=now, sources={})
    assert len(titles(conn)[0]) == knowledge.TITLE_MAX


def test_title_with_nul_and_ansi_is_sanitized(conn, repo, now):
    put(repo, ".docs/a.md", "# Olá \x1b[31mvermelho\x1b[0m\x00fim token=abc123\n")
    knowledge.run(conn, now=now, sources={})
    t = titles(conn)[0]
    assert "\x1b" not in t and "\x00" not in t and "abc123" not in t and "vermelho" in t


def test_filename_with_control_chars_skipped(conn, repo, now):
    put(repo, ".docs/bom.md")
    put(repo, ".docs/ruim\x1b[2J.md")
    put(repo, ".docs/nl\nname.md")
    res = knowledge.run(conn, now=now, sources={})
    assert [r["path"] for r in conn.execute("SELECT path FROM knowledge_docs")] == [".docs/bom.md"]
    assert res.warnings


def test_symlinked_docs_dir_to_etc_not_indexed(conn, repo, now):
    os.symlink("/etc", repo / ".docs")
    res = knowledge.run(conn, now=now, sources={})
    assert res.ok and titles(conn) == []


def test_symlinked_adr_dir_and_file_outside_not_indexed(conn, repo, tmp_path, now):
    outside = tmp_path / "fora"
    put(outside, "x.md", "# FORA\n")
    (repo / "docs").mkdir()
    os.symlink(outside, repo / "docs" / "adr")
    (repo / ".docs").mkdir()
    os.symlink("/etc/passwd", repo / ".docs" / "p.md")
    os.symlink(outside / "x.md", repo / ".docs" / "x.md")
    put(repo, ".docs/dentro.md", "# dentro\n")
    knowledge.run(conn, now=now, sources={})
    assert titles(conn) == ["dentro"]


def test_symlink_inside_project_is_followed(conn, repo, now):
    put(repo, "real/a.md", "# real\n")
    (repo / ".docs").mkdir()
    os.symlink(repo / "real" / "a.md", repo / ".docs" / "link.md")
    knowledge.run(conn, now=now, sources={})
    assert titles(conn) == ["real"]


def test_symlink_swap_to_outside_removes_old_entry(conn, repo, now):
    f = put(repo, ".docs/a.md")
    knowledge.run(conn, now=now, sources={})
    f.unlink()
    os.symlink("/etc/passwd", f)
    knowledge.run(conn, now=now, sources={})
    assert titles(conn) == []


def test_repo_without_docs_is_fine(conn, repo, now):
    res = knowledge.run(conn, now=now, sources={})
    assert res.ok and res.items == 0 and titles(conn) == []


def test_project_path_missing_or_dotdot_is_skipped(conn, pid, tmp_path, now):
    add_access(conn, pid["alpha"], tmp_path / "nao-existe")
    add_access(conn, pid["beta"], str(tmp_path) + "/../etc")
    assert knowledge.run(conn, now=now, sources={}).ok


def test_oversize_binary_nonutf8_and_fifo_ignored(conn, repo, now):
    d = repo / ".docs"
    d.mkdir()
    (d / "grande.md").write_bytes(b"# G\n" + b"a" * 1_000_001)
    (d / "bin.md").write_bytes(b"# B\n\xff\xfe\xfa")
    os.mkfifo(d / "fifo.md")
    put(repo, ".docs/ok.md", "# ok\n")
    t0 = time.monotonic()
    res = knowledge.run(conn, now=now, sources={})
    assert time.monotonic() - t0 < 5          # FIFO não trava a coleta
    assert titles(conn) == ["ok"] and res.warnings


def test_exactly_1mb_file_is_accepted(conn, repo, now):
    d = repo / ".docs"
    d.mkdir()
    (d / "um.md").write_bytes(b"# Um\n" + b"a" * (1_000_000 - 5))
    knowledge.run(conn, now=now, sources={})
    assert titles(conn) == ["Um"]


def test_heading_inside_code_fence_is_not_title(conn, repo, now):
    put(repo, ".docs/a.md", "```\n# falso\n```\n# Verdadeiro\n")
    knowledge.run(conn, now=now, sources={})
    assert titles(conn) == ["Verdadeiro"]


def test_transient_unreadable_dir_keeps_index(conn, repo, now, monkeypatch):
    put(repo, ".docs/a.md")
    knowledge.run(conn, now=now, sources={})
    real = os.scandir

    def boom(p):
        if str(p).endswith(".docs"):
            raise PermissionError("x")
        return real(p)

    monkeypatch.setattr(knowledge.os, "scandir", boom)
    res = knowledge.run(conn, now=now, sources={})
    assert titles(conn) == ["Título"] and res.warnings


@pytest.mark.parametrize("q", ["%", "_", "\\", "%%", "a_b", "'; DROP TABLE knowledge_docs; --", "\" OR 1=1 --", "💥", " "])
def test_search_q_is_literal_and_safe(client, conn, repo, now, q):
    put(repo, ".docs/a.md", "# 100% pronto\n")
    put(repo, ".docs/b.md", "# a_b\n")
    put(repo, ".docs/c.md", "# axb\n")
    knowledge.run(conn, now=now, sources={})
    r = client.get("/api/knowledge", params={"q": q})
    assert r.status_code == 200
    got = sorted(d["title"] for d in r.json()["docs"])
    expected = {"%": ["100% pronto"], "_": ["a_b"], "a_b": ["a_b"]}.get(q)
    if expected is not None:
        assert got == expected
    elif q.strip() in ("", " "):
        assert len(got) == 3
    else:
        assert got == []
    assert conn.execute("SELECT COUNT(*) FROM knowledge_docs").fetchone()[0] == 3


@pytest.mark.parametrize("q", ["a\x00b", "\x00", "\x1b[31m", "a\nb"])
def test_search_q_with_control_chars_422(client, q):
    assert client.get("/api/knowledge", params={"q": q}).status_code == 422


def test_search_q_too_long_and_bad_limit(client):
    assert client.get("/api/knowledge", params={"q": "a" * 101}).status_code == 422
    assert client.get("/api/knowledge", params={"limit": 0}).status_code == 422
    assert client.get("/api/knowledge", params={"limit": 100000}).status_code == 422
    assert client.get("/api/knowledge", params={"project": "../etc"}).status_code == 422


def test_knowledge_path_always_relative(conn, repo, now):
    put(repo, ".docs/a.md")
    put(repo, "RUNBOOK.md")
    put(repo, "docs/runbooks/r.md")
    knowledge.run(conn, now=now, sources={})
    for r in conn.execute("SELECT path FROM knowledge_docs"):
        assert not r["path"].startswith("/") and ".." not in r["path"].split("/")


# ---------------------------------------------------------------- eventos

def post(client, **kw):
    body = {"kind": "incident", "body": "algo quebrou"}
    body.update(kw)
    return client.post("/api/events", json=body)


def test_event_extra_field_rejected(client):
    assert post(client, id=7).status_code == 422
    assert post(client, resolved_at="2026-01-01").status_code == 422
    assert post(client, project_id=1).status_code == 422


@pytest.mark.parametrize("field,value", [("severity", "fatal"), ("severity", "CRITICAL"), ("severity", ""), ("kind", "outro"),
                                         ("kind", "'; DROP TABLE events;--"), ("body", ""), ("body", None),
                                         ("project", "../x"), ("project", "A B")])
def test_event_invalid_fields_422(client, field, value):
    assert post(client, **{field: value}).status_code == 422


def test_event_body_1mb_rejected_and_4000_boundary(client, conn):
    assert post(client, body="x" * 1_000_000).status_code == 422
    assert post(client, body="x" * 4001).status_code == 422
    assert post(client, body="x" * 4000).status_code == 201
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1


def test_event_body_only_control_chars_rejected(client):
    assert post(client, body="\x00\x1b[31m\x07").status_code == 422


def test_event_body_is_sanitized(client):
    r = post(client, body="falha \x1b[31mfeia\x1b[0m\x00 token=SEGREDO123")
    assert r.status_code == 201
    b = r.json()["body"]
    assert "\x1b" not in b and "\x00" not in b and "SEGREDO123" not in b


def test_event_body_sql_injection_stored_literally(client, conn):
    evil = "x'); DROP TABLE events;--"
    assert post(client, body=evil).status_code == 201
    assert conn.execute("SELECT body FROM events").fetchone()[0] == evil


def test_event_unknown_project_404(client):
    assert post(client, project="nao-existe").status_code == 404


def test_event_no_json_or_wrong_type(client):
    assert client.post("/api/events").status_code == 422
    assert client.post("/api/events", content=b"nope", headers={"content-type": "application/json"}).status_code == 422
    assert client.post("/api/events", json=[1]).status_code == 422


def test_resolve_nonexistent_and_twice(client, conn):
    assert client.post("/api/events/99999/resolve").status_code == 404
    eid = post(client).json()["id"]
    assert client.post(f"/api/events/{eid}/resolve").status_code == 200
    first = conn.execute("SELECT resolved_at FROM events WHERE id=?", (eid,)).fetchone()[0]
    assert client.post(f"/api/events/{eid}/resolve").status_code == 409
    assert conn.execute("SELECT resolved_at FROM events WHERE id=?", (eid,)).fetchone()[0] == first


@pytest.mark.parametrize("eid", ["0", "-1", "abc", "1.5", str(2 ** 70), "1;DROP", "%00"])
def test_resolve_weird_ids_never_500(client, eid):
    assert client.post(f"/api/events/{eid}/resolve").status_code in (404, 422)


def test_resolve_race_only_one_wins(client, conn):
    import threading
    from fastapi.testclient import TestClient
    from server.app import app

    eid = post(client).json()["id"]
    codes = []

    def go():
        with TestClient(app) as c:
            codes.append(c.post(f"/api/events/{eid}/resolve").status_code)

    ts = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(codes) == [200] + [409] * 5


@pytest.mark.parametrize("actor", ["HIL!", "a b", "../x", "x" * 41, "-x", "'; --", "é"])
def test_invalid_x_actor_rejected_on_events(client, actor):
    try:
        r = client.post("/api/events", json={"kind": "note", "body": "x"}, headers={"X-Actor": actor})
    except UnicodeEncodeError:
        return                                  # o próprio cliente recusa cabeçalho não ASCII
    assert r.status_code == 422
    eid = post(client).json()["id"]
    try:
        assert client.post(f"/api/events/{eid}/resolve", headers={"X-Actor": actor}).status_code == 422
    except UnicodeEncodeError:
        pass


def test_events_open_param_garbage(client):
    assert client.get("/api/events", params={"open": "talvez"}).status_code == 422
    assert client.get("/api/events", params={"limit": 0}).status_code == 422
    assert client.get("/api/events", params={"kind": "x"}).status_code == 422


def test_incident_resolved_via_sql_in_past_does_not_count(client, conn, pid):
    conn.execute("INSERT INTO events (project_id, kind, body, resolved_at) VALUES (?, 'incident', 'old', '2020-01-01')", (pid["alpha"],))
    conn.commit()
    assert client.get("/api/today").json()["load"]["parts"]["incidentes"] == 0
