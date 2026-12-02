"""Azuis: itens de Verificação do .todo/02 e o comportamento esperado de cada coletor."""

from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import timedelta

import pytest

from server import collect, derive
from server.collectors import adr, backups, docker, git, http, notificacoes, quotas, tls, todo
from server.collectors import iso
from tests.conftest import add_access, add_link

AGENT_CONTROL = """=== Status de Cotas Wed Dec  2 05:46:40 PM -03 2026 ===
  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT
  codex    | monthly | tokens   |     357846 |    1000000 |  35%
  gemini   | daily   | requests |         14 |         50 |  28%
"""
RATE = """=== Rate Limits Wed Dec  2 05:46:40 PM -03 2026 ===
  codex    | requests | 1m:    1/   5 | 30m:    7/ 100
"""


def mark_run(conn, name, when, ok=1, items=1):
    conn.execute("INSERT INTO collector_runs (collector, started_at, ended_at, ok, items) VALUES (?,?,?,?,?)",
                 (name, iso(when), iso(when), ok, items))
    conn.commit()


def fake_fetch(status=200, location=None, calls=None):
    def f(url, ip, timeout):
        if calls is not None:
            calls.append(url)
        return status, location
    return f


PUBLIC_DNS = lambda host, port: ["93.184.216.34"]


def http_sources(**kw):
    return {"http_fetch": kw.pop("fetch", fake_fetch()), "dns_resolve": PUBLIC_DNS}


def rag_of(conn, slug, now):
    p = conn.execute("SELECT * FROM projects WHERE slug = ?", (slug,)).fetchone()
    return derive.derive_project(conn, p, now)


# ---- Verificação 1: 3 falhas seguidas vermelho; 1 não ------------------------------------------

def run_checks(conn, now, statuses, step=120):
    for i, st in enumerate(statuses):
        t = now + timedelta(seconds=step * i)
        http.run(conn, now=t, sources=http_sources(fetch=fake_fetch(st)))
    return now + timedelta(seconds=step * len(statuses))


def test_three_consecutive_failures_is_red(conn, pid, now):
    add_link(conn, pid["alpha"], "https://alpha.example/")
    end = run_checks(conn, now, [200, 500, 500, 500])
    mark_run(conn, "http", end)
    sig = rag_of(conn, "alpha", end)["operation"]["signals"]["uptime"]
    assert sig["level"] == "red" and sig["value"]["consecutive_failures"] == 3
    assert rag_of(conn, "alpha", end)["level"] == "red"


def test_one_failure_is_yellow_not_red(conn, pid, now):
    add_link(conn, pid["alpha"], "https://alpha.example/")
    end = run_checks(conn, now, [200, 200, 500])
    mark_run(conn, "http", end)
    d = rag_of(conn, "alpha", end)
    assert d["operation"]["signals"]["uptime"]["level"] == "yellow"
    assert d["level"] != "red"


def test_two_failures_still_yellow_and_recovery_is_green(conn, pid, now):
    add_link(conn, pid["alpha"], "https://alpha.example/")
    end = run_checks(conn, now, [500, 500])
    mark_run(conn, "http", end)
    assert rag_of(conn, "alpha", end)["operation"]["signals"]["uptime"]["level"] == "yellow"
    end = run_checks(conn, end, [200])
    mark_run(conn, "http", end)
    assert rag_of(conn, "alpha", end)["operation"]["signals"]["uptime"]["level"] == "green"


# ---- Verificação 2: coletor parado = stale, nunca verde ---------------------------------------

def test_stalled_collector_is_stale_and_signal_never_green(conn, pid, now):
    add_link(conn, pid["alpha"], "https://alpha.example/")
    run_checks(conn, now, [200])
    mark_run(conn, "http", now)
    later = now + timedelta(seconds=http.MIN_INTERVAL_S + 3 * 120 + 1)
    st = derive.collector_states(conn, later)["http"]
    assert st["state"] == "stale" and st["age_s"] > 3 * 120
    d = rag_of(conn, "alpha", later)
    assert d["operation"]["signals"]["uptime"]["level"] == "unknown"
    assert "parado" in d["operation"]["signals"]["uptime"]["reason"]
    assert d["operation"]["level"] == "unknown"  # nunca verde


def test_never_ran_is_unknown(conn, now):
    states = derive.collector_states(conn, now)
    assert all(s["state"] == "unknown" for s in states.values())


def test_failed_run_is_failed_state(conn, now):
    mark_run(conn, "git", now, ok=0)
    assert derive.collector_states(conn, now)["git"]["state"] == "failed"


def test_unknown_does_not_turn_red_but_shows_in_reason(conn, pid, now):
    add_link(conn, pid["alpha"], "https://alpha.example/")
    d = rag_of(conn, "alpha", now)
    assert d["level"] == "green"
    assert "sem dado" in d["reason"] and "uptime" in d["reason"]


# ---- Verificação 3: checkboxes ------------------------------------------------------------------

def test_todo_counts_open_and_done(conn, pid, tmp_path, now):
    root = tmp_path / "proj"
    (root / ".todo").mkdir(parents=True)
    (root / ".todo" / "a.md").write_text("- [ ] um\n- [x] dois\n- [X] tres\n  - [ ] quatro\ntexto\n")
    (root / ".todo" / "b.md").write_text("- [ ] cinco\n")
    (root / ".todo" / "c.txt").write_text("- [ ] ignorado\n")
    add_access(conn, pid["alpha"], root)
    res = todo.run(conn, now=now, sources={})
    row = conn.execute("SELECT * FROM todo_state WHERE project_id = ?", (pid["alpha"],)).fetchone()
    assert (row["open_count"], row["done_count"], row["files"]) == (3, 2, 2)
    assert res.ok
    todo.run(conn, now=now, sources={})  # idempotente
    assert conn.execute("SELECT COUNT(*) FROM todo_state").fetchone()[0] == 1


# ---- Verificação 4: cotas ---------------------------------------------------------------------------

def test_quota_output_becomes_rows(conn, now):
    src = {"quotas_agent_control": lambda: AGENT_CONTROL, "quotas_rate_limiter": lambda: RATE}
    res = quotas.run(conn, now=now, sources=src)
    rows = {(r["provider"], r["window"]): (r["used"], r["lim"]) for r in conn.execute("SELECT * FROM quotas")}
    assert rows[("codex:tokens", "monthly")] == (357846, 1000000)
    assert rows[("gemini:requests", "daily")] == (14, 50)
    assert rows[("codex:requests", "1m")] == (1, 5)
    assert rows[("codex:requests", "30m")] == (7, 100)
    assert res.ok and res.items == 4
    quotas.run(conn, now=now, sources=src)
    assert conn.execute("SELECT COUNT(*) FROM quotas").fetchone()[0] == 4


def test_quota_bands(conn, pid, now):
    mark_run(conn, "quotas", now)
    for used, level in ((50, "green"), (80, "yellow"), (95, "red")):
        conn.execute("DELETE FROM quotas")
        conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('x:tokens','daily',?,?,100)",
                     (iso(now), used))
        conn.commit()
        assert rag_of(conn, "alpha", now)["operation"]["signals"]["quota"]["level"] == level


# ---- Verificação 5: 1 requisição por minuto por URL --------------------------------------------------------

def test_http_max_one_request_per_minute_per_url(conn, pid, now):
    add_link(conn, pid["alpha"], "https://alpha.example/")
    calls = []
    src = http_sources(fetch=fake_fetch(200, calls=calls))
    http.run(conn, now=now, sources=src)
    http.run(conn, now=now + timedelta(seconds=30), sources=src)
    http.run(conn, now=now + timedelta(seconds=59), sources=src)
    assert len(calls) == 1
    http.run(conn, now=now + timedelta(seconds=61), sources=src)
    assert len(calls) == 2


def test_http_same_url_in_two_links_one_request(conn, pid, now):
    add_link(conn, pid["alpha"], "https://shared.example/")
    add_link(conn, pid["beta"], "https://shared.example/")
    calls = []
    http.run(conn, now=now, sources=http_sources(fetch=fake_fetch(200, calls=calls)))
    assert len(calls) == 1
    assert conn.execute("SELECT COUNT(*) FROM checks").fetchone()[0] == 2


def test_http_only_prod_links(conn, pid, now):
    add_link(conn, pid["alpha"], "https://prev.example/", env="preview")
    add_link(conn, pid["alpha"], "https://loc.example/", env="local")
    calls = []
    http.run(conn, now=now, sources=http_sources(fetch=fake_fetch(200, calls=calls)))
    assert calls == []


def test_http_follows_safe_redirect(conn, pid, now):
    add_link(conn, pid["alpha"], "http://alpha.example/")
    seq = iter([(301, "https://alpha.example/home"), (200, None)])
    http.run(conn, now=now, sources={"http_fetch": lambda u, i, t: next(seq), "dns_resolve": PUBLIC_DNS})
    row = conn.execute("SELECT ok, http_status FROM checks").fetchone()
    assert (row["ok"], row["http_status"]) == (1, 200)


def test_http_internal_link_may_use_loopback(conn, pid, now):
    add_link(conn, pid["alpha"], "http://127.0.0.1:9090/api/health", internal=1)
    http.run(conn, now=now, sources={"http_fetch": fake_fetch(200), "dns_resolve": lambda h, p: ["127.0.0.1"]})
    assert conn.execute("SELECT ok FROM checks").fetchone()["ok"] == 1


# ---- Verificação 6: /api/sync só grava; o coletor marca done/failed ------------------------------------------

def test_sync_only_writes_request_then_collector_marks_done(client, conn, pid, now, tmp_path):
    r = client.post("/api/sync", json={"collector": "todo"})
    assert r.status_code == 202 and r.json()["state"] == "requested"
    rid = r.json()["id"]
    assert conn.execute("SELECT COUNT(*) FROM collector_runs").fetchone()[0] == 0  # a API não executou nada
    req = conn.execute("SELECT * FROM collect_requests WHERE id = ?", (rid,)).fetchone()
    assert req["state"] == "requested" and req["started_at"] is None
    assert collect.main(["--once", "--only", "todo"], now=now) == 0
    req = conn.execute("SELECT * FROM collect_requests WHERE id = ?", (rid,)).fetchone()
    assert req["state"] == "done" and req["ended_at"]
    assert conn.execute("SELECT ok FROM collector_runs WHERE collector='todo'").fetchone()["ok"] == 1


def test_request_for_failing_collector_is_failed(client, conn, now):
    rid = client.post("/api/sync", json={"collector": "docker"}).json()["id"]
    src = {"docker_ps": lambda: (_ for _ in ()).throw(PermissionError("no"))}
    collect.main(["--once", "--only", "git"], sources=src, now=now)
    req = conn.execute("SELECT state, error FROM collect_requests WHERE id = ?", (rid,)).fetchone()
    assert req["state"] == "failed" and "docker" in req["error"]


def test_sync_all_and_dedup(client, conn):
    a = client.post("/api/sync", json={}).json()
    b = client.post("/api/sync", json={"collector": "all"}).json()
    assert b["deduped"] is True and a["id"] == b["id"]


def test_sync_readonly_is_403(client, monkeypatch):
    monkeypatch.setenv("COCKPIT_READONLY", "1")
    assert client.post("/api/sync", json={}).status_code == 403


def test_sync_invalid_name_is_422(client):
    assert client.post("/api/sync", json={"collector": "rm"}).status_code == 422


# ---- demais coletores ------------------------------------------------------------------------------------------

def make_repo(path):
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    (path / "f").write_text("x")
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "GIT_COMMITTER_DATE": "2026-11-30T10:00:00Z", "GIT_AUTHOR_DATE": "2026-11-30T10:00:00Z"}
    subprocess.run(["git", "-C", str(path), "add", "f"], check=True, env=env)
    subprocess.run(["git", "-C", str(path), "commit", "-q", "-m", "m"], check=True, env=env)
    (path / "g").write_text("dirty")


def test_git_collector_real_repo(conn, pid, tmp_path, now):
    repo = tmp_path / "r"
    repo.mkdir()
    make_repo(repo)
    add_access(conn, pid["alpha"], repo)
    res = git.run(conn, now=now, sources={})
    row = conn.execute("SELECT * FROM git_state").fetchone()
    assert res.ok and row["ok"] == 1 and row["last_commit_at"].startswith("2026-11-30") and row["dirty"] == 1


def test_git_age_bands(conn, pid, now):
    mark_run(conn, "git", now)
    add_access(conn, pid["alpha"], "/x")
    for days, level in ((3, "green"), (10, "yellow"), (20, "red")):
        conn.execute("DELETE FROM git_state")
        conn.execute("INSERT INTO git_state (project_id, ts, ok, last_commit_at) VALUES (?,?,1,?)",
                     (pid["alpha"], iso(now), iso(now - timedelta(days=days))))
        conn.commit()
        assert rag_of(conn, "alpha", now)["momentum"]["signals"]["commit"]["level"] == level


def test_tls_collector_days_left(conn, pid, now):
    add_link(conn, pid["alpha"], "https://alpha.example/")
    src = {"tls_fetch": lambda h, p, ip, t: now + timedelta(days=10, hours=3), "dns_resolve": PUBLIC_DNS}
    assert tls.run(conn, now=now, sources=src).ok
    assert conn.execute("SELECT days_left FROM certs").fetchone()[0] == 10
    mark_run(conn, "tls", now)
    assert rag_of(conn, "alpha", now)["operation"]["signals"]["cert"]["level"] == "yellow"


def test_cert_bands(conn, pid, now):
    add_link(conn, pid["alpha"], "https://alpha.example/")
    mark_run(conn, "tls", now)
    for d, level in ((30, "green"), (14, "yellow"), (7, "yellow"), (6, "red")):
        conn.execute("DELETE FROM certs")
        conn.execute("INSERT INTO certs (host, ts, not_after, days_left) VALUES ('alpha.example',?,?,?)",
                     (iso(now), iso(now), d))
        conn.commit()
        assert rag_of(conn, "alpha", now)["operation"]["signals"]["cert"]["level"] == level


def test_docker_collector_parses_and_maps(conn, now):
    out = '{"Names":"nginx","State":"running"}\n{"Names":"db","State":"exited"}\n\nlixo\n'
    res = docker.run(conn, now=now, sources={"docker_ps": lambda: out, "docker_map": {"alpha": "nginx", "beta": "db", "g": "x"}})
    assert res.ok and res.detail["running"] == 1 and res.detail["down"] == ["db"]
    assert res.detail["mapped"]["alpha"]["running"] and not res.detail["mapped"]["beta"]["running"]
    assert res.detail["mapped"]["g"]["state"] == "ausente"
    assert res.warnings


def test_docker_clean_exit_is_stopped_not_down(conn, now):
    out = ('{"Names":"web","State":"running","Status":"Up 2 hours"}\n'
           '{"Names":"box","State":"exited","Status":"Exited (0) 5 hours ago"}\n'
           '{"Names":"api","State":"exited","Status":"Exited (1) 5 hours ago"}\n'
           '{"Names":"loop","State":"restarting","Status":"Restarting (1) 3 seconds ago"}\n')
    res = docker.run(conn, now=now, sources={"docker_ps": lambda: out, "docker_map": {}})
    assert res.detail["down"] == ["api", "loop"]       # falha de verdade: saída diferente de 0 ou reiniciando
    assert res.detail["stopped"] == ["box"]            # saída 0: parada de propósito, sem alerta


def test_docker_unavailable_is_not_green(conn, now):
    def boom():
        raise FileNotFoundError("docker")
    res = docker.run(conn, now=now, sources={"docker_ps": boom, "docker_map": {}})
    assert res.status == "unavailable"
    collect.record_run(conn, "docker", now, now, res)
    assert derive.collector_states(conn, now)["docker"]["state"] == "failed"


def test_adr_index_upsert(conn, pid, tmp_path, now):
    root = tmp_path / "p"
    (root / "docs" / "adr").mkdir(parents=True)
    (root / "docs" / "adr" / "001-x.md").write_text("intro\n# Usar SQLite\ncorpo")
    add_access(conn, pid["alpha"], root)
    adr.run(conn, now=now, sources={})
    (root / "docs" / "adr" / "001-x.md").write_text("# Usar SQLite WAL\n")
    adr.run(conn, now=now, sources={})
    rows = conn.execute("SELECT path, title FROM decisions").fetchall()
    assert [(r["path"], r["title"]) for r in rows] == [("docs/adr/001-x.md", "Usar SQLite WAL")]


def test_backups_collector_and_bands(conn, pid, tmp_path, now):
    d = tmp_path / "bk"
    d.mkdir()
    f = d / "alpha-20261201.db"
    f.write_bytes(b"x" * 10)
    old = (now - timedelta(days=5)).timestamp()
    os.utime(f, (old, old))
    res = backups.run(conn, now=now, sources={"backup_dir": str(d)})
    row = conn.execute("SELECT * FROM backups").fetchone()
    assert res.ok and row["service"] == "alpha" and row["size"] == 10
    mark_run(conn, "backups", now)
    assert rag_of(conn, "alpha", now)["operation"]["signals"]["backup"]["level"] == "yellow"
    backups.run(conn, now=now, sources={"backup_dir": str(d)})
    assert conn.execute("SELECT COUNT(*) FROM backups").fetchone()[0] == 1


def test_backups_service_without_files_leaves_table(conn, tmp_path, now):
    d = tmp_path / "bk"
    d.mkdir()
    (d / "alpha-20261201.db").write_bytes(b"x")
    (d / "beta-20261201.db").write_bytes(b"x")
    backups.run(conn, now=now, sources={"backup_dir": str(d)})
    assert {r["service"] for r in conn.execute("SELECT service FROM backups")} == {"alpha", "beta"}
    (d / "beta-20261201.db").unlink()
    backups.run(conn, now=now, sources={"backup_dir": str(d)})
    assert {r["service"] for r in conn.execute("SELECT service FROM backups")} == {"alpha"}
    (d / "alpha-20261201.db").unlink()  # pasta vazia: não apaga o histórico
    backups.run(conn, now=now, sources={"backup_dir": str(d)})
    assert conn.execute("SELECT COUNT(*) FROM backups").fetchone()[0] == 1


def test_backups_unconfigured_unavailable(conn, now):
    assert backups.run(conn, now=now, sources={}).status == "unavailable"


def test_notifications_reads_count_and_last(conn, tmp_path, now):
    import sqlite3
    p = tmp_path / "n.db"
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE notifications (id INTEGER PRIMARY KEY, created_at TEXT, name TEXT, state TEXT, message TEXT, read_at TEXT, hidden_at TEXT)")
    c.executemany("INSERT INTO notifications (created_at, name, state, message) VALUES (?,?,?,?)",
                  [("2026-12-01", "a", "ok", "segredo"), ("2026-12-02", "b", "fail", "x")])
    c.commit()
    c.close()
    res = notificacoes.run(conn, now=now, sources={"notifications_db": str(p)})
    assert res.ok and res.detail["count"] == 2 and res.detail["unread"] == 2
    assert res.detail["last"]["name"] == "b" and "message" not in res.detail["last"]


def test_collect_runs_due_by_interval(conn, now):
    src = {"docker_ps": lambda: "", "docker_map": {}, "quotas_agent_control": lambda: AGENT_CONTROL,
           "quotas_rate_limiter": lambda: RATE}
    s1 = collect.run_cycle(now, only=["quotas", "docker"], sources=src)
    assert set(s1["ran"]) == {"quotas", "docker"}
    s2 = collect.run_cycle(now + timedelta(seconds=10), only=["quotas", "docker"], sources=src)
    assert s2["ran"] == {}
    s3 = collect.run_cycle(now + timedelta(seconds=181), only=["quotas", "docker"], sources=src)
    assert set(s3["ran"]) == {"quotas"}
    s4 = collect.run_cycle(now + timedelta(seconds=301), only=["quotas", "docker"], sources=src)
    assert set(s4["ran"]) == {"docker"}


def test_retention_deletes_only_old_rows(conn, pid, now):
    old, new = iso(now - timedelta(days=31)), iso(now - timedelta(days=1))
    for ts in (old, new):
        conn.execute("INSERT INTO checks (project_id, ts, ok) VALUES (?,?,1)", (pid["alpha"], ts))
        conn.execute("INSERT INTO git_state (project_id, ts, ok) VALUES (?,?,1)", (pid["alpha"], ts))
    conn.execute("INSERT INTO collect_requests (collector, requested_by, requested_at, state) VALUES ('git','hil','2026-10-01 00:00:00','done')")
    conn.execute("INSERT INTO collect_requests (collector, requested_by, requested_at, state) VALUES ('git','hil','2026-10-01 00:00:00','requested')")
    conn.execute("INSERT INTO deploys (project_id, ts, ok) VALUES (?,?,1)", (pid["alpha"], old))
    conn.commit()
    assert collect.apply_retention(conn, now) is True
    assert conn.execute("SELECT COUNT(*) FROM checks").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM git_state").fetchone()[0] == 1
    assert conn.execute("SELECT state FROM collect_requests").fetchall()[0]["state"] == "requested"
    assert conn.execute("SELECT COUNT(*) FROM deploys").fetchone()[0] == 1
    assert collect.apply_retention(conn, now + timedelta(hours=1)) is False  # uma vez por dia


def test_request_claim_is_atomic(conn):
    conn.execute("INSERT INTO collect_requests (collector, requested_by) VALUES ('git','hil')")
    conn.commit()
    from tests.conftest import NOW
    a = collect.claim_request(conn, NOW)
    b = collect.claim_request(conn, NOW)
    assert a is not None and b is None


def test_collector_exception_does_not_stop_others(conn, now):
    def boom():
        raise RuntimeError("falha token=abc123")
    src = {"docker_ps": boom, "quotas_agent_control": lambda: AGENT_CONTROL, "quotas_rate_limiter": lambda: RATE}
    summary = collect.run_cycle(now, only=["docker", "quotas"], sources=src)
    assert summary["ran"]["docker"] == "failed" and summary["ran"]["quotas"] == "ok"
    err = conn.execute("SELECT error FROM collector_runs WHERE collector='docker'").fetchone()["error"]
    assert "abc123" not in err


def test_collector_timeout(conn, now):
    res = collect.execute("docker", now, {"docker_ps": lambda: time.sleep(5), "docker_map": {}}, timeout=0.3)
    assert res.status == "failed" and "timeout" in res.error


def test_api_projects_has_rag_detail_and_context_health(client, conn, pid, now):
    p = {x["slug"]: x for x in client.get("/api/projects").json()["projects"]}
    assert p["alpha"]["rag_detail"]["level"] == p["alpha"]["rag"]
    # sem próxima ação é neutro: nunca vermelho, aparece no sinal e fica fora de "sem dado"
    beta = p["beta"]["rag_detail"]
    assert p["beta"]["rag"] != "red"
    assert beta["momentum"]["signals"]["next_action"]["level"] == "unknown"
    assert "sem próxima ação" in beta["momentum"]["signals"]["next_action"]["reason"]
    assert all(u["signal"] != "next_action" for u in beta["unknown"])
    today = client.get("/api/today").json()
    assert today["load"]["value"] >= 2 and "rag_detail" in today["active"][0]
    ctx = client.get("/api/agent/context", params={"project": "alpha"}).json()
    assert ctx["server_health"]["state"] == "unknown" and "collectors" in ctx["server_health"]


def test_collect_status_endpoint(client, conn, now):
    mark_run(conn, "git", derive._utcnow())
    body = client.get("/api/collect/status").json()
    states = {c["name"]: c["state"] for c in body["collectors"]}
    assert states["git"] == "ok" and states["http"] == "unknown"


def test_load_formula(conn, pid):
    conn.execute("INSERT INTO events (project_id, kind, body) VALUES (?, 'incident', 'x')", (pid["alpha"],))
    conn.execute("INSERT INTO events (project_id, kind, body, resolved_at) VALUES (?, 'incident', 'y', '2026-01-01')", (pid["alpha"],))
    conn.commit()
    ld = derive.load(conn)
    # 2 ativos + 0 aprovações + 1 incidente aberto + 1 ativo sem próxima ação (beta)
    assert ld["value"] == 4


def test_http_real_fetch_against_local_server(conn, pid, now):
    """Caminho real (conexão fixada no IP), só em loopback e com link interno; sem rede externa."""
    import http.server as hs
    import threading

    class H(hs.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/redir":
                self.send_response(302)
                self.send_header("Location", "file:///etc/passwd")
                self.end_headers()
            else:
                self.send_response(204)
                self.end_headers()

        def log_message(self, *a):
            pass

    srv = hs.HTTPServer(("127.0.0.1", 0), H)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        port = srv.server_address[1]
        add_link(conn, pid["alpha"], f"http://127.0.0.1:{port}/", internal=1)
        add_link(conn, pid["beta"], f"http://127.0.0.1:{port}/redir", internal=1)
        res = http.run(conn, now=now, sources={})
        rows = {r["project_id"]: r["http_status"] for r in conn.execute("SELECT project_id, http_status FROM checks")}
        assert rows == {pid["alpha"]: 204}
        assert any("recusada" in w for w in res.warnings)  # redirect para file: recusado
    finally:
        srv.shutdown()
