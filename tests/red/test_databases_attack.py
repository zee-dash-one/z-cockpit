"""Vermelhos da tarefa 06: banco hostil, arquivo estranho, travado, symlink, FIFO, relógio e API sem permissão."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from datetime import timedelta

import pytest

from server import collect, derive, dbreg, thresholds
from server.collectors import iso
from server.collectors import sqlite as sq
from tests.authkit import ALL, add_agent, bearer, local_mode  # noqa: F401  (local_mode é fixture)
from tests.blue.test_databases_blue import collect_now, digest, fake_stats, last, mark_sqlite_ok, mkdb, reg

CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def states_ok():
    return {"sqlite": {"state": "ok", "age_s": 0}}


def level_of(conn, i):
    return next(x for x in derive.database_items(conn, states_ok(), thresholds.load(conn)) if x["id"] == i)


# ------------------------------------------------------------------ arquivos estranhos

def test_text_file_named_db(conn, now, tmp_path):
    p = tmp_path / "fake.db"
    p.write_text("isto não é um banco\n" * 50)
    i = reg(conn, p)
    assert collect_now(conn, now).ok
    r = last(conn, i)
    assert r["ok"] == 0 and "cabeçalho" in r["error"] and level_of(conn, i)["level"] == "red"


def test_corrupted_db_is_red_and_cycle_survives(conn, now, tmp_path):
    p = tmp_path / "c.db"
    c = mkdb(p, rows=2000)
    c.close()
    size = os.path.getsize(p)
    with open(p, "r+b") as fh:                   # troca bytes no meio, depois do cabeçalho
        fh.seek(size // 2)
        fh.write(os.urandom(2048))
    good = tmp_path / "g.db"
    mkdb(good).close()
    i, ig = reg(conn, p), reg(conn, good)
    res = collect_now(conn, now)
    assert res.ok and level_of(conn, i)["level"] == "red"
    assert last(conn, ig)["ok"] == 1                        # o outro banco continua medido
    r = last(conn, i)
    assert r["ok"] == 0 or r["quick_check_ok"] == 0


def test_zero_byte_db_is_yellow_cleanup_candidate_and_never_opened(conn, now, tmp_path, client, monkeypatch):
    # Decisão do Hil (03/12/2026): arquivos vazios entram no registro para ele saber que existem.
    p = tmp_path / "z.db"
    p.write_bytes(b"")
    assert client.post("/api/databases", json={"path": str(p)}).status_code == 201
    i = conn.execute("SELECT id FROM databases WHERE path = ?", (str(p),)).fetchone()[0]
    opened = []
    real = sqlite3.connect
    monkeypatch.setattr(sq.sqlite3, "connect", lambda *a, **k: opened.append(a) or real(*a, **k))
    collect_now(conn, now)
    assert not any(str(p) in str(a) for a in opened), "abrir um arquivo vazio criaria um banco"
    assert p.stat().st_size == 0
    item = level_of(conn, i)
    assert item["level"] == "yellow" and "candidato a limpeza" in item["reason"]


def test_text_file_still_refused_at_registration(tmp_path, client):
    p = tmp_path / "t.db"
    p.write_text("não sou banco")
    assert client.post("/api/databases", json={"path": str(p)}).status_code == 422


def test_metadata_only_never_opens_or_reads_the_database(conn, now, tmp_path, client, monkeypatch):
    p = tmp_path / "secreto.db"
    mkdb(p, wal=True)
    assert client.post("/api/databases", json={"path": str(p), "monitor": "metadata"}).status_code == 201
    i = conn.execute("SELECT id FROM databases WHERE path = ?", (str(p),)).fetchone()[0]
    opened, read = [], []
    real_connect, real_open = sqlite3.connect, open
    monkeypatch.setattr(sq.sqlite3, "connect", lambda *a, **k: opened.append(a) or real_connect(*a, **k))
    before = (p.stat().st_mtime, digest(p))
    import builtins
    def spy_open(f, *a, **k):
        if str(f).startswith(str(p)):
            read.append(str(f))
        return real_open(f, *a, **k)
    monkeypatch.setattr(builtins, "open", spy_open)
    collect_now(conn, now)
    monkeypatch.setattr(builtins, "open", real_open)
    assert not any(str(p) in str(a) for a in opened)
    assert read == []
    row = last(conn, i)
    assert row["ok"] == 1 and row["size_bytes"] > 0 and row["page_count"] is None and row["schema_hash"] is None
    assert row["quick_check_ok"] is None and "só metadados" in row["quick_check_msg"]
    assert (p.stat().st_mtime, digest(p)) == before
    item = level_of(conn, i)
    assert item["level"] == "green" and "só metadados" in item["reason"]


def test_metadata_only_missing_file_is_red(conn, now, tmp_path, client):
    p = tmp_path / "m.db"
    mkdb(p)
    assert client.post("/api/databases", json={"path": str(p), "monitor": "metadata"}).status_code == 201
    i = conn.execute("SELECT id FROM databases WHERE path = ?", (str(p),)).fetchone()[0]
    p.unlink()
    collect_now(conn, now)
    assert level_of(conn, i)["level"] == "red"


def test_monitor_mode_rejects_other_values(tmp_path, client, conn):
    p = tmp_path / "x.db"
    mkdb(p)
    assert client.post("/api/databases", json={"path": str(p), "monitor": "full; DROP"}).status_code == 422
    with pytest.raises(dbreg.RegError):
        dbreg.add_database(conn, path=str(p), monitor="raw")


def test_symlink_to_shadow_never_read(conn, now, tmp_path, client, monkeypatch):
    link = tmp_path / "evil.db"
    os.symlink("/etc/shadow", link)
    i = reg(conn, link)
    opened = []
    real = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: (opened.append(a), real(*a, **k))[1])
    collect_now(conn, now)
    assert last(conn, i)["ok"] == 0 and "symlink" in last(conn, i)["error"]
    assert not any("evil.db" in str(a) for a in opened)          # nem chegou a abrir
    assert client.post("/api/databases", json={"path": str(link)}).status_code == 422


def test_symlink_swapped_in_after_registration(conn, now, tmp_path):
    p = tmp_path / "s.db"
    mkdb(p).close()
    i = reg(conn, p)
    collect_now(conn, now)
    assert last(conn, i)["ok"] == 1
    os.remove(p)
    os.symlink("/etc/passwd", p)
    collect_now(conn, now + timedelta(minutes=15))
    assert last(conn, i)["ok"] == 0 and level_of(conn, i)["level"] == "red"


def test_fifo_named_db_does_not_block(conn, now, tmp_path, client):
    p = tmp_path / "pipe.db"
    os.mkfifo(p)
    i = reg(conn, p)
    t0 = time.monotonic()
    collect_now(conn, now)
    assert time.monotonic() - t0 < 2
    assert "regular" in last(conn, i)["error"]
    assert client.post("/api/databases", json={"path": str(p)}).status_code == 422
    assert dbreg.scan([str(tmp_path)]) == [] or all("pipe.db" not in c["path"] for c in dbreg.scan([str(tmp_path)]))


def test_path_replaced_by_directory(conn, now, tmp_path):
    p = tmp_path / "d.db"
    p.mkdir()
    i = reg(conn, p)
    collect_now(conn, now)
    assert last(conn, i)["ok"] == 0


@pytest.mark.parametrize("path", ["relativo.db", "./x.db", "../x.db", "/tmp/../etc/passwd", "/tmp/a\x00.db", "",
                                  "/", "/etc/passwd", "/dev/null", "/nao/existe.db"])
def test_register_rejects_bad_paths(client, path):
    r = client.post("/api/databases", json={"path": path})
    assert r.status_code == 422, (path, r.text)


def test_collector_refuses_bad_paths_already_in_db(conn, now):
    for k, path in enumerate(["relativo.db", "/a/../b.db", "/a\x00b.db"]):
        conn.execute("INSERT INTO databases (label, engine, scope, path) VALUES (?, 'sqlite', 'local', ?)", (f"l{k}", path))
    conn.commit()
    assert collect_now(conn, now).ok
    rows = conn.execute("SELECT ok, error FROM db_stats").fetchall()
    assert len(rows) == 3 and all(r["ok"] == 0 and r["error"] for r in rows)


def test_register_rejects_control_chars_and_extra_fields(client, tmp_path):
    p = tmp_path / "a.db"
    mkdb(p).close()
    for body in ({"path": str(p), "label": "x\x1b[31m"}, {"path": str(p), "evil": 1}, {"path": str(p), "budget_mb": -5},
                 {"path": str(p), "scope": "prod"}, {"path": str(p), "project": "../x"},
                 {"path": str(p), "engine": "convex"}, {"engine": "convex"}, {"path": str(p), "role": "x"}):
        assert client.post("/api/databases", json=body).status_code == 422, body
    assert client.post("/api/databases", json={"path": str(p), "project": "nao-existe"}).status_code == 404


def test_duplicate_registration_conflicts(client, tmp_path):
    p = tmp_path / "a.db"
    mkdb(p).close()
    assert client.post("/api/databases", json={"path": str(p)}).status_code == 201
    assert client.post("/api/databases", json={"path": str(p)}).status_code == 409
    assert client.post("/api/databases", json={"path": str(tmp_path) + "//a.db"}).status_code == 409    # normalizado
    assert dbreg.main(["add", str(p)]) == 2


# ------------------------------------------------------------------ travado, WAL sem shm, gigante

def test_locked_db_gives_error_without_hanging(conn, now, tmp_path, monkeypatch):
    monkeypatch.setattr(sq, "BUSY_MS", 150)
    p = tmp_path / "l.db"
    mkdb(p).close()
    ok = tmp_path / "ok.db"
    mkdb(ok).close()
    i, iok = reg(conn, p), reg(conn, ok)
    locker = sqlite3.connect(str(p), isolation_level=None)
    locker.execute("BEGIN EXCLUSIVE")
    try:
        t0 = time.monotonic()
        res = collect_now(conn, now)
        elapsed = time.monotonic() - t0
    finally:
        locker.execute("ROLLBACK")
        locker.close()
    assert res.ok and elapsed < 5
    r = last(conn, i)
    assert r["ok"] == 0 and "travado" in r["error"] and r["quick_check_ok"] is None
    assert last(conn, iok)["ok"] == 1
    assert level_of(conn, i)["level"] == "red"


def test_locked_db_does_not_stall_the_executor(conn, now, tmp_path, monkeypatch):
    monkeypatch.setattr(sq, "BUSY_MS", 100)
    p = tmp_path / "l.db"
    mkdb(p).close()
    reg(conn, p)
    locker = sqlite3.connect(str(p), isolation_level=None)
    locker.execute("BEGIN EXCLUSIVE")
    try:
        t0 = time.monotonic()
        s = collect.run_cycle(now, only=["sqlite"], timeout=20)
    finally:
        locker.execute("ROLLBACK")
        locker.close()
    assert s["ran"] == {"sqlite": "ok"} and time.monotonic() - t0 < 10


def test_wal_writer_active_does_not_block_reader(conn, now, tmp_path):
    p = tmp_path / "w.db"
    live = mkdb(p, wal=True)
    live.execute("BEGIN IMMEDIATE")
    live.execute("INSERT INTO t (v) VALUES ('em transacao')")
    i = reg(conn, p)
    collect_now(conn, now)
    live.rollback()
    live.close()
    assert last(conn, i)["ok"] == 1


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignora permissão de pasta")
def test_wal_without_shm_readonly_dir_never_green(conn, now, tmp_path):
    d = tmp_path / "ro"
    d.mkdir()
    p = d / "a.sqlite"
    mkdb(p, wal=True).close()
    for suf in ("-wal", "-shm"):
        if os.path.exists(str(p) + suf):
            os.remove(str(p) + suf)
    os.chmod(d, 0o555)
    try:
        i = reg(conn, p, project="alpha")
        mark_sqlite_ok(conn, now)
        collect_now(conn, now)
        assert last(conn, i)["ok"] == 0
        assert level_of(conn, i)["level"] == "red"
        assert "-shm" in level_of(conn, i)["reason"]
    finally:
        os.chmod(d, 0o755)


def test_giant_sparse_db_skips_check(conn, now, tmp_path):
    p = tmp_path / "giant.db"
    mkdb(p).close()
    try:
        os.truncate(p, 3 * 1024 ** 3)             # 3 GB esparsos, acima do limite de pulo (2048 MB)
    except OSError:
        pytest.skip("sistema de arquivos sem sparse")
    i = reg(conn, p)
    t0 = time.monotonic()
    collect_now(conn, now, sqlite_force_check=True)
    r = last(conn, i)
    assert r["quick_check_ok"] is None and r["quick_check_ms"] is None and "não verificado" in (r["quick_check_msg"] or "")
    assert time.monotonic() - t0 < 5
    assert os.path.getsize(p) == 3 * 1024 ** 3


def test_giant_by_monkeypatch_skips_even_when_forced(conn, now, tmp_path, monkeypatch):
    p = tmp_path / "g.db"
    mkdb(p).close()
    i = reg(conn, p)
    monkeypatch.setattr(sq, "check_interval_days", lambda size, c: None)
    called = []
    real = sq.open_ro
    monkeypatch.setattr(sq, "open_ro", lambda path: (called.append(path), real(path))[1])
    collect_now(conn, now, sqlite_force_check=True)
    assert last(conn, i)["quick_check_ok"] is None


def test_deadline_stops_a_slow_cycle(conn, now, tmp_path, monkeypatch):
    for k in range(3):
        p = tmp_path / f"{k}.db"
        mkdb(p).close()
        reg(conn, p)
    monkeypatch.setattr(sq, "DEADLINE_S", -1)
    res = collect_now(conn, now)
    assert res.ok and any("não medidos" in w for w in res.warnings)


# ------------------------------------------------------------------ schema malicioso

def test_malicious_schema_names_are_sanitized_in_event(conn, now, tmp_path):
    p = tmp_path / "evil.db"
    c = mkdb(p)
    i = reg(conn, p, label="ban\x1b[31mco\x07")
    collect_now(conn, now)
    c.execute('CREATE TABLE "\'; DROP TABLE t;--" (a)')
    c.execute('CREATE TABLE "tabela‮\x1b[2Jçã漢字" (b)')
    c.execute("CREATE VIEW \"v\x1b[31m\" AS SELECT 1")
    c.commit()
    c.close()
    collect_now(conn, now + timedelta(minutes=15))
    ev = conn.execute("SELECT body FROM events").fetchall()
    assert len(ev) == 1
    body = ev[0]["body"]
    assert not CTRL.search(body) and "\x1b" not in body and "DROP" not in body and "漢字" not in body
    assert last(conn, i)["table_count"] == 3


def test_hostile_trigger_and_view_are_never_executed(conn, now, tmp_path):
    p = tmp_path / "h.db"
    c = mkdb(p)
    c.execute("CREATE TABLE log (x)")
    c.execute("CREATE TRIGGER tg AFTER INSERT ON t BEGIN INSERT INTO log VALUES ('boom'); END")
    c.execute("CREATE VIEW vv AS SELECT 1/0")
    c.commit()
    c.close()
    before = digest(p)
    reg(conn, p)
    collect_now(conn, now, sqlite_force_check=True)
    assert digest(p) == before


# ------------------------------------------------------------------ nunca escreve

def test_collector_never_opens_in_write_mode(conn, now, tmp_path, monkeypatch):
    good, bad, fifo = tmp_path / "ok.db", tmp_path / "bad.db", tmp_path / "gone.db"
    mkdb(good).close()
    bad.write_bytes(b"SQLite format 3\x00" + os.urandom(4096))
    for q in (good, bad, fifo):
        reg(conn, q)
    calls = []
    real = sqlite3.connect

    def spy(*a, **k):
        calls.append((a, k))
        return real(*a, **k)

    monkeypatch.setattr(sqlite3, "connect", spy)
    collect_now(conn, now, sqlite_force_check=True)
    collect_now(conn, now + timedelta(days=9))
    assert calls, "o coletor precisa ter aberto algum banco"
    for a, k in calls:
        uri = str(a[0])
        assert uri.startswith("file:") and "mode=ro" in uri and k.get("uri") is True, uri
        assert "mode=rw" not in uri and "mode=rwc" not in uri and "immutable" not in uri


def test_collector_source_has_no_write_primitives():
    src = open(sq.__file__, encoding="utf-8").read()
    code = re.sub(r'""".*?"""', "", src, flags=re.S)         # sem docstrings, que citam o que é proibido
    code = "\n".join(l.split("#")[0] for l in code.splitlines())
    for bad in ("mode=rw", "immutable", "VACUUM", "wal_checkpoint", "journal_mode =", "journal_mode=", "INSERT INTO sqlite",
                "os.remove", "os.unlink", "open(path, \"w"):
        assert bad not in code, bad


def test_api_handlers_never_open_project_dbs(conn, client, now, tmp_path, monkeypatch):
    monkeypatch.setattr(sq, "open_ro", lambda p: (_ for _ in ()).throw(AssertionError("handler abriu banco")))
    real = sqlite3.connect

    def guard(*a, **k):
        assert "mode=ro" not in str(a[0]), "handler abriu banco de projeto"
        return real(*a, **k)

    monkeypatch.setattr(sqlite3, "connect", guard)
    p = tmp_path / "a.db"
    mkdb(p).close()
    i = reg(conn, p)
    for method, url in (("get", "/api/databases"), ("get", f"/api/databases/{i}"), ("get", "/api/infra"),
                        ("get", "/api/today"), ("post", f"/api/databases/{i}/check")):
        assert getattr(client, method)(url).status_code in (200, 202), url


# ------------------------------------------------------------------ permissões da API

def test_register_by_agent_with_all_grants_is_403(conn, client, tmp_path):
    p = tmp_path / "a.db"
    mkdb(p).close()
    tok = add_agent(conn, "tudo", [("projetos", None, ALL), ("servidor", None, ALL)])
    assert client.post("/api/databases", json={"path": str(p)}, headers=bearer(tok)).status_code == 403
    assert conn.execute("SELECT COUNT(*) FROM databases").fetchone()[0] == 0


def test_register_and_delete_without_session_is_401(conn, client, tmp_path, local_mode):  # noqa: F811
    p = tmp_path / "a.db"
    mkdb(p).close()
    i = reg(conn, p)
    assert client.post("/api/databases", json={"path": str(p)}).status_code == 401
    assert client.delete(f"/api/databases/{i}").status_code == 401
    assert client.post(f"/api/databases/{i}/check").status_code == 401
    assert conn.execute("SELECT COUNT(*) FROM databases").fetchone()[0] == 1


def test_delete_by_agent_is_403_and_file_survives(conn, client, tmp_path):
    p = tmp_path / "a.db"
    mkdb(p).close()
    i = reg(conn, p, project="alpha")
    tok = add_agent(conn, "tudo", [("projetos", None, ALL)])
    assert client.delete(f"/api/databases/{i}", headers=bearer(tok)).status_code == 403
    assert client.delete(f"/api/databases/{i}").status_code == 200
    assert client.delete(f"/api/databases/{i}").status_code == 404
    assert os.path.exists(p)


def test_check_is_deduped_and_404_and_unmonitored(conn, client, tmp_path):
    p = tmp_path / "a.db"
    mkdb(p).close()
    i = reg(conn, p)
    ids = {client.post(f"/api/databases/{i}/check").json()["id"] for _ in range(5)}
    assert len(ids) == 1
    assert conn.execute("SELECT COUNT(*) FROM collect_requests").fetchone()[0] == 1
    assert client.post("/api/databases/99999/check").status_code == 404
    j = reg(conn, None, engine="d1", label="d1 prod", scope="production")
    assert client.post(f"/api/databases/{j}/check").status_code == 422
    assert client.post("/api/databases/abc/check").status_code == 422


def test_check_for_agent_without_edit_on_that_project_is_403(conn, client, tmp_path):
    p = tmp_path / "a.db"
    mkdb(p).close()
    i = reg(conn, p, project="alpha")
    tok = add_agent(conn, "outro", [("projetos", "beta", ["editar"])])
    assert client.post(f"/api/databases/{i}/check", headers=bearer(tok)).status_code == 403


def test_readonly_mode_blocks_writes(conn, client, tmp_path, monkeypatch):
    monkeypatch.setenv("COCKPIT_READONLY", "1")
    p = tmp_path / "a.db"
    mkdb(p).close()
    assert client.post("/api/databases", json={"path": str(p)}).status_code == 403


def test_sqlite_request_for_non_sqlite_or_missing_db_fails_cleanly(conn, now):
    j = reg(conn, None, engine="d1", label="d1", scope="production")
    conn.execute("INSERT INTO collect_requests (collector, database_id, requested_by) VALUES ('sqlite', ?, 'hil')", (j,))
    conn.commit()
    collect.process_requests(conn, now, {}, 10)
    r = conn.execute("SELECT state, error FROM collect_requests").fetchone()
    assert r["state"] == "failed" and r["error"]


# ------------------------------------------------------------------ scan

def test_scan_with_symlink_loop_terminates(tmp_path):
    root = tmp_path / "root"
    (root / "a").mkdir(parents=True)
    mkdb(root / "a" / "x.db").close()
    os.symlink(root, root / "a" / "loop")
    os.symlink("..", root / "a" / "up")
    t0 = time.monotonic()
    found = dbreg.scan([str(root)])
    assert time.monotonic() - t0 < 5
    assert [os.path.basename(c["path"]) for c in found] == ["x.db"]


def test_scan_ignores_symlinks_out_of_root(tmp_path):
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    mkdb(outside / "secret.db").close()
    os.symlink(outside / "secret.db", root / "link.db")
    os.symlink(outside, root / "dirlink")
    os.symlink("/etc/shadow", root / "shadow.db")
    assert dbreg.scan([str(root)]) == []


def test_scan_rejects_bad_roots(tmp_path):
    for root in ("relativo", "/nao/existe", "/etc/passwd", "/a/../b", "/tmp/\x00x"):
        with pytest.raises(dbreg.RegError):
            dbreg.scan([root])
    assert dbreg.main(["scan", "relativo"]) == 2


def test_scan_never_writes_registry(conn, tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    mkdb(root / "a.db").close()
    before = os.stat(root / "a.db").st_mtime_ns
    dbreg.scan([str(root)])
    assert conn.execute("SELECT COUNT(*) FROM databases").fetchone()[0] == 0
    assert os.stat(root / "a.db").st_mtime_ns == before


# ------------------------------------------------------------------ relógio e retenção

def test_clock_going_back_rechecks_and_never_negative(conn, now, tmp_path):
    p = tmp_path / "a.db"
    mkdb(p).close()
    i = reg(conn, p)
    collect_now(conn, now)
    collect_now(conn, now - timedelta(days=3))              # relógio voltou
    assert last(conn, i)["quick_check_ok"] == 1             # check "no futuro" conta como vencido
    assert sq.check_due(iso(now + timedelta(days=1)), 1000, thresholds.Thresholds().database, now, False)


def test_retention_with_clock_back_keeps_recent_rows(conn, now, tmp_path):
    p = tmp_path / "a.db"
    mkdb(p).close()
    i = reg(conn, p)
    for h in range(5):
        fake_stats(conn, i)
    conn.execute("UPDATE db_stats SET ts = ?", (iso(now - timedelta(hours=1)),))
    conn.commit()
    collect.apply_retention(conn, now - timedelta(days=60))
    assert conn.execute("SELECT COUNT(*) FROM db_stats").fetchone()[0] == 5


def test_retention_keeps_quick_check_rows(conn, now, tmp_path):
    p = tmp_path / "a.db"
    mkdb(p).close()
    i = reg(conn, p)
    old = iso(now - timedelta(days=60))
    conn.execute("INSERT INTO db_stats (database_id, ts, ok, quick_check_ok) VALUES (?,?,1,1)", (i, old))
    conn.execute("INSERT INTO db_stats (database_id, ts, ok) VALUES (?,?,1)", (i, old))
    conn.execute("INSERT INTO db_stats (database_id, ts, ok) VALUES (?,?,1)", (i, iso(now - timedelta(days=60, hours=-1))))
    conn.commit()
    collect.apply_retention(conn, now)
    assert conn.execute("SELECT COUNT(*) FROM db_stats WHERE quick_check_ok = 1").fetchone()[0] == 1


def test_error_text_is_sanitized(conn, now, tmp_path):
    p = tmp_path / "t.db"
    mkdb(p).close()
    i = reg(conn, p)
    assert sq.clean("falhou token=SEGREDO123 \x1b[31mvermelho") == "falhou token=*** vermelho"
    assert len(sq.clean("x" * 5000)) <= 200


def test_crashed_wal_db_without_shm_is_read_not_checkpointed(conn, now, tmp_path):
    """Banco que 'morreu' com -wal pendente e sem -shm: a leitura não faz checkpoint nem muda o .db."""
    import shutil

    src = tmp_path / "src"
    src.mkdir()
    live = mkdb(src / "c.db", wal=True)
    live.execute("PRAGMA wal_autocheckpoint=0")
    live.executemany("INSERT INTO t (v) VALUES (?)", [("novo",)] * 100)
    live.commit()
    dst = tmp_path / "dst"
    dst.mkdir()
    shutil.copy(src / "c.db", dst / "c.db")
    shutil.copy(str(src / "c.db") + "-wal", str(dst / "c.db") + "-wal")      # sem -shm
    live.close()
    p = dst / "c.db"
    before = (digest(p), os.stat(p).st_mtime_ns, digest(str(p) + "-wal"))
    i = reg(conn, p)
    collect_now(conn, now, sqlite_force_check=True)
    assert last(conn, i)["ok"] == 1
    assert (digest(p), os.stat(p).st_mtime_ns, digest(str(p) + "-wal")) == before


def test_metadata_only_unreadable_dir_uses_host_snapshot(conn, now, tmp_path, monkeypatch):
    import time as _t
    from server.collectors import sqlite as sqmod
    p = "/root/nao-acessivel/anima.db"   # o zcockpit (e o teste) não alcança esta pasta
    i = dbreg.add_database(conn, path=p, monitor="metadata")["id"]
    snap = tmp_path / "host"
    snap.mkdir()
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(snap))
    real_lstat = os.lstat
    def deny(f, *a, **k):
        if str(f).startswith("/root/"):
            raise PermissionError(f)
        return real_lstat(f, *a, **k)
    monkeypatch.setattr(sqmod.os, "lstat", deny)
    collect_now(conn, now)
    assert last(conn, i)["ok"] == 0 and "retrato" in last(conn, i)["error"]
    mt = int(_t.time())
    (snap / "db-meta.tsv").write_text(f"{p}\t204800\t{mt}\n{p}-wal\t4096\t{mt}\n{p}-shm\t-\t-\n")
    collect_now(conn, now)
    row = last(conn, i)
    assert row["ok"] == 1 and row["size_bytes"] == 204800 and row["wal_bytes"] == 4096 and row["shm_bytes"] == 0
    (snap / "db-meta.tsv").write_text(f"{p}\t-\t-\n")
    collect_now(conn, now)
    assert "não existe" in last(conn, i)["error"]


def test_metadata_snapshot_garbage_lines_ignored(conn, tmp_path, monkeypatch):
    from server.collectors import sqlite as sqmod
    snap = tmp_path / "h"
    snap.mkdir()
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(snap))
    (snap / "db-meta.tsv").write_text("lixo\n/x.db\tabc\t1\n/x.db\t\x1b[31m\t2\n\n")
    assert sqmod._snapshot_meta("/y.db") is None
    assert sqmod._snapshot_meta("/x.db") == {"db": None, "wal": None, "shm": None}


def test_full_mode_still_refuses_unreadable_path(conn, monkeypatch):
    monkeypatch.setattr(dbreg.os, "lstat", lambda f: (_ for _ in ()).throw(PermissionError(f)))
    with pytest.raises(dbreg.RegError):
        dbreg.add_database(conn, path="/root/x.db")


# ------------------------------------------------------------------ leitura das tabelas pela API

def _users_db(path):
    c = sqlite3.connect(str(path))
    c.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, password_hash TEXT, totp_secret_encrypted TEXT)")
    c.executemany("INSERT INTO users (username, password_hash, totp_secret_encrypted) VALUES (?,?,?)",
                  [(f"u{n:02d}", f"HASH-{n}", "TOTP") for n in range(1, 61)])
    c.commit()
    c.close()


def test_table_reading_needs_the_human_owner(conn, tmp_path, local_mode, client):
    p = tmp_path / "u.db"
    _users_db(p)
    i = reg(conn, p)
    token = add_agent(conn, grants=[("servidor", None, ALL)])
    for url in (f"/api/databases/{i}/tables", f"/api/databases/{i}/tables/users"):
        assert client.get(url).status_code == 401
        assert client.get(url, headers=bearer(token)).status_code == 403


def test_secret_columns_are_masked_and_not_searchable(conn, tmp_path, client):
    p = tmp_path / "u.db"
    _users_db(p)
    base = f"/api/databases/{reg(conn, p)}/tables/users"
    body = client.get(base).json()
    assert body["masked"] == ["password_hash", "totp_secret_encrypted"]
    assert "HASH-" not in json.dumps(body) and "TOTP" not in json.dumps(body["rows"])
    assert client.get(base, params={"q": "HASH-1"}).json()["total"] == 0
    assert client.get(base, params={"sort": "password_hash"}).status_code == 422


def test_sort_filter_and_page_run_over_the_whole_table(conn, tmp_path, client):
    p = tmp_path / "u.db"
    _users_db(p)
    base = f"/api/databases/{reg(conn, p)}/tables/users"
    body = client.get(base, params={"sort": "username", "dir": "desc", "limit": 10, "offset": 10}).json()
    assert body["total"] == 60 and [r["username"] for r in body["rows"]][:2] == ["u50", "u49"]
    assert client.get(base, params={"q": "u6"}).json()["total"] == 1
    assert client.get(base, params={"q": "%"}).json()["total"] == 0        # curinga é texto
    assert client.get(base, params={"sort": 'id"; DROP TABLE users;--'}).status_code == 422
    assert client.get(base, params={"dir": "asc; DROP TABLE users"}).status_code == 422
    assert client.get(base.replace("users", "nao_existe")).status_code == 404


def test_metadata_only_and_symlink_are_never_opened(conn, tmp_path, client, monkeypatch):
    p = tmp_path / "u.db"
    _users_db(p)
    meta = reg(conn, p)
    conn.execute("UPDATE databases SET monitor = 'metadata' WHERE id = ?", (meta,))
    link = tmp_path / "link.db"
    os.symlink(p, link)
    sym = reg(conn, link)
    conn.commit()
    opened = []
    real = sq.open_ro
    monkeypatch.setattr(sq, "open_ro", lambda path: opened.append(path) or real(path))
    assert client.get(f"/api/databases/{meta}/tables").status_code == 403
    assert client.get(f"/api/databases/{sym}/tables").status_code == 400
    assert opened == []
