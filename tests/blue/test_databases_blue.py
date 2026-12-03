"""Azuis da tarefa 06 (Bancos SQLite): coletor só leitura, janelas do quick_check, sinal no RAG, registro, API e scan."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import timedelta

import pytest

from server import collect, derive, dbreg, thresholds
from server.collectors import iso
from server.collectors import sqlite as sq
from tests.authkit import ALL, add_agent, bearer


# ------------------------------------------------------------------ helpers

def mkdb(path, wal=False, rows=3, extra_sql=()):
    c = sqlite3.connect(str(path))
    if wal:
        c.execute("PRAGMA journal_mode=WAL")
    c.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    c.executemany("INSERT INTO t (v) VALUES (?)", [("x" * 50,)] * rows)
    for s in extra_sql:
        c.execute(s)
    c.commit()
    return c          # quem pede WAL fica com a conexão aberta (mantém -wal e -shm)


def reg(conn, path, project=None, **kw):
    pid = conn.execute("SELECT id FROM projects WHERE slug = ?", (project,)).fetchone()[0] if project else None
    cur = conn.execute(
        "INSERT INTO databases (project_id, label, engine, scope, path, critical, budget_mb) VALUES (?,?,?,?,?,?,?)",
        (pid, kw.get("label", os.path.basename(str(path))), kw.get("engine", "sqlite"), kw.get("scope", "local"),
         str(path) if kw.get("engine", "sqlite") == "sqlite" else None, kw.get("critical", 0), kw.get("budget_mb")))
    conn.commit()
    return cur.lastrowid


def collect_now(conn, now, **src):
    return sq.run(conn, now=now, sources=src)


def last(conn, db_id):
    return conn.execute("SELECT * FROM db_stats WHERE database_id = ? ORDER BY id DESC LIMIT 1", (db_id,)).fetchone()


def digest(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def mark_sqlite_ok(conn, now):
    conn.execute("INSERT INTO collector_runs (collector, started_at, ended_at, ok, items) VALUES ('sqlite',?,?,1,1)",
                 (iso(now), iso(now)))
    conn.commit()


def owner(client_headers=None):
    return {"X-Actor": "hil"}


# ------------------------------------------------------------------ verificação do .todo/06

def test_wal_db_opens_ro_and_records_stats(conn, now, tmp_path):
    p = tmp_path / "devotio.sqlite"
    live = mkdb(p, wal=True)
    assert os.path.exists(str(p) + "-wal") and os.path.exists(str(p) + "-shm")
    i = reg(conn, p)
    res = collect_now(conn, now)
    live.close()
    r = last(conn, i)
    assert res.ok and r["ok"] == 1 and r["error"] is None
    assert r["journal_mode"] == "wal" and r["page_size"] > 0 and r["page_count"] > 0 and r["table_count"] == 1
    assert r["wal_bytes"] > 0 and r["shm_bytes"] > 0 and r["size_bytes"] > 0
    assert len(r["schema_hash"]) == 64 and r["open_ms"] is not None and r["last_write_at"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignora permissão de pasta")
def test_wal_without_shm_in_readonly_dir_is_an_error_not_green(conn, now, tmp_path):
    d = tmp_path / "ro"
    d.mkdir()
    p = d / "a.sqlite"
    mkdb(p, wal=True).close()
    for suffix in ("-wal", "-shm"):
        if os.path.exists(str(p) + suffix):
            os.remove(str(p) + suffix)
    os.chmod(d, 0o555)
    try:
        i = reg(conn, p)
        collect_now(conn, now)
        r = last(conn, i)
        assert r["ok"] == 0 and "-shm" in r["error"]
    finally:
        os.chmod(d, 0o755)
    sig = derive.database_items(conn, {"sqlite": {"state": "ok"}}, thresholds.Thresholds())[0]
    assert sig["level"] == "red"


def test_quick_check_returns_ok(conn, now, tmp_path):
    p = tmp_path / "notifications.db"
    mkdb(p).close()
    i = reg(conn, p)
    collect_now(conn, now)
    r = last(conn, i)
    assert r["quick_check_ok"] == 1 and r["quick_check_msg"] == "ok" and r["quick_check_ms"] is not None


def test_removed_file_turns_red_and_stays_on_screen(conn, client, now, tmp_path, monkeypatch):
    monkeypatch.setattr(derive, "_utcnow", lambda: now)
    p = tmp_path / "gone.db"
    mkdb(p).close()
    i = reg(conn, p)
    collect_now(conn, now)
    os.remove(p)
    mark_sqlite_ok(conn, now)
    res = collect_now(conn, now + timedelta(minutes=15))
    r = last(conn, i)
    assert res.ok and r["ok"] == 0 and r["error"] == "arquivo não existe"
    body = client.get("/api/databases").json()
    item = next(d for d in body["databases"] if d["id"] == i)
    assert item["level"] == "red" and "não existe" in item["reason"]


def test_schema_change_creates_event(conn, now, tmp_path):
    p = tmp_path / "m.db"
    c = mkdb(p)
    i = reg(conn, p, label="meu-banco")
    collect_now(conn, now)
    h1 = last(conn, i)["schema_hash"]
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0     # primeira coleta não alarma
    c.execute("CREATE TABLE novo (a)")
    c.commit()
    c.close()
    collect_now(conn, now + timedelta(minutes=15))
    h2 = last(conn, i)["schema_hash"]
    assert h1 != h2
    ev = conn.execute("SELECT * FROM events").fetchall()
    assert len(ev) == 1 and ev[0]["kind"] == "note" and ev[0]["severity"] == "warning"
    assert "meu-banco" in ev[0]["body"] and h1[:12] in ev[0]["body"] and h2[:12] in ev[0]["body"]
    assert h1 not in ev[0]["body"]          # truncado
    collect_now(conn, now + timedelta(minutes=30))
    assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1   # sem repetir


def test_same_schema_gives_same_hash(conn, now, tmp_path):
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    mkdb(a).close()
    mkdb(b, rows=99).close()
    ia, ib = reg(conn, a), reg(conn, b)
    collect_now(conn, now)
    assert last(conn, ia)["schema_hash"] == last(conn, ib)["schema_hash"]


@pytest.mark.parametrize("wal", [False, True])
def test_collection_leaves_db_mtime_and_content_untouched(conn, now, tmp_path, wal):
    p = tmp_path / "m.db"
    live = mkdb(p, wal=wal)
    if not wal:
        live.close()
    os.utime(p, (1_700_000_000, 1_700_000_000))
    before = (os.stat(p).st_mtime_ns, os.stat(p).st_size, digest(p))
    reg(conn, p)
    for k in range(3):
        collect_now(conn, now + timedelta(minutes=15 * k), sqlite_force_check=True)
    after = (os.stat(p).st_mtime_ns, os.stat(p).st_size, digest(p))
    assert before == after
    if wal:
        live.close()


def test_scan_ignores_artifact_dirs(tmp_path):
    root = tmp_path / "root"
    for d in (".wrangler", ".mypy_cache", "node_modules/x", "backups", ".git"):
        (root / d).mkdir(parents=True)
        mkdb(root / d / "skip.db").close()
    (root / "app" / "data").mkdir(parents=True)
    mkdb(root / "app" / "data" / "real.sqlite3").close()
    (root / "app" / "notes.db").write_text("isto não é sqlite")
    found = dbreg.scan([str(root)])
    assert [os.path.basename(c["path"]) for c in found] == ["real.sqlite3"]


# ------------------------------------------------------------------ janelas do quick_check (régua do usuário)

def test_check_window_small_db_weekly(conn, now, tmp_path):
    p = tmp_path / "s.db"
    mkdb(p).close()
    i = reg(conn, p)
    collect_now(conn, now)
    assert last(conn, i)["quick_check_ok"] == 1
    collect_now(conn, now + timedelta(days=6))
    assert last(conn, i)["quick_check_ok"] is None                       # dentro da janela
    collect_now(conn, now + timedelta(days=7, minutes=1))
    assert last(conn, i)["quick_check_ok"] == 1                          # venceu


def test_check_window_large_db_monthly_and_skip(monkeypatch):
    c = thresholds.Thresholds().database
    assert (c.quick_check_small_days, c.quick_check_large_days) == (7, 30)
    assert (c.quick_check_large_mb, c.skip_check_above_mb, c.wal_warn_mb, c.freelist_warn_pct) == (200, 2048, 64, 25)
    mb = 1024 * 1024
    assert sq.check_interval_days(10 * mb, c) == 7
    assert sq.check_interval_days(200 * mb, c) == 7
    assert sq.check_interval_days(201 * mb, c) == 30
    assert sq.check_interval_days(2048 * mb, c) == 30
    assert sq.check_interval_days(2049 * mb, c) is None


def test_check_due_logic(now):
    c = thresholds.Thresholds().database
    mb = 1024 * 1024
    assert sq.check_due(None, 1 * mb, c, now, False)
    assert not sq.check_due(iso(now - timedelta(days=29)), 300 * mb, c, now, False)
    assert sq.check_due(iso(now - timedelta(days=31)), 300 * mb, c, now, False)
    assert not sq.check_due(None, 3000 * mb, c, now, True)                 # nem forçado acima do pulo
    assert sq.check_due(iso(now - timedelta(days=1)), 1 * mb, c, now, True)


def test_check_windows_follow_user_ruler(conn, now, tmp_path):
    conn.execute("INSERT INTO ui_settings (key, value_json) VALUES (?, ?)",
                 (thresholds.KEY, json.dumps({"database": {"quick_check_small_days": 1}})))
    conn.commit()
    p = tmp_path / "s.db"
    mkdb(p).close()
    i = reg(conn, p)
    collect_now(conn, now)
    collect_now(conn, now + timedelta(days=1, minutes=1))
    assert last(conn, i)["quick_check_ok"] == 1


def test_oversized_db_skips_check_with_message(conn, now, tmp_path):
    conn.execute("INSERT INTO ui_settings (key, value_json) VALUES (?, ?)",
                 (thresholds.KEY, json.dumps({"database": {"quick_check_large_mb": 0, "skip_check_above_mb": 0.0001}})))
    conn.commit()
    p = tmp_path / "big.db"
    mkdb(p, rows=300).close()
    i = reg(conn, p)
    collect_now(conn, now, sqlite_force_check=True)
    r = last(conn, i)
    assert r["ok"] == 1 and r["quick_check_ok"] is None and "não verificado" in r["quick_check_msg"]


# ------------------------------------------------------------------ régua e sinal

def _item(conn, now, monkeypatch=None):
    states = {"sqlite": {"state": "ok", "age_s": 0}}
    return derive.database_items(conn, states, thresholds.load(conn))


def fake_stats(conn, i, **kw):
    base = dict(ok=1, size_bytes=1024 * 1024, wal_bytes=0, shm_bytes=0, page_size=4096, page_count=1000,
                freelist_count=0, quick_check_ok=1, quick_check_msg="ok")
    base.update(kw)
    cols = ["database_id", "ts"] + list(base)
    conn.execute(f"INSERT INTO db_stats ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                 (i, "2026-12-02T12:00:00Z", *base.values()))
    conn.commit()


def test_budget_bands(conn, tmp_path):
    p = tmp_path / "b.db"
    mkdb(p).close()
    i = reg(conn, p, budget_mb=100)
    for mb, level in ((79, "green"), (80, "yellow"), (100, "yellow"), (101, "red")):
        conn.execute("DELETE FROM db_stats")
        fake_stats(conn, i, size_bytes=mb * 1024 * 1024)
        it = _item(conn, None)[0]
        assert it["level"] == level, (mb, it)
    assert "orçamento" in it["reason"]


def test_wal_and_freelist_bands(conn, tmp_path):
    p = tmp_path / "b.db"
    mkdb(p).close()
    i = reg(conn, p)
    fake_stats(conn, i, wal_bytes=64 * 1024 * 1024)
    assert _item(conn, None)[0]["level"] == "green"
    conn.execute("DELETE FROM db_stats")
    fake_stats(conn, i, wal_bytes=65 * 1024 * 1024)
    it = _item(conn, None)[0]
    assert it["level"] == "yellow" and "WAL" in it["reason"]
    conn.execute("DELETE FROM db_stats")
    fake_stats(conn, i, freelist_count=250)
    assert _item(conn, None)[0]["level"] == "green"
    conn.execute("DELETE FROM db_stats")
    fake_stats(conn, i, freelist_count=251)
    it = _item(conn, None)[0]
    assert it["level"] == "yellow" and "livres" in it["reason"]


def test_failed_quick_check_is_red(conn, tmp_path):
    p = tmp_path / "b.db"
    mkdb(p).close()
    i = reg(conn, p)
    fake_stats(conn, i, quick_check_ok=0, quick_check_msg="page 3 is never used")
    it = _item(conn, None)[0]
    assert it["level"] == "red" and "quick_check" in it["reason"]


def test_bands_follow_user_ruler(conn, tmp_path):
    p = tmp_path / "b.db"
    mkdb(p).close()
    i = reg(conn, p)
    fake_stats(conn, i, wal_bytes=10 * 1024 * 1024)
    conn.execute("INSERT INTO ui_settings (key, value_json) VALUES (?, ?)",
                 (thresholds.KEY, json.dumps({"database": {"wal_warn_mb": 5}})))
    conn.commit()
    assert _item(conn, None)[0]["level"] == "yellow"


def test_no_data_is_unknown(conn, tmp_path):
    p = tmp_path / "b.db"
    mkdb(p).close()
    reg(conn, p, project="alpha")
    states = {"sqlite": {"state": "ok", "age_s": 0}}
    sg = derive.database_signal(conn, conn.execute("SELECT id FROM projects WHERE slug='alpha'").fetchone()[0], states)
    assert sg["level"] == "unknown"


def test_collector_never_ran_is_unknown_not_green(conn, tmp_path, pid):
    p = tmp_path / "b.db"
    mkdb(p).close()
    i = reg(conn, p, project="alpha")
    fake_stats(conn, i)
    states = derive.collector_states(conn)
    sg = derive.database_signal(conn, pid["alpha"], states)
    assert sg["level"] == "unknown" and "nunca rodou" in sg["reason"]


def test_worst_db_drives_project_rag_and_names_it(conn, now, tmp_path, pid):
    mark_sqlite_ok(conn, now)
    a, b = tmp_path / "ok.db", tmp_path / "bad.db"
    mkdb(a).close()
    mkdb(b).close()
    ia, ib = reg(conn, a, project="alpha", label="bom"), reg(conn, b, project="alpha", label="ruim")
    fake_stats(conn, ia)
    fake_stats(conn, ib, quick_check_ok=0, quick_check_msg="corrompido")
    p = conn.execute("SELECT * FROM projects WHERE slug='alpha'").fetchone()
    d = derive.derive_project(conn, p, now)
    s = d["operation"]["signals"]["db.health"]
    assert s["level"] == "red" and "ruim" in s["reason"] and "bom" not in s["reason"]
    assert d["level"] == "red" and "db.health" in d["reason"] and "ruim" in d["reason"]


def test_db_without_project_not_in_any_rag_but_in_infra(conn, client, now, tmp_path, pid, monkeypatch):
    monkeypatch.setattr(derive, "_utcnow", lambda: now)
    mark_sqlite_ok(conn, now)
    b = tmp_path / "orfao.db"
    mkdb(b).close()
    i = reg(conn, b)
    fake_stats(conn, i, quick_check_ok=0, quick_check_msg="x")
    for slug in ("alpha", "beta", "gamma"):
        p = conn.execute("SELECT * FROM projects WHERE slug=?", (slug,)).fetchone()
        assert "db.health" not in derive.derive_project(conn, p, now)["operation"]["signals"]
    blk = client.get("/api/infra").json()["databases"]
    assert blk["counts"]["red"] == 1 and blk["worst"][0]["id"] == i


def test_non_sqlite_engine_is_not_monitored(conn, client, now, pid, monkeypatch):
    monkeypatch.setattr(derive, "_utcnow", lambda: now)
    i = reg(conn, None, project="alpha", engine="convex", label="convex prod", scope="production")
    body = client.get("/api/databases").json()
    it = next(d for d in body["databases"] if d["id"] == i)
    assert it["monitored"] is False and it["reason"] == "não monitorado" and it["level"] == "unknown"
    assert client.get("/api/infra").json()["databases"]["unmonitored"] == 1
    p = conn.execute("SELECT * FROM projects WHERE slug='alpha'").fetchone()
    assert "db.health" not in derive.derive_project(conn, p, now)["operation"]["signals"]


def test_signal_can_be_disabled_by_user(conn, now, tmp_path, pid):
    mark_sqlite_ok(conn, now)
    b = tmp_path / "x.db"
    mkdb(b).close()
    i = reg(conn, b, project="alpha")
    fake_stats(conn, i, quick_check_ok=0, quick_check_msg="x")
    conn.execute("INSERT INTO ui_settings (key, value_json) VALUES (?, ?)",
                 (thresholds.KEY, json.dumps({"database": {"enabled": False}})))
    conn.commit()
    p = conn.execute("SELECT * FROM projects WHERE slug='alpha'").fetchone()
    d = derive.derive_project(conn, p, now)
    assert "db.health" not in d["operation"]["signals"] and "db.health" in d["disabled"]


# ------------------------------------------------------------------ régua: validação e tela de configuração

def test_threshold_defaults_and_validation(client):
    eff = client.get("/api/settings/thresholds").json()["effective"]["database"]
    assert eff["wal_warn_mb"] == 64 and eff["freelist_warn_pct"] == 25 and eff["skip_check_above_mb"] == 2048
    assert eff["quick_check_small_days"] == 7 and eff["quick_check_large_days"] == 30 and eff["quick_check_large_mb"] == 200
    ok = client.put("/api/settings/thresholds", json={"database": {"wal_warn_mb": 128}})
    assert ok.status_code == 200 and ok.json()["effective"]["database"]["wal_warn_mb"] == 128
    for bad in ({"freelist_warn_pct": 101}, {"wal_warn_mb": -1}, {"quick_check_large_mb": 5000},
                {"quick_check_small_days": 0}, {"skip_check_above_mb": "x"}):
        r = client.put("/api/settings/thresholds", json={"database": bad})
        assert r.status_code == 422, bad


def test_config_page_exposes_new_fields():
    html = open(os.path.join(os.path.dirname(__file__), "..", "..", "web", "config", "index.html"), encoding="utf-8").read()
    for f in ("wal_warn_mb", "freelist_warn_pct", "quick_check_small_days", "quick_check_large_days",
              "quick_check_large_mb", "skip_check_above_mb"):
        assert f in html


# ------------------------------------------------------------------ registro (CLI e API)

def test_cli_add_list_remove(conn, tmp_path, capsys, pid):
    p = tmp_path / "app.db"
    mkdb(p).close()
    assert dbreg.main(["add", str(p), "--project", "alpha", "--label", "app", "--scope", "production", "--role", "app",
                       "--critical", "--budget-mb", "50"]) == 0
    rec = json.loads(capsys.readouterr().out)
    row = conn.execute("SELECT * FROM databases WHERE id = ?", (rec["id"],)).fetchone()
    assert row["critical"] == 1 and row["budget_mb"] == 50 and row["scope"] == "production" and row["project_id"] == pid["alpha"]
    assert dbreg.main(["list"]) == 0 and "app" in capsys.readouterr().out
    assert dbreg.main(["remove", str(rec["id"])]) == 0
    assert conn.execute("SELECT COUNT(*) FROM databases").fetchone()[0] == 0
    assert os.path.exists(p)                                   # remove só do registro
    assert dbreg.main(["remove", "999"]) == 1


def test_cli_scan_never_writes(conn, tmp_path, capsys):
    (tmp_path / "r").mkdir()
    mkdb(tmp_path / "r" / "a.db").close()
    before = conn.execute("SELECT COUNT(*) FROM databases").fetchone()[0]
    assert dbreg.main(["scan", str(tmp_path / "r")]) == 0
    assert "a.db" in capsys.readouterr().out
    assert conn.execute("SELECT COUNT(*) FROM databases").fetchone()[0] == before


def test_scan_suggests_project_from_path():
    assert dbreg.suggest_project("/data/git/z-one/devotio/.data/x.sqlite") == "devotio"
    assert dbreg.suggest_project("/home/x/y.db") is None


def test_api_register_list_detail_delete(conn, client, now, tmp_path, pid, monkeypatch):
    monkeypatch.setattr(derive, "_utcnow", lambda: now)
    p = tmp_path / "a.db"
    mkdb(p).close()
    r = client.post("/api/databases", json={"path": str(p), "project": "alpha", "critical": True, "budget_mb": 10})
    assert r.status_code == 201, r.text
    i = r.json()["id"]
    mark_sqlite_ok(conn, now)
    collect_now(conn, now)
    body = client.get("/api/databases").json()
    it = body["databases"][0]
    assert it["id"] == i and it["level"] == "green" and it["stats"]["table_count"] == 1 and it["quick_check"]["ok"] is True
    assert body["worst_id"] == i
    det = client.get(f"/api/databases/{i}").json()
    assert len(det["history"]) == 1 and det["growth_24h"] is None
    assert client.delete(f"/api/databases/{i}").status_code == 200
    assert client.get(f"/api/databases/{i}").status_code == 404
    assert conn.execute("SELECT COUNT(*) FROM db_stats").fetchone()[0] == 0     # cascata


def test_detail_history_is_last_48_and_growth_24h(conn, client, now, tmp_path, monkeypatch):
    monkeypatch.setattr(derive, "_utcnow", lambda: now)
    p = tmp_path / "g.db"
    mkdb(p).close()
    i = reg(conn, p)
    for k in range(60):
        ts = now - timedelta(hours=60 - k)
        conn.execute("INSERT INTO db_stats (database_id, ts, ok, size_bytes, wal_bytes, shm_bytes) VALUES (?,?,1,?,0,0)",
                     (i, iso(ts), 1000 + k * 10))
    conn.commit()
    det = client.get(f"/api/databases/{i}").json()
    assert len(det["history"]) == 48 and det["history"][0]["ts"] < det["history"][-1]["ts"]
    g = det["growth_24h"]
    assert g["bytes"] > 0 and g["span_s"] <= 86400 and g["pct"] > 0


def test_check_request_dedupe_and_permissions(conn, client, tmp_path, pid):
    p = tmp_path / "a.db"
    mkdb(p).close()
    i = reg(conn, p, project="alpha")
    tok = add_agent(conn, "editor", [("projetos", "alpha", ["editar"])])
    r1 = client.post(f"/api/databases/{i}/check", headers=bearer(tok))
    r2 = client.post(f"/api/databases/{i}/check", headers=bearer(tok))
    assert r1.status_code == 202 and not r1.json()["deduped"] and r2.json()["deduped"] and r2.json()["id"] == r1.json()["id"]
    assert conn.execute("SELECT COUNT(*) FROM collect_requests WHERE database_id = ?", (i,)).fetchone()[0] == 1
    tok2 = add_agent(conn, "leitor", [("projetos", "alpha", ["criar"])])
    assert client.post(f"/api/databases/{i}/check", headers=bearer(tok2)).status_code == 403


def test_check_of_orphan_db_is_owner_only(conn, client, tmp_path):
    p = tmp_path / "o.db"
    mkdb(p).close()
    i = reg(conn, p)
    tok = add_agent(conn, "tudo", [("projetos", None, ALL), ("servidor", None, ALL)])
    assert client.post(f"/api/databases/{i}/check", headers=bearer(tok)).status_code == 403
    assert client.post(f"/api/databases/{i}/check").status_code == 202


def test_sync_dedupe_not_confused_by_db_check(conn, client, tmp_path):
    p = tmp_path / "a.db"
    mkdb(p).close()
    i = reg(conn, p)
    client.post(f"/api/databases/{i}/check")
    r = client.post("/api/sync", json={"collector": "git"})
    assert r.status_code == 202 and not r.json()["deduped"]


# ------------------------------------------------------------------ pedidos, executor e retenção

def test_request_runs_only_that_db_and_forces_check(conn, now, tmp_path, monkeypatch):
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    mkdb(a).close()
    mkdb(b).close()
    ia, ib = reg(conn, a), reg(conn, b)
    collect_now(conn, now)                              # ambos já verificados agora
    n_runs = conn.execute("SELECT COUNT(*) FROM collector_runs").fetchone()[0]
    conn.execute("INSERT INTO collect_requests (collector, database_id, requested_by) VALUES ('sqlite', ?, 'hil')", (ib,))
    conn.commit()
    done = collect.process_requests(conn, now + timedelta(minutes=1), {}, 30)
    assert len(done) == 1
    assert conn.execute("SELECT COUNT(*) FROM db_stats WHERE database_id = ?", (ia,)).fetchone()[0] == 1
    rb = last(conn, ib)
    assert conn.execute("SELECT COUNT(*) FROM db_stats WHERE database_id = ?", (ib,)).fetchone()[0] == 2
    assert rb["quick_check_ok"] == 1                    # forçado, apesar de estar na janela
    assert conn.execute("SELECT state FROM collect_requests").fetchone()[0] == "done"
    assert conn.execute("SELECT COUNT(*) FROM collector_runs").fetchone()[0] == n_runs    # não zera o intervalo


def test_full_cycle_runs_sqlite_collector(conn, now, tmp_path):
    p = tmp_path / "a.db"
    mkdb(p).close()
    i = reg(conn, p)
    s = collect.run_cycle(now, only=["sqlite"])
    assert s["ran"] == {"sqlite": "ok"} and last(conn, i)["ok"] == 1
    assert derive.collector_states(conn, now)["sqlite"]["interval_s"] == 900


def test_retention_thins_db_stats(conn, now, tmp_path):
    p = tmp_path / "a.db"
    mkdb(p).close()
    i = reg(conn, p)
    ins = "INSERT INTO db_stats (database_id, ts, ok, size_bytes) VALUES (?,?,1,1)"
    for h in range(0, 24 * 3, 6):                       # 3 dias, de 6 em 6 horas, há 100 dias
        conn.execute(ins, (i, iso(now - timedelta(days=100) + timedelta(hours=h)), ))
    for h in range(4):                                  # recentes
        conn.execute(ins, (i, iso(now - timedelta(hours=h))))
    conn.execute(ins, (i, iso(now - timedelta(days=400))))
    conn.commit()
    collect.apply_retention(conn, now)
    old = conn.execute("SELECT substr(ts,1,10) d, COUNT(*) n FROM db_stats WHERE ts < ? GROUP BY d",
                       (iso(now - timedelta(days=30)),)).fetchall()
    assert len(old) == 4 and all(r["n"] == 1 for r in old)
    assert conn.execute("SELECT COUNT(*) FROM db_stats WHERE ts >= ?", (iso(now - timedelta(days=30)),)).fetchone()[0] == 4
    assert conn.execute("SELECT COUNT(*) FROM db_stats WHERE ts < ?", (iso(now - timedelta(days=365)),)).fetchone()[0] == 0


# ------------------------------------------------------------------ Hoje

def test_today_alerts_critical_red_db(conn, client, now, tmp_path, pid, monkeypatch):
    monkeypatch.setattr(derive, "_utcnow", lambda: now)
    mark_sqlite_ok(conn, now)
    a, b = tmp_path / "crit.db", tmp_path / "meh.db"
    mkdb(a).close()
    mkdb(b).close()
    ia = reg(conn, a, project="alpha", critical=1, label="banco-critico")
    ib = reg(conn, b, project="alpha", critical=0, label="banco-comum")
    fake_stats(conn, ia, quick_check_ok=0, quick_check_msg="x")
    fake_stats(conn, ib, quick_check_ok=0, quick_check_msg="x")
    t = client.get("/api/today").json()
    assert [a_["label"] for a_ in t["database_alerts"]] == ["banco-critico"]
    assert any("banco-critico" in w for w in t["warnings"]) and not any("banco-comum" in w for w in t["warnings"])


def test_review_page_has_tab_06():
    html = open(os.path.join(os.path.dirname(__file__), "..", "..", "web", "revisao", "index.html"), encoding="utf-8").read()
    assert "06 · Bancos" in html and "databases" in html
