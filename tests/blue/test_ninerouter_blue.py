"""Azuis do exportador do 9router (deploy/bin/ninerouter-usage-export.py) e do coletor `ninerouter`."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from datetime import timedelta

import pytest

from server import collect, routines
from server.collectors import iso, ninerouter
from tests.alertkit import all_alerts, collector_ok, set_settings
from tests.ninekit import (EXPORTER_PATH, STD_ACCOUNTS, T0, doc, load_exporter, make_db, text, usage_n)
from tests.routinekit import clock  # noqa: F401
from tests.blue.test_alerts_gaps_blue import _set_thresholds, _tick

DAY = timedelta(days=1)


@pytest.fixture
def exp():
    return load_exporter()


@pytest.fixture
def out_dir(tmp_path):
    d = tmp_path / "host"
    d.mkdir()
    return d


def run_export(exp, tmp_path, out_dir, now=T0, db=None):
    rc = exp.main(["--db", str(db or tmp_path / "9r.sqlite"), "--allowed-dir", str(out_dir)], now=now)
    return rc, out_dir / "ninerouter-openrouter.json"


def exported(exp, tmp_path, out_dir, accounts, usage, now=T0):
    make_db(tmp_path / "9r.sqlite", accounts, usage)
    rc, path = run_export(exp, tmp_path, out_dir, now)
    assert rc == 0
    return json.loads(path.read_text()), path


# ------------------------------------------------------------------ exportador

def test_export_lists_openrouter_accounts_with_counts(exp, tmp_path, out_dir):
    usage = (usage_n("c1", T0, 3) + usage_n("c1", T0 - DAY, 2) + usage_n("c2", T0, 1, status="success")
             + usage_n("c2", T0, 4, status="error") + usage_n("c4", T0, 9, prov="other"))
    data, path = exported(exp, tmp_path, out_dir, STD_ACCOUNTS, usage)
    assert data["v"] == 1 and data["provider"] == "openrouter" and data["generated_at"] == "2026-12-06T12:00:00Z"
    by = {a["name"]: a for a in data["accounts"]}
    assert set(by) == {"OPENROUTER_HZ", "OPENROUTER_ZC", "OPENROUTER_Z1"}          # outro provedor fora
    assert by["OPENROUTER_HZ"]["today"] == 3 and by["OPENROUTER_HZ"]["days"]["2026-12-05"] == 2
    assert by["OPENROUTER_ZC"]["today"] == 1                                        # success conta, error não
    assert by["OPENROUTER_Z1"]["active"] is False and by["OPENROUTER_HZ"]["active"] is True
    assert len(by["OPENROUTER_HZ"]["days"]) == 7 and "2026-11-30" in by["OPENROUTER_HZ"]["days"]


def test_export_old_usage_outside_week_and_future_ignored(exp, tmp_path, out_dir):
    usage = usage_n("c1", T0 - 7 * DAY, 5) + usage_n("c1", T0 + DAY, 5) + usage_n("c1", T0 - 6 * DAY, 2)
    data, _ = exported(exp, tmp_path, out_dir, STD_ACCOUNTS[:1], usage)
    a = data["accounts"][0]
    assert a["today"] == 0 and sum(a["days"].values()) == 2 and a["days"]["2026-11-30"] == 2


def test_export_utc_day_rollover(exp, tmp_path, out_dir):
    before = T0.replace(hour=23, minute=59, second=0)
    usage = usage_n("c1", before, 4)
    d1, _ = exported(exp, tmp_path, out_dir, STD_ACCOUNTS[:1], usage, now=before + timedelta(seconds=30))
    assert d1["accounts"][0]["today"] == 4
    rc, path = run_export(exp, tmp_path, out_dir, now=before + timedelta(minutes=2))      # já é 07/12 UTC
    d2 = json.loads(path.read_text())
    assert rc == 0 and d2["accounts"][0]["today"] == 0 and d2["accounts"][0]["days"]["2026-12-06"] == 4


def test_export_new_account_enters_and_deactivated_leaves_flag(exp, tmp_path, out_dir):
    d1, _ = exported(exp, tmp_path, out_dir, STD_ACCOUNTS[:1], [])
    assert [a["name"] for a in d1["accounts"]] == ["OPENROUTER_HZ"]
    make_db(tmp_path / "9r2.sqlite", STD_ACCOUNTS[:2] + [("c9", "openrouter", "OPENROUTER_NOVA", True)], [])
    rc, path = run_export(exp, tmp_path, out_dir, db=tmp_path / "9r2.sqlite")
    names = [a["name"] for a in json.loads(path.read_text())["accounts"]]
    assert rc == 0 and "OPENROUTER_NOVA" in names


def test_export_file_mode_atomic_and_no_leftovers(exp, tmp_path, out_dir):
    _, path = exported(exp, tmp_path, out_dir, STD_ACCOUNTS, usage_n("c1", T0, 1))
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o640
    assert [p.name for p in out_dir.iterdir()] == ["ninerouter-openrouter.json"]        # sem .tmp sobrando
    assert path.read_text().endswith("\n") and json.loads(path.read_text())


def test_export_replace_is_atomic_rename(exp, tmp_path, out_dir, monkeypatch):
    make_db(tmp_path / "9r.sqlite", STD_ACCOUNTS, [])
    calls = []
    real = os.replace
    monkeypatch.setattr(exp.os, "replace", lambda a, b: (calls.append((a, b)), real(a, b))[1])
    assert run_export(exp, tmp_path, out_dir)[0] == 0
    (src, dst), = calls
    assert os.path.dirname(src) == os.path.dirname(dst) and src != dst and src.startswith(str(out_dir))


def test_export_has_no_ids_email_or_keys(exp, tmp_path, out_dir):
    _, path = exported(exp, tmp_path, out_dir, STD_ACCOUNTS, usage_n("c1", T0, 2))
    raw = path.read_text()
    for banned in ("c1", "c2", "c3", "SYNTH-SECRET", "example.com", "apiKey", "email", "connectionId", "id\""):
        assert banned not in raw.replace("OPENROUTER", ""), banned
    assert set(json.loads(raw)["accounts"][0]) == {"name", "active", "today", "days"}


def test_export_never_reads_data_email_or_key_columns(exp, tmp_path, out_dir, monkeypatch):
    seen = []
    real = exp.authorizer

    def spy(action, a1, a2, db, src):
        if action == exp.sqlite3.SQLITE_READ:
            seen.append((a1, a2))
        return real(action, a1, a2, db, src)

    monkeypatch.setattr(exp, "authorizer", spy)
    make_db(tmp_path / "9r.sqlite", STD_ACCOUNTS, usage_n("c1", T0, 2))
    assert run_export(exp, tmp_path, out_dir)[0] == 0
    cols = {c for _, c in seen}
    assert seen and not ({"data", "email", "apiKey", "authType", "priority"} & cols)
    assert set(seen) <= exp.ALLOWED_READS


def test_export_sql_touching_data_fails_the_test_and_the_run(exp, tmp_path, out_dir, monkeypatch):
    """Se alguém mexer na consulta e ela tocar `data`, o autorizador nega e o exportador falha (nada é gravado)."""
    monkeypatch.setattr(exp, "QUERY", exp.QUERY.replace("SELECT c.name,", "SELECT c.data, c.name,"))
    make_db(tmp_path / "9r.sqlite", STD_ACCOUNTS, [])
    rc, path = run_export(exp, tmp_path, out_dir)
    assert rc != 0 and not path.exists()


def test_export_missing_or_corrupt_db_keeps_previous_json(exp, tmp_path, out_dir, capsys):
    _, path = exported(exp, tmp_path, out_dir, STD_ACCOUNTS, usage_n("c1", T0, 2))
    before = path.read_bytes()
    assert run_export(exp, tmp_path, out_dir, db=tmp_path / "nao-existe.sqlite")[0] != 0
    bad = tmp_path / "bad.sqlite"
    bad.write_bytes(b"isto nao e um banco sqlite" * 50)
    assert run_export(exp, tmp_path, out_dir, db=bad)[0] != 0
    empty = tmp_path / "empty.sqlite"
    empty.write_bytes(b"")
    assert run_export(exp, tmp_path, out_dir, db=empty)[0] != 0
    assert path.read_bytes() == before
    assert "ninerouter-usage-export:" in capsys.readouterr().err


def test_export_no_accounts_never_overwrites_with_empty(exp, tmp_path, out_dir):
    _, path = exported(exp, tmp_path, out_dir, STD_ACCOUNTS, usage_n("c1", T0, 2))
    before = path.read_bytes()
    make_db(tmp_path / "vazio.sqlite", [("c4", "other", "X", True)], [])
    assert run_export(exp, tmp_path, out_dir, db=tmp_path / "vazio.sqlite")[0] != 0
    assert path.read_bytes() == before


def test_export_refuses_output_outside_allowed_dir(exp, tmp_path, out_dir):
    make_db(tmp_path / "9r.sqlite", STD_ACCOUNTS, [])
    other = tmp_path / "outra"
    other.mkdir()
    for out in (other / "x.json", out_dir / ".." / "outra" / "x.json", out_dir / "sub" / "x.json"):
        rc = exp.main(["--db", str(tmp_path / "9r.sqlite"), "--allowed-dir", str(out_dir), "--out", str(out)], now=T0)
        assert rc != 0
    assert not list(other.iterdir())


def test_export_subprocess_cli_exit_codes(tmp_path, out_dir):
    make_db(tmp_path / "9r.sqlite", STD_ACCOUNTS, usage_n("c1", T0, 1))
    env = {"PATH": os.environ.get("PATH", ""), "HOME": "/nonexistent"}
    base = [sys.executable, "-I", str(EXPORTER_PATH), "--allowed-dir", str(out_dir)]
    ok = subprocess.run(base + ["--db", str(tmp_path / "9r.sqlite")], capture_output=True, text=True, env=env, timeout=30)
    assert ok.returncode == 0 and (out_dir / "ninerouter-openrouter.json").exists()
    bad = subprocess.run(base + ["--db", str(tmp_path / "x.sqlite")], capture_output=True, text=True, env=env, timeout=30)
    assert bad.returncode != 0 and bad.stderr.strip() and "Traceback" not in bad.stderr


# ------------------------------------------------------------------ coletor

NOW = T0


def collect_doc(conn, d, now=NOW, sources_text=None):
    return ninerouter.run(conn, now=now, sources={"ninerouter_json": {"openrouter": lambda: sources_text or text(d)}})


def std_doc(now=NOW, hz=100, zc=50, z1_active=False):
    day = now.date().isoformat()
    return doc(now, [("OPENROUTER_HZ", True, {day: hz}), ("OPENROUTER_ZC", True, {day: zc}),
                     ("OPENROUTER_Z1", z1_active, {day: 7})])


def rows(conn):
    return {r["provider"]: (r["used"], r["lim"]) for r in conn.execute(
        "SELECT q.provider, q.used, q.lim FROM quotas q JOIN (SELECT provider, MAX(id) mid FROM quotas GROUP BY "
        "provider) m ON m.mid = q.id")}


def test_collector_writes_only_active_accounts_lowercase_daily_default_limit(conn):
    res = collect_doc(conn, std_doc())
    assert res.ok and res.items == 2
    assert rows(conn) == {"openrouter-openrouter_hz:requests": (100, 1000),
                          "openrouter-openrouter_zc:requests": (50, 1000)}
    assert {r["window"] for r in conn.execute("SELECT window FROM quotas")} == {"daily"}


def test_collector_uses_limit_from_quota_contas(conn):
    set_settings(conn, quota_contas={"provedores": {"openrouter": {"unidade": "requests", "contas": [
        {"nome": "openrouter_hz", "limite": 400}]}}})
    collect_doc(conn, std_doc())
    r = rows(conn)
    assert r["openrouter-openrouter_hz:requests"] == (100, 400) and r["openrouter-openrouter_zc:requests"][1] == 1000


def test_collector_new_account_enters_and_deactivated_leaves(conn):
    collect_doc(conn, std_doc())
    later = NOW + timedelta(minutes=5)
    day = later.date().isoformat()
    d = doc(later, [("OPENROUTER_HZ", True, {day: 1}), ("OPENROUTER_ZC", False, {day: 60}),
                    ("OPENROUTER_NOVA", True, {day: 3})])
    collect_doc(conn, d, now=later)
    r = rows(conn)
    assert r["openrouter-openrouter_nova:requests"] == (3, 1000)
    assert r["openrouter-openrouter_zc:requests"] == (None, None)          # encerrada
    assert r["openrouter-openrouter_hz:requests"] == (1, 1000)
    collect_doc(conn, d, now=later + timedelta(minutes=5))                 # não empilha mais linhas encerradas
    n = conn.execute("SELECT COUNT(*) FROM quotas WHERE provider = 'openrouter-openrouter_zc:requests'").fetchone()[0]
    assert n == 2


def test_collector_utc_day_rollover_uses_new_day_zero(conn):
    before = NOW.replace(hour=23, minute=58, second=0)
    collect_doc(conn, std_doc(before, hz=900), now=before + timedelta(seconds=10))
    assert rows(conn)["openrouter-openrouter_hz:requests"][0] == 900
    d = std_doc(before, hz=900)                       # exportador não rodou ainda: arquivo é de 06/12
    after = before + timedelta(minutes=3)             # 00:01 de 07/12
    collect_doc(conn, d, now=after)
    assert rows(conn)["openrouter-openrouter_hz:requests"][0] == 0


def test_collector_registered_with_interval_and_in_run_cycle(conn):
    from server.collectors import INTERVALS, get_collector

    assert INTERVALS["ninerouter"] == 300 and get_collector("ninerouter") is ninerouter
    s = collect.run_cycle(NOW, only=["ninerouter"], sources={"ninerouter_json": {"openrouter": lambda: text(std_doc())}})
    assert s["ran"] == {"ninerouter": "ok"}
    run = conn.execute("SELECT ok, items FROM collector_runs WHERE collector = 'ninerouter'").fetchone()
    assert (run["ok"], run["items"]) == (1, 2)


def test_collector_reads_real_snapshot_file(conn, tmp_path, monkeypatch):
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(tmp_path))
    (tmp_path / "ninerouter-openrouter.json").write_text(text(std_doc()))
    assert ninerouter.run(conn, now=NOW, sources={}).ok
    assert "openrouter-openrouter_hz:requests" in rows(conn)


def test_collector_missing_file_is_unavailable(conn, tmp_path, monkeypatch):
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(tmp_path))
    res = ninerouter.run(conn, now=NOW, sources={})
    assert res.status == "unavailable" and rows(conn) == {}


def test_collector_stale_file_goes_unavailable_and_keeps_old_rows(conn):
    collect_doc(conn, std_doc())
    late = NOW + timedelta(minutes=16)
    res = collect_doc(conn, std_doc(), now=late)
    assert res.status == "unavailable" and "indispon" in res.error
    assert rows(conn)["openrouter-openrouter_hz:requests"] == (100, 1000)


# ------------------------------------------------------------------ alerta por conta com a régua do usuário

def _alert_rows(conn, hz, zc=0):
    collector_ok(conn, "quotas")
    collector_ok(conn, "ninerouter")
    collect_doc(conn, std_doc(NOW, hz=hz, zc=zc), now=NOW)


def test_alert_per_account_60_85_from_thresholds(conn, clock):
    _set_thresholds(conn, {"quota": {"enabled": True, "warn_pct": 60, "danger_pct": 85}})
    _alert_rows(conn, hz=620, zc=100)
    _tick()
    a = all_alerts(conn, "cota.agente")
    assert [(x["fingerprint"], x["severity"]) for x in a] == [
        ("cota.agente:openrouter-openrouter_hz:requests:daily", "aviso")]
    assert "conta openrouter_hz" in a[0]["summary"] and "de 1000" in a[0]["summary"]
    collect_doc(conn, std_doc(NOW, hz=880, zc=100), now=NOW + timedelta(minutes=5))
    _tick()
    assert [x["severity"] for x in all_alerts(conn, "cota.agente") if x["state"] != "resolvido"] == ["critico"]


def test_alert_follows_user_band_not_fixed_60_85(conn, clock):
    _set_thresholds(conn, {"quota": {"enabled": True, "warn_pct": 30, "danger_pct": 40}})
    _alert_rows(conn, hz=350)
    _tick()
    assert [x["severity"] for x in all_alerts(conn, "cota.agente")] == ["aviso"]


def test_alert_uses_registered_limit_and_resolves_when_account_deactivated(conn, clock):
    set_settings(conn, quota_contas={"provedores": {"openrouter": {"unidade": "requests", "contas": [
        {"nome": "openrouter_hz", "limite": 200}]}}})
    _alert_rows(conn, hz=190)
    _tick()
    assert [x["severity"] for x in all_alerts(conn, "cota.agente")] == ["critico"]
    later = NOW + timedelta(minutes=5)
    day = later.date().isoformat()
    collect_doc(conn, doc(later, [("OPENROUTER_HZ", False, {day: 190})]), now=later)
    _tick()
    assert [x["state"] for x in all_alerts(conn, "cota.agente")] == ["resolvido"]


def test_inactive_account_row_hidden_from_infra_panel(client, conn):
    collect_doc(conn, std_doc())
    later = NOW + timedelta(minutes=5)
    day = later.date().isoformat()
    collect_doc(conn, doc(later, [("OPENROUTER_HZ", True, {day: 1}), ("OPENROUTER_ZC", False, {day: 5})]), now=later)
    body = client.get("/api/infra").json()
    names = {q["provider"] for q in body["quotas"]}
    assert "openrouter-openrouter_hz:requests" in names and "openrouter-openrouter_zc:requests" not in names
