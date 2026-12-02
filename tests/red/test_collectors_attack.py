"""Vermelhos: ataque e cenários inusitados contra coletores, executor e API de coleta."""

from __future__ import annotations

import os
import sqlite3
import threading
from datetime import timedelta

import pytest

from server import collect, derive
from server.collectors import adr, docker, git, http, notificacoes, quotas, todo, tls
from server.collectors import iso
from server.collectors._util import redact
from tests.blue.test_collectors_blue import AGENT_CONTROL, RATE, PUBLIC_DNS, fake_fetch, mark_run
from tests.conftest import add_access, add_link


def run_http(conn, now, url, internal=0, dns=PUBLIC_DNS, fetch=None, project="alpha"):
    pid = conn.execute("SELECT id FROM projects WHERE slug=?", (project,)).fetchone()[0]
    add_link(conn, pid, url, internal=internal)
    calls = []
    res = http.run(conn, now=now, sources={"http_fetch": fetch or fake_fetch(200, calls=calls), "dns_resolve": dns})
    return res, calls


# ------------------------------------------------------------------ SSRF

@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "gopher://evil/_x", "ftp://host/x", "javascript:alert(1)", "data:text/html,x",
    "http://user:pass@alpha.example/", "http://:pw@alpha.example/", "http://alpha.example@evil.example/",
    "", "http://", "https://exa mple.com", "http://alpha.example/\r\nHost: x", "http://[::1", "http://a:99999999/",
])
def test_refused_urls_make_no_request_and_no_check(conn, pid, now, url):
    res, calls = run_http(conn, now, url)
    assert calls == []
    assert conn.execute("SELECT COUNT(*) FROM checks").fetchone()[0] == 0
    assert res.warnings  # erro registrado
    assert "pass" not in " ".join(res.warnings)  # sem segredo da URL


@pytest.mark.parametrize("ip", ["127.0.0.1", "169.254.169.254", "::1", "0.0.0.0", "::ffff:127.0.0.1", "fe80::1", "224.0.0.1"])
def test_hosts_resolving_to_forbidden_ranges_refused(conn, pid, now, ip):
    res, calls = run_http(conn, now, "http://innocent.example/", dns=lambda h, p: [ip])
    assert calls == [] and res.warnings


def test_literal_metadata_url_refused(conn, pid, now):
    res, calls = run_http(conn, now, "http://169.254.169.254/latest/meta-data/", dns=lambda h, p: [h])
    assert calls == [] and res.warnings


def test_mixed_dns_answers_one_bad_refuses_all(conn, pid, now):
    res, calls = run_http(conn, now, "http://x.example/", dns=lambda h, p: ["93.184.216.34", "127.0.0.1"])
    assert calls == []


def test_redirect_to_file_scheme_refused(conn, pid, now):
    res, _ = run_http(conn, now, "https://alpha.example/", fetch=lambda u, i, t: (302, "file:///etc/passwd"))
    assert res.warnings and conn.execute("SELECT COUNT(*) FROM checks").fetchone()[0] == 0


def test_redirect_to_loopback_refused(conn, pid, now):
    seq = {"https://alpha.example/": (302, "http://internal.example/admin")}
    dns = lambda h, p: ["127.0.0.1"] if h == "internal.example" else ["93.184.216.34"]
    res, _ = run_http(conn, now, "https://alpha.example/", dns=dns,
                      fetch=lambda u, i, t: seq.get(u, (200, None)))
    assert res.warnings


def test_https_to_http_downgrade_refused(conn, pid, now):
    res, _ = run_http(conn, now, "https://alpha.example/", fetch=lambda u, i, t: (301, "http://alpha.example/"))
    assert res.warnings


def test_redirect_loop_bounded(conn, pid, now):
    calls = []
    def fetch(u, i, t):
        calls.append(u)
        return 302, "https://alpha.example/again"
    res, _ = run_http(conn, now, "https://alpha.example/", fetch=fetch)
    assert len(calls) <= http.MAX_REDIRECTS + 1 and res.warnings


def test_internal_flag_needed_for_loopback(conn, pid, now):
    res, calls = run_http(conn, now, "http://localhost:9/", dns=lambda h, p: ["127.0.0.1"], internal=0)
    assert calls == []


def test_fetch_raising_unexpected_error_is_a_failed_check_not_a_crash(conn, pid, now):
    def boom(u, i, t):
        raise ValueError("bug")
    res, _ = run_http(conn, now, "https://alpha.example/", fetch=boom)
    assert res.ok and conn.execute("SELECT ok FROM checks").fetchone()[0] == 0


def test_dns_failure_counts_as_down(conn, pid, now):
    def nodns(h, p):
        raise OSError("nxdomain")
    res, _ = run_http(conn, now, "https://alpha.example/", dns=nodns)
    assert conn.execute("SELECT ok FROM checks").fetchone()[0] == 0


def test_tls_refuses_loopback_host(conn, pid, now):
    add_link(conn, pid["alpha"], "https://evil.example/")
    called = []
    src = {"tls_fetch": lambda *a: called.append(a), "dns_resolve": lambda h, p: ["127.0.0.1"]}
    res = tls.run(conn, now=now, sources=src)
    assert called == [] and res.warnings and conn.execute("SELECT COUNT(*) FROM certs").fetchone()[0] == 0


def test_tls_ignores_http_links(conn, pid, now):
    add_link(conn, pid["alpha"], "http://plain.example/")
    called = []
    tls.run(conn, now=now, sources={"tls_fetch": lambda *a: called.append(a), "dns_resolve": PUBLIC_DNS})
    assert called == []


# ------------------------------------------------------------------ relógio

def test_clock_going_back_does_not_wedge_http_or_crash(conn, pid, now):
    add_link(conn, pid["alpha"], "https://alpha.example/")
    src = {"http_fetch": fake_fetch(200), "dns_resolve": PUBLIC_DNS}
    http.run(conn, now=now, sources=src)
    res = http.run(conn, now=now - timedelta(hours=3), sources=src)
    assert res.ok and conn.execute("SELECT COUNT(*) FROM checks").fetchone()[0] == 2


def test_clock_back_age_never_negative_and_collector_due(conn, now):
    mark_run(conn, "git", now)
    assert collect.is_due(conn, "git", now - timedelta(hours=1)) is True
    st = derive.collector_states(conn, now - timedelta(hours=1))["git"]
    assert st["age_s"] == 0 and st["state"] == "ok"


def test_uptime_streak_uses_insertion_order_not_timestamps(conn, pid, now):
    lid = add_link(conn, pid["alpha"], "https://alpha.example/")
    # linhas inseridas com ts embaralhado: 3 falhas por último
    for ts, ok in ((now + timedelta(hours=5), 1), (now, 0), (now + timedelta(hours=9), 0), (now - timedelta(hours=9), 0)):
        conn.execute("INSERT INTO checks (project_id, link_id, ts, ok) VALUES (?,?,?,?)", (pid["alpha"], lid, iso(ts), ok))
    conn.commit()
    mark_run(conn, "http", now)
    p = conn.execute("SELECT * FROM projects WHERE slug='alpha'").fetchone()
    assert derive.derive_project(conn, p, now)["operation"]["signals"]["uptime"]["level"] == "red"


def test_future_dated_commit_is_green_not_crash(conn, pid, now):
    mark_run(conn, "git", now)
    add_access(conn, pid["alpha"], "/x")
    conn.execute("INSERT INTO git_state (project_id, ts, ok, last_commit_at) VALUES (?,?,1,?)",
                 (pid["alpha"], iso(now), iso(now + timedelta(days=400))))
    conn.commit()
    p = conn.execute("SELECT * FROM projects WHERE slug='alpha'").fetchone()
    assert derive.derive_project(conn, p, now)["momentum"]["signals"]["commit"]["level"] == "green"


# ------------------------------------------------------------------ cotas

def parse_ac(text):
    return quotas.parse_agent_control(text)


def test_quota_binary_garbage_never_raises(conn, now):
    junk = bytes(range(256)).decode("latin-1") + "\x00\xff|||\n|||\n" * 50
    rows, warns = parse_ac(junk)
    assert rows == [] and warns
    res = quotas.run(conn, now=now, sources={"quotas_agent_control": lambda: junk, "quotas_rate_limiter": lambda: junk})
    assert conn.execute("SELECT COUNT(*) FROM quotas").fetchone()[0] == 0 and res.warnings


def test_quota_empty_and_blank_lines():
    assert parse_ac("") == ([], [])
    assert parse_ac("\n\n   \n") == ([], [])


def test_quota_huge_numbers_ignored(conn, now):
    big = "  codex | monthly | tokens | " + "9" * 40 + " | 100 | 5%\n  codex | daily | tokens | 5 | 100 | 5%\n"
    rows, warns = parse_ac(big)
    assert rows == [("codex:tokens", "daily", 5, 100)] and len(warns) == 1
    big2 = "  codex | monthly | tokens | 99999999999999999 | 100 | 5%\n"  # 17 dígitos: acima do teto
    assert parse_ac(big2)[0] == []


def test_quota_negative_pct_and_negative_numbers_rejected():
    assert parse_ac("  codex | monthly | tokens | 5 | 100 | -5%\n")[0] == []
    assert parse_ac("  codex | monthly | tokens | -5 | 100 | 5%\n")[0] == []


def test_quota_swapped_header_invalidates_whole_output(conn, now):
    swapped = "  AGENTE | UNIDADE | PERIODO | USADO | LIMITE | PCT\n  codex | monthly | tokens | 5 | 100 | 5%\n"
    with pytest.raises(quotas.BadFormat):
        parse_ac(swapped)
    res = quotas.run(conn, now=now, sources={"quotas_agent_control": lambda: swapped, "quotas_rate_limiter": lambda: ""})
    assert conn.execute("SELECT COUNT(*) FROM quotas").fetchone()[0] == 0
    assert any("cabeçalho" in w for w in res.warnings)


def test_quota_bad_provider_names_and_periods_ignored():
    text = ("  CODEX;DROP | monthly | tokens | 1 | 2 | 3%\n  codex | century | tokens | 1 | 2 | 3%\n"
            "  codex | daily | bananas | 1 | 2 | 3%\n  ../x | daily | tokens | 1 | 2 | 3%\n")
    assert parse_ac(text)[0] == []


def test_quota_sql_injection_text_is_inert(conn, now):
    evil = "  x'); DROP TABLE quotas;-- | daily | tokens | 1 | 2 | 3%\n"
    quotas.run(conn, now=now, sources={"quotas_agent_control": lambda: evil, "quotas_rate_limiter": lambda: ""})
    conn.execute("SELECT COUNT(*) FROM quotas")  # a tabela continua existindo


def test_quota_script_missing_is_unavailable(conn, now, monkeypatch):
    monkeypatch.setenv("COCKPIT_AGENT_CONTROL", "/nonexistent/a.sh")
    monkeypatch.setenv("COCKPIT_RATE_LIMITER", "/nonexistent/b.sh")
    res = quotas.run(conn, now=now, sources={})
    assert res.status == "unavailable"


def test_quota_zero_limit_and_stale_never_green(conn, pid, now):
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('x:tokens','daily',?,5,0)", (iso(now),))
    conn.commit()
    mark_run(conn, "quotas", now)
    p = conn.execute("SELECT * FROM projects WHERE slug='alpha'").fetchone()
    assert derive.derive_project(conn, p, now)["operation"]["signals"]["quota"]["level"] == "unknown"


def test_rate_window_rows_do_not_drive_quota_red(conn, pid, now):
    quotas.run(conn, now=now, sources={"quotas_agent_control": lambda: "", "quotas_rate_limiter":
               lambda: "  codex | requests | 1m: 5/ 5 | 30m: 100/ 100\n"})
    mark_run(conn, "quotas", now)
    p = conn.execute("SELECT * FROM projects WHERE slug='alpha'").fetchone()
    assert derive.derive_project(conn, p, now)["operation"]["signals"]["quota"]["level"] == "unknown"


# ------------------------------------------------------------------ .todo

def test_todo_ignores_fenced_boxes(conn, pid, tmp_path, now):
    root = tmp_path / "p"
    (root / ".todo").mkdir(parents=True)
    (root / ".todo" / "a.md").write_text("- [ ] real\n```\n- [ ] fake\n- [x] fake\n```\n~~~md\n- [ ] fake\n~~~\n- [x] real\n")
    add_access(conn, pid["alpha"], root)
    todo.run(conn, now=now, sources={})
    r = conn.execute("SELECT open_count, done_count FROM todo_state").fetchone()
    assert (r[0], r[1]) == (1, 1)


def test_todo_unclosed_fence_hides_rest(conn, pid, tmp_path, now):
    root = tmp_path / "p"
    (root / ".todo").mkdir(parents=True)
    (root / ".todo" / "a.md").write_text("- [ ] a\n```\n- [ ] b\n")
    add_access(conn, pid["alpha"], root)
    todo.run(conn, now=now, sources={})
    assert conn.execute("SELECT open_count FROM todo_state").fetchone()[0] == 1


def test_todo_huge_file_skipped(conn, pid, tmp_path, now):
    root = tmp_path / "p"
    (root / ".todo").mkdir(parents=True)
    with open(root / ".todo" / "big.md", "wb") as f:
        f.truncate(50 * 1024 * 1024)
    (root / ".todo" / "ok.md").write_text("- [ ] a\n")
    add_access(conn, pid["alpha"], root)
    res = todo.run(conn, now=now, sources={})
    r = conn.execute("SELECT * FROM todo_state").fetchone()
    assert (r["open_count"], r["files"], r["skipped"]) == (1, 1, 1) and res.warnings


def test_todo_symlink_outside_project_not_followed(conn, pid, tmp_path, now):
    root = tmp_path / "p"
    (root / ".todo").mkdir(parents=True)
    secret = tmp_path / "outside.md"
    secret.write_text("- [ ] x\n- [ ] y\n")
    os.symlink(secret, root / ".todo" / "leak.md")
    os.symlink("/etc/passwd", root / ".todo" / "passwd.md")
    add_access(conn, pid["alpha"], root)
    todo.run(conn, now=now, sources={})
    r = conn.execute("SELECT * FROM todo_state").fetchone()
    assert (r["open_count"], r["files"], r["skipped"]) == (0, 0, 2)


def test_todo_dir_symlinked_outside_ignored(conn, pid, tmp_path, now):
    root = tmp_path / "p"
    root.mkdir()
    out = tmp_path / "elsewhere"
    out.mkdir()
    (out / "a.md").write_text("- [ ] x\n")
    os.symlink(out, root / ".todo")
    add_access(conn, pid["alpha"], root)
    todo.run(conn, now=now, sources={})
    assert conn.execute("SELECT COUNT(*) FROM todo_state").fetchone()[0] == 0


def test_todo_symlink_inside_project_allowed(conn, pid, tmp_path, now):
    root = tmp_path / "p"
    (root / ".todo").mkdir(parents=True)
    (root / "real.md").write_text("- [ ] x\n")
    os.symlink(root / "real.md", root / ".todo" / "link.md")
    add_access(conn, pid["alpha"], root)
    todo.run(conn, now=now, sources={})
    assert conn.execute("SELECT open_count FROM todo_state").fetchone()[0] == 1


def test_todo_dotdot_local_path_rejected(conn, pid, tmp_path, now):
    root = tmp_path / "p"
    (root / ".todo").mkdir(parents=True)
    (root / ".todo" / "a.md").write_text("- [ ] x\n")
    add_access(conn, pid["alpha"], f"{root}/../p")
    todo.run(conn, now=now, sources={})
    assert conn.execute("SELECT COUNT(*) FROM todo_state").fetchone()[0] == 0
    add_access(conn, pid["alpha"], "relativo/p")
    todo.run(conn, now=now, sources={})
    assert conn.execute("SELECT COUNT(*) FROM todo_state").fetchone()[0] == 0


def test_todo_non_utf8_and_fifo(conn, pid, tmp_path, now):
    root = tmp_path / "p"
    (root / ".todo").mkdir(parents=True)
    (root / ".todo" / "a.md").write_bytes(b"- [ ] \xff\xfe\x00 caf\xe9\n- [x] ok\n")
    os.mkfifo(root / ".todo" / "pipe.md")  # leitura bloquearia para sempre
    add_access(conn, pid["alpha"], root)
    res = collect.execute("todo", now, {}, timeout=5)
    assert res.ok
    r = conn.execute("SELECT * FROM todo_state").fetchone()
    assert (r["open_count"], r["done_count"], r["skipped"]) == (1, 1, 1)


# ------------------------------------------------------------------ ADR

def test_adr_without_title_uses_filename(conn, pid, tmp_path, now):
    root = tmp_path / "p"
    (root / "docs" / "adr").mkdir(parents=True)
    (root / "docs" / "adr" / "002-sem-titulo.md").write_text("só texto\n## subtitulo\n")
    (root / "docs" / "adr" / "003-vazio.md").write_text("")
    add_access(conn, pid["alpha"], root)
    adr.run(conn, now=now, sources={})
    titles = {r["path"]: r["title"] for r in conn.execute("SELECT * FROM decisions")}
    assert titles["docs/adr/002-sem-titulo.md"] == "002-sem-titulo" and titles["docs/adr/003-vazio.md"] == "003-vazio"


def test_adr_huge_title_truncated(conn, pid, tmp_path, now):
    root = tmp_path / "p"
    (root / "docs" / "adr").mkdir(parents=True)
    (root / "docs" / "adr" / "001.md").write_text("# " + "A" * 10000 + "\n")
    add_access(conn, pid["alpha"], root)
    adr.run(conn, now=now, sources={})
    assert len(conn.execute("SELECT title FROM decisions").fetchone()[0]) <= adr.TITLE_MAX


def test_adr_symlink_outside_ignored_and_same_path_two_projects(conn, pid, tmp_path, now):
    for slug in ("alpha", "beta"):
        root = tmp_path / slug
        (root / "docs" / "adr").mkdir(parents=True)
        (root / "docs" / "adr" / "001.md").write_text(f"# ADR {slug}\n")
        add_access(conn, pid[slug], root)
    os.symlink("/etc/passwd", tmp_path / "alpha" / "docs" / "adr" / "evil.md")
    res = adr.run(conn, now=now, sources={})
    rows = conn.execute("SELECT project_id, path, title FROM decisions").fetchall()
    assert len(rows) == 2 and res.warnings


# ------------------------------------------------------------------ git

def test_git_nonexistent_and_non_repo(conn, pid, tmp_path, now):
    add_access(conn, pid["alpha"], tmp_path / "nao-existe")
    plain = tmp_path / "plain"
    plain.mkdir()
    add_access(conn, pid["beta"], plain)
    res = git.run(conn, now=now, sources={})
    rows = conn.execute("SELECT ok FROM git_state").fetchall()
    assert [r[0] for r in rows] == [0, 0] and res.ok and res.items == 0


def test_git_hang_times_out(conn, pid, tmp_path, now, monkeypatch):
    add_access(conn, pid["alpha"], tmp_path)
    def hang(path, args, timeout):
        raise TimeoutError("timeout após 10s")
    res = git.run(conn, now=now, sources={"git_run": hang})
    row = conn.execute("SELECT ok, error FROM git_state").fetchone()
    assert row["ok"] == 0 and "timeout" in row["error"]


def test_git_real_timeout_kills_process(tmp_path):
    from server.collectors._util import run_cmd
    with pytest.raises(TimeoutError):
        run_cmd(["sleep", "10"], 0.3)


def test_git_hostile_repo_config_does_not_execute(conn, pid, tmp_path, now):
    from tests.blue.test_collectors_blue import make_repo
    repo = tmp_path / "r"
    repo.mkdir()
    make_repo(repo)
    marker = tmp_path / "pwned"
    cfg = (repo / ".git" / "config")
    cfg.write_text(cfg.read_text() + f"\n[core]\n\tfsmonitor = touch {marker}\n")
    hook = repo / ".git" / "hooks" / "post-index-change"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
    hook.chmod(0o755)
    add_access(conn, pid["alpha"], repo)
    git.run(conn, now=now, sources={})
    assert not marker.exists()


def test_git_never_writes_index_lock(conn, pid, tmp_path, now):
    from tests.blue.test_collectors_blue import make_repo
    repo = tmp_path / "r"
    repo.mkdir()
    make_repo(repo)
    before = (repo / ".git" / "index").stat().st_mtime_ns
    add_access(conn, pid["alpha"], repo)
    git.run(conn, now=now, sources={})
    assert (repo / ".git" / "index").stat().st_mtime_ns == before


# ------------------------------------------------------------------ docker / notificações

def test_docker_absent_binary_real(conn, now, monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent")
    res = docker.run(conn, now=now, sources={"docker_map": {}})
    assert res.status == "unavailable"


def test_docker_garbage_output_no_crash(conn, now):
    out = "\x00\xff{{{\n[1,2]\n{\"Names\": null}\n" + '{"Names":"ok","State":"running"}\n'
    res = docker.run(conn, now=now, sources={"docker_ps": lambda: out, "docker_map": {"a": "ok"}})
    assert res.ok and res.detail["running"] >= 1


def test_notifications_missing_corrupt_and_readonly(conn, tmp_path, now):
    assert notificacoes.run(conn, now=now, sources={"notifications_db": str(tmp_path / "nope.db")}).status == "unavailable"
    bad = tmp_path / "bad.db"
    bad.write_bytes(os.urandom(4096))
    assert notificacoes.run(conn, now=now, sources={"notifications_db": str(bad)}).status == "unavailable"
    good = tmp_path / "good.db"
    c = sqlite3.connect(good)
    c.execute("CREATE TABLE notifications (id INTEGER PRIMARY KEY, created_at TEXT, name TEXT, state TEXT)")
    c.execute("INSERT INTO notifications (created_at, name, state) VALUES ('a','b','c')")
    c.commit()
    c.close()
    before = (good.stat().st_mtime_ns, good.read_bytes())
    res = notificacoes.run(conn, now=now, sources={"notifications_db": str(good)})
    assert res.ok and (good.stat().st_mtime_ns, good.read_bytes()) == before
    os.chmod(good, 0o000)
    try:
        if os.geteuid() != 0:
            assert notificacoes.run(conn, now=now, sources={"notifications_db": str(good)}).status == "unavailable"
    finally:
        os.chmod(good, 0o644)


def test_notifications_without_table_unavailable(conn, tmp_path, now):
    p = tmp_path / "empty.db"
    sqlite3.connect(p).close()
    assert notificacoes.run(conn, now=now, sources={"notifications_db": str(p)}).status == "unavailable"


def test_notifications_write_attempt_impossible(tmp_path):
    p = tmp_path / "w.db"
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE notifications (id INTEGER PRIMARY KEY)")
    c.commit()
    c.close()
    ro = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError):
        ro.execute("INSERT INTO notifications DEFAULT VALUES")


# ------------------------------------------------------------------ executor

def test_db_locked_by_other_connection_busy(tmp_path, monkeypatch, conn, now):
    from server.db import connect
    other = connect()
    other.execute("BEGIN EXCLUSIVE")
    try:
        code = collect.main(["--once", "--only", "quotas"], now=now,
                            sources={"quotas_agent_control": lambda: AGENT_CONTROL, "quotas_rate_limiter": lambda: RATE})
        assert code == 3  # banco indisponível: erro limpo, sem traceback
    finally:
        other.rollback()
        other.close()


def test_two_executors_claim_each_request_once(conn, now):
    for _ in range(30):
        conn.execute("INSERT INTO collect_requests (collector, requested_by) VALUES ('todo','hil')")
    conn.commit()
    from server.db import connect
    claimed, lock = [], threading.Lock()

    def worker():
        c = connect()
        try:
            while True:
                r = collect.claim_request(c, now)
                if r is None:
                    return
                with lock:
                    claimed.append(r["id"])
        finally:
            c.close()

    ts = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(claimed) == list(range(1, 31)) and len(set(claimed)) == 30


def test_two_collect_processes_run_request_once(client, conn, now, tmp_path):
    rid = client.post("/api/sync", json={"collector": "todo"}).json()["id"]
    results = []
    def go():
        results.append(collect.process_requests(__import__("server.db", fromlist=["x"]).connect(), now, {}, 20))
    ts = [threading.Thread(target=go) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum(r.count(rid) for r in results) == 1
    assert conn.execute("SELECT COUNT(*) FROM collector_runs WHERE collector='todo'").fetchone()[0] == 1


def test_orphan_running_request_is_reaped(conn, now):
    conn.execute("INSERT INTO collect_requests (collector, requested_by, state, started_at) VALUES ('git','hil','running',?)",
                 (iso(now - timedelta(hours=1)),))
    conn.commit()
    assert collect.reap_orphans(conn, now) == 1
    assert conn.execute("SELECT state FROM collect_requests").fetchone()[0] == "failed"


def test_unknown_collector_in_request_row_fails_cleanly(conn, now):
    conn.execute("INSERT INTO collect_requests (collector, requested_by) VALUES ('; rm -rf /','hil')")
    conn.commit()
    collect.process_requests(conn, now, {}, 5)
    r = conn.execute("SELECT state, error FROM collect_requests").fetchone()
    assert r["state"] == "failed" and "desconhecido" in r["error"]


def test_never_ending_collector_does_not_block_others(conn, now):
    import time as _t
    src = {"docker_ps": lambda: _t.sleep(30), "docker_map": {}, "quotas_agent_control": lambda: AGENT_CONTROL,
           "quotas_rate_limiter": lambda: RATE}
    t0 = _t.monotonic()
    s = collect.run_cycle(now, only=["docker", "quotas"], sources=src, timeout=0.5)
    assert _t.monotonic() - t0 < 5 and s["ran"]["docker"] == "failed" and s["ran"]["quotas"] == "ok"


def test_cli_rejects_unknown_only(capsys):
    assert collect.main(["--once", "--only", "git;rm"]) == 2


def test_error_text_redacts_secrets():
    s = redact("falhou https://user:hunter2@host/x token=abc Authorization: Bearer zzz password: p4ss")
    for leak in ("hunter2", "abc", "zzz", "p4ss"):
        assert leak not in s


def test_error_with_secret_is_redacted_and_truncated_in_runs(conn, now):
    def boom():
        raise RuntimeError("https://u:SUPERSECRET@h/ " + "x" * 5000)
    s = collect.run_cycle(now, only=["docker"], sources={"docker_ps": boom, "docker_map": {}})
    row = conn.execute("SELECT error FROM collector_runs WHERE collector='docker'").fetchone()
    assert "SUPERSECRET" not in row[0] and len(row[0]) <= 500


# ------------------------------------------------------------------ API /api/sync

@pytest.mark.parametrize("body", [
    {"collector": "; rm -rf /"}, {"collector": "git", "extra": 1}, {"collector": ["git"]}, {"collector": 5},
    {"collector": "../../etc"}, {"collector": "GIT"}, {"collector": "sqlite"}, {"database_id": 1}, [], "git",
])
def test_sync_rejects_bad_payload(client, conn, body):
    assert client.post("/api/sync", json=body).status_code == 422
    assert conn.execute("SELECT COUNT(*) FROM collect_requests").fetchone()[0] == 0


def test_sync_10k_requests_are_deduplicated(client, conn):
    ids = {client.post("/api/sync", json={"collector": "git"}).json()["id"] for _ in range(300)}
    assert len(ids) == 1
    assert conn.execute("SELECT COUNT(*) FROM collect_requests").fetchone()[0] == 1


def test_sync_all_names_bounded_pending(client, conn):
    from server.api_collect import CollectorName
    names = CollectorName.__args__
    for _ in range(5):
        for n in names:
            client.post("/api/sync", json={"collector": n})
    assert conn.execute("SELECT COUNT(*) FROM collect_requests").fetchone()[0] == len(names)


def test_sync_invalid_actor_header(client):
    assert client.post("/api/sync", json={}, headers={"X-Actor": "a b; DROP"}).status_code == 422


def test_sync_does_not_execute_anything(client, conn, monkeypatch):
    import subprocess
    def forbid(*a, **k):
        raise AssertionError("handler executou subprocesso")
    monkeypatch.setattr(subprocess, "run", forbid)
    monkeypatch.setattr(subprocess, "Popen", forbid)
    assert client.post("/api/sync", json={"collector": "git"}).status_code == 202
    assert client.get("/api/collect/status").status_code == 200
    assert client.get("/api/projects").status_code == 200


def test_sync_after_done_creates_new_request(client, conn, now):
    a = client.post("/api/sync", json={"collector": "todo"}).json()
    collect.process_requests(conn, now, {}, 10)
    b = client.post("/api/sync", json={"collector": "todo"}).json()
    assert b["id"] != a["id"] and b["deduped"] is False


def test_collect_status_shows_pending_age(client, conn):
    client.post("/api/sync", json={})
    body = client.get("/api/collect/status").json()
    assert body["pending_requests"] == 1 and body["oldest_pending_age_s"] is not None


# ------------------------------------------------------------------ derive

def test_all_signals_unknown_is_not_green(conn, pid, now):
    p = conn.execute("SELECT * FROM projects WHERE slug='gamma'").fetchone()
    d = derive.derive_project(conn, p, now)
    assert d["operation"]["level"] == "unknown"
    # sem dado e sem próxima ação (neutra): tudo desconhecido, então o nível é "unknown", nunca verde
    assert d["momentum"]["signals"]["commit"]["level"] == "unknown"
    assert d["momentum"]["signals"]["next_action"]["level"] == "unknown"
    assert d["level"] == "unknown"


def test_unknown_signal_never_makes_red(conn, pid, now):
    add_link(conn, pid["alpha"], "https://a.example/")
    add_access(conn, pid["alpha"], "/x")
    p = conn.execute("SELECT * FROM projects WHERE slug='alpha'").fetchone()
    d = derive.derive_project(conn, p, now)
    assert d["level"] != "red" and d["unknown"]


def test_deploy_failed_red_and_old_yellow(conn, pid, now):
    p = conn.execute("SELECT * FROM projects WHERE slug='alpha'").fetchone()
    conn.execute("INSERT INTO deploys (project_id, ts, ok) VALUES (?,?,0)", (pid["alpha"], iso(now)))
    conn.commit()
    assert derive.derive_project(conn, p, now)["operation"]["signals"]["deploy"]["level"] == "red"
    conn.execute("INSERT INTO deploys (project_id, ts, ok) VALUES (?,?,1)", (pid["alpha"], iso(now - timedelta(days=9))))
    conn.commit()
    assert derive.derive_project(conn, p, now)["operation"]["signals"]["deploy"]["level"] == "yellow"


def test_corrupt_timestamps_do_not_crash(conn, pid, now):
    mark_run(conn, "git", now)
    add_access(conn, pid["alpha"], "/x")
    conn.execute("INSERT INTO git_state (project_id, ts, ok, last_commit_at) VALUES (?,?,1,'not-a-date')", (pid["alpha"], iso(now)))
    conn.execute("INSERT INTO collector_runs (collector, started_at, ok) VALUES ('http','garbage',1)")
    conn.commit()
    p = conn.execute("SELECT * FROM projects WHERE slug='alpha'").fetchone()
    derive.derive_project(conn, p, now)
    derive.server_health(conn, now)


def test_server_health_degraded_when_collector_failed(conn, now):
    mark_run(conn, "git", now, ok=0)
    mark_run(conn, "todo", now)
    h = derive.server_health(conn, now)
    assert h["state"] == "degraded" and "git: failed" in h["problems"]
