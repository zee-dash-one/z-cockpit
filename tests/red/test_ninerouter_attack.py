"""Vermelhos do coletor `ninerouter` e do exportador: JSON adulterado, gigante, velho, tipos errados, injeção,
segredo no retrato e saída fora da pasta."""

from __future__ import annotations

import json
import os
from datetime import timedelta

import pytest

from server.collectors import ninerouter
from tests.ninekit import SECRET_KEY, STD_ACCOUNTS, T0, doc, load_exporter, make_db, text

NOW = T0


def good():
    day = NOW.date().isoformat()
    return doc(NOW, [("OPENROUTER_HZ", True, {day: 10})])


def parse(d_or_text):
    t = d_or_text if isinstance(d_or_text, str) else json.dumps(d_or_text)
    return ninerouter.parse_usage(t, "openrouter", NOW)


def run_text(conn, t, now=NOW):
    return ninerouter.run(conn, now=now, sources={"ninerouter_json": {"openrouter": lambda: t}})


def quota_count(conn):
    return conn.execute("SELECT COUNT(*) FROM quotas").fetchone()[0]


def test_good_doc_parses():
    assert parse(good()) == [{"name": "OPENROUTER_HZ", "active": True, "used": 10}]


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(v=2),
    lambda d: d.update(v=True),
    lambda d: d.update(provider="outro"),
    lambda d: d.update(extra="x"),
    lambda d: d.pop("accounts"),
    lambda d: d.update(accounts={"a": 1}),
    lambda d: d.update(generated_at="ontem"),
    lambda d: d.update(generated_at=123),
    lambda d: d["accounts"][0].update(active="sim"),
    lambda d: d["accounts"][0].update(active=1),
    lambda d: d["accounts"][0].update(today=-1),
    lambda d: d["accounts"][0].update(today=True),
    lambda d: d["accounts"][0].update(today=10**12),
    lambda d: d["accounts"][0].update(today=99),                     # não confere com days
    lambda d: d["accounts"][0].update(name="dono@example.com"),
    lambda d: d["accounts"][0].update(name="x'); DROP TABLE quotas;--"),
    lambda d: d["accounts"][0].update(name=["a"]),
    lambda d: d["accounts"][0].update(email="x@y.z"),
    lambda d: d["accounts"][0].update(id="c1"),
    lambda d: d["accounts"][0]["days"].update({"hoje": 1}),
    lambda d: d["accounts"][0]["days"].update({"2026-12-05": -3}),
    lambda d: d["accounts"][0].update(days={f"2026-01-{i:02d}": 1 for i in range(1, 20)}),
    lambda d: d.update(accounts=[good()["accounts"][0]] * 60),
    lambda d: d.update(accounts=["str"]),
])
def test_tampered_json_is_rejected(mutate):
    d = good()
    mutate(d)
    with pytest.raises(ninerouter.BadFormat):
        parse(d)


@pytest.mark.parametrize("t", ["", "nao e json", "[]", "null", "[" * 50000, '{"v":1}'])
def test_garbage_is_rejected(t):
    with pytest.raises(ninerouter.BadFormat):
        parse(t)


def test_huge_json_rejected_by_parser_and_by_file_reader(conn, tmp_path, monkeypatch):
    big = json.dumps({**good(), "pad": "x" * 100_000})
    with pytest.raises(ninerouter.BadFormat):
        parse(big)
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(tmp_path))
    (tmp_path / "ninerouter-openrouter.json").write_text(big)
    res = ninerouter.run(conn, now=NOW, sources={})
    assert res.status == "unavailable" and quota_count(conn) == 0


def test_old_and_future_documents(conn):
    old = doc(NOW, [("OPENROUTER_HZ", True, {})], gen=NOW - timedelta(minutes=20))
    with pytest.raises(TimeoutError):
        parse(old)
    fut = doc(NOW, [("OPENROUTER_HZ", True, {})], gen=NOW + timedelta(hours=1))
    with pytest.raises(ninerouter.BadFormat):
        parse(fut)
    assert run_text(conn, text(old)).status == "unavailable" and quota_count(conn) == 0


def test_bad_document_never_writes_or_ends_existing_rows(conn):
    assert run_text(conn, text(good())).ok
    n = quota_count(conn)
    assert run_text(conn, "{lixo", now=NOW + timedelta(minutes=5)).status == "unavailable"
    assert quota_count(conn) == n                                     # nem linha nova nem "encerrada"


def test_symlink_snapshot_refused(conn, tmp_path, monkeypatch):
    real = tmp_path / "real.json"
    real.write_text(text(good()))
    snap = tmp_path / "snap"
    snap.mkdir()
    os.symlink(real, snap / "ninerouter-openrouter.json")
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(snap))
    assert ninerouter.run(conn, now=NOW, sources={}).status == "unavailable" and quota_count(conn) == 0


def test_account_name_outside_registry_rule_is_skipped_with_warning(conn):
    day = NOW.date().isoformat()
    d = doc(NOW, [("OPENROUTER_ZC_MALICE_CONVERSATION", True, {day: 3}), ("OPENROUTER_HZ", True, {day: 1})])
    res = run_text(conn, text(d))
    assert res.ok and res.items == 1 and res.warnings
    assert [r[0] for r in conn.execute("SELECT provider FROM quotas")] == ["openrouter-openrouter_hz:requests"]


def test_snapshot_secrets_never_reach_the_cockpit_db(conn, tmp_path):
    exp = load_exporter()
    out = tmp_path / "host"
    out.mkdir()
    make_db(tmp_path / "9r.sqlite", STD_ACCOUNTS, [])
    assert exp.main(["--db", str(tmp_path / "9r.sqlite"), "--allowed-dir", str(out)], now=NOW) == 0
    run_text(conn, (out / "ninerouter-openrouter.json").read_text())
    dump = repr([tuple(r) for r in conn.execute("SELECT * FROM quotas")]) + repr(
        [tuple(r) for r in conn.execute("SELECT * FROM collector_runs")])
    assert SECRET_KEY not in dump and "example.com" not in dump


def test_exporter_refuses_symlink_output_and_traversal(tmp_path):
    exp = load_exporter()
    out = tmp_path / "host"
    out.mkdir()
    victim = tmp_path / "victim.txt"
    victim.write_text("intacto")
    os.symlink(victim, out / "ninerouter-openrouter.json")
    make_db(tmp_path / "9r.sqlite", STD_ACCOUNTS, [])
    assert exp.main(["--db", str(tmp_path / "9r.sqlite"), "--allowed-dir", str(out)], now=NOW) != 0
    assert victim.read_text() == "intacto"
    for bad in ("../x.json", "/etc/passwd", ".oculto", "a b.json", ""):
        assert exp.main(["--db", str(tmp_path / "9r.sqlite"), "--allowed-dir", str(out),
                         "--out", os.path.join(str(out), bad) if not bad.startswith("/") else bad], now=NOW) != 0


def test_exporter_drops_account_names_that_look_like_email(tmp_path):
    exp = load_exporter()
    out = tmp_path / "host"
    out.mkdir()
    make_db(tmp_path / "9r.sqlite", [("c1", "openrouter", "dono@example.com", True),
                                     ("c2", "openrouter", "OPENROUTER_HZ", True)], [])
    assert exp.main(["--db", str(tmp_path / "9r.sqlite"), "--allowed-dir", str(out)], now=NOW) == 0
    raw = (out / "ninerouter-openrouter.json").read_text()
    assert "example.com" not in raw and "OPENROUTER_HZ" in raw


def test_exporter_authorizer_denies_everything_but_reads(tmp_path):
    exp = load_exporter()
    make_db(tmp_path / "9r.sqlite", STD_ACCOUNTS, [])
    conn = exp.connect_ro(str(tmp_path / "9r.sqlite"))
    for sql in ("SELECT data FROM providerConnections", "SELECT email FROM providerConnections",
                "DELETE FROM usageHistory", "INSERT INTO usageHistory (status) VALUES ('ok')",
                "DROP TABLE usageHistory", "ATTACH DATABASE ':memory:' AS x"):
        with pytest.raises(exp.sqlite3.Error):
            conn.execute(sql).fetchall()
    assert conn.execute("SELECT count(id) FROM usageHistory").fetchone()[0] == 0


def test_exporter_never_modifies_the_source_db(tmp_path):
    exp = load_exporter()
    out = tmp_path / "host"
    out.mkdir()
    db = tmp_path / "9r.sqlite"
    make_db(db, STD_ACCOUNTS, [])
    before = (db.read_bytes(), os.stat(db).st_mtime_ns)
    assert exp.main(["--db", str(db), "--allowed-dir", str(out)], now=NOW) == 0
    assert (db.read_bytes(), os.stat(db).st_mtime_ns) == before
    assert not [p for p in tmp_path.iterdir() if p.name.startswith("9r.sqlite-")]
