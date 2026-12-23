"""Official Codex windows: stored with their real date, preserved on failure, state told apart (z-cockpit#32.05)."""
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from server.codex_quota import account_windows, plan_state, without_local_codex
from server.collectors import quotas

ROOT = Path(__file__).resolve().parents[2]
T0 = 1_999_999_000
RESET_5H = T0 + 3600
RESET_WEEK = T0 + 500_000
BOTH = [(300, 42, RESET_5H), (10080, 64, RESET_WEEK)]


def at(ts):
    return datetime.fromtimestamp(ts, timezone.utc)


def iso(ts):
    return at(ts).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def host(tmp_path, monkeypatch):
    monkeypatch.setenv("COCKPIT_HOST_SNAPSHOT_DIR", str(tmp_path))
    return tmp_path


def sample(host, ts, windows=BOTH):
    path = host / "codex-quota.json"
    path.write_text(json.dumps({"sampled_at": ts, "windows": [
        {"minutes": m, "used_pct": p, "resets_at": r} for m, p, r in windows]}))
    os.utime(path, (ts, ts))


def attempt(host, ts, ok=True, interval=1):
    path = host / "codex-quota-status.json"
    path.write_text(json.dumps({"attempted_at": ts, "ok": ok, "interval_minutes": interval}))
    os.utime(path, (ts, ts))


def collect(conn, host, ts):
    return quotas.run(conn, now=at(ts), sources={name: (lambda: "") for name in (
        "quotas_agent_control", "quotas_rate_limiter", "quotas_opencode", "quotas_claude",
        "quotas_grok", "quotas_agy")})


def stored(conn):
    return [tuple(r) for r in conn.execute(
        "SELECT window, ts, used, lim, reset_at FROM quotas WHERE provider='codex:plan' ORDER BY window, id")]


def states(conn, host, ts):
    return {w["window"]: w for w in plan_state(conn, host, ts)["windows"]}


def test_stores_each_window_once_with_the_measurement_date_and_reset(conn, host):
    sample(host, T0)
    collect(conn, host, T0 + 30)
    collect(conn, host, T0 + 90)
    assert stored(conn) == [("5h", iso(T0), 4200, 10000, iso(RESET_5H)),
                            ("weekly", iso(T0), 6400, 10000, iso(RESET_WEEK))]


def test_partial_reading_keeps_the_other_window_and_marks_it_failed(conn, host):
    sample(host, T0)
    attempt(host, T0)
    collect(conn, host, T0 + 10)
    sample(host, T0 + 60, [(300, 50, RESET_5H)])
    attempt(host, T0 + 60)
    collect(conn, host, T0 + 70)
    got = states(conn, host, T0 + 80)
    assert (got["5h"]["state"], got["5h"]["used_pct"], got["5h"]["sampled_at"]) == ("ok", 50.0, iso(T0 + 60))
    week = got["weekly"]
    assert (week["state"], week["used_pct"], week["sampled_at"], week["resets_at"]) == (
        "failed", 64.0, iso(T0), iso(RESET_WEEK))


def test_failure_stale_and_missing_are_different_and_never_zero(conn, host):
    missing = states(conn, host, T0)
    assert {w["state"] for w in missing.values()} == {"missing"}
    assert all(w["used_pct"] is None for w in missing.values())

    attempt(host, T0, ok=False)
    never = states(conn, host, T0 + 1)["5h"]
    assert (never["state"], never["used_pct"]) == ("failed", None)

    sample(host, T0)
    attempt(host, T0)
    collect(conn, host, T0 + 10)
    stale = states(conn, host, T0 + 1000)["weekly"]
    assert (stale["state"], stale["used_pct"], stale["sampled_at"]) == ("stale", 64.0, iso(T0))

    attempt(host, T0 + 1000, ok=False)
    failed = states(conn, host, T0 + 1001)["weekly"]
    assert (failed["state"], failed["used_pct"], failed["sampled_at"]) == ("failed", 64.0, iso(T0))


def test_stored_reading_survives_a_lost_or_broken_snapshot(conn, host):
    sample(host, T0)
    collect(conn, host, T0 + 10)
    (host / "codex-quota.json").write_text("{broken")
    res = collect(conn, host, T0 + 70)
    assert any(w.startswith("codex-plan:") for w in res.warnings)
    assert states(conn, host, T0 + 80)["5h"]["used_pct"] == 42.0
    assert len(stored(conn)) == 2


def test_renewed_window_is_stale_even_if_recent(conn, host):
    sample(host, T0, [(300, 95, T0 + 100)])
    collect(conn, host, T0 + 10)
    assert states(conn, host, T0 + 101)["5h"]["state"] == "stale"


def test_freshness_follows_the_configured_cadence(conn, host):
    sample(host, T0)
    attempt(host, T0, interval=15)
    assert states(conn, host, T0 + 1000)["weekly"]["state"] == "ok"
    assert [w["used_pct"] for w in account_windows(host, T0 + 1000)] == [42, 64]
    assert states(conn, host, T0 + 3000)["weekly"]["state"] == "stale"


@pytest.mark.parametrize("text", ["{broken", "[]", '{"interval_minutes": "15"}', '{"interval_minutes": 999999}'])
def test_bad_status_file_falls_back_to_five_minutes(conn, host, text):
    sample(host, T0)
    (host / "codex-quota-status.json").write_text(text)
    os.utime(host / "codex-quota-status.json", (T0, T0))
    assert states(conn, host, T0 + 200)["5h"]["state"] == "ok"
    assert states(conn, host, T0 + 400)["5h"]["state"] == "stale"


def test_paid_account_keeps_official_weekly_and_drops_only_the_local_cap(host):
    sample(host, T0)
    rows = [{"provider": "codex:plan", "window": "weekly"}, {"provider": "codex:tokens", "window": "weekly"}]
    assert without_local_codex(rows, host, T0 + 10) == rows[:1]


def test_api_rows_flag_old_readings_and_renewed_windows_leave_the_signal(conn, host):
    from server import derive
    from server.api_agent_runs import _overview_quota
    from server.api_infra import _quotas
    from server.thresholds import load

    sample(host, T0)
    attempt(host, T0, ok=False)
    collect(conn, host, T0 + 10)
    attempt(host, T0 + 1000, ok=False)
    later = at(T0 + 1000)
    ok = {"quotas": {"state": "ok"}}
    for rows in (_quotas(conn, later, ok, load(conn)), _overview_quota(conn, later)):
        mine = {r["window"]: r for r in rows if r["provider"] == "codex:plan"}
        assert set(mine) == {"5h", "weekly"}
        assert all(r["available"] is False and r["state"] == "failed" and r["ts"] == iso(T0) for r in mine.values())

    assert [r["provider"] for r in derive.current_quota_rows(
        [{"provider": "codex:plan", "window": "weekly", "reset_at": iso(T0 - 1)}], T0)] == []


def _snapshot_block():
    script = (ROOT / "deploy/bin/host-snapshot.sh").read_text(encoding="utf-8")
    write = script[script.index("write() {"):script.index("\nwrite docker-ps")]
    block = script[script.index("# codex-quota:begin"):script.index("# codex-quota:end")]
    return write, block


def run_block(tmp_path, exit_code, **env):
    write, block = _snapshot_block()
    fake = tmp_path / "bin"
    fake.mkdir(exist_ok=True)
    runuser = fake / "runuser"
    runuser.write_text(f"#!/bin/sh\necho call >> {tmp_path}/calls\necho '{{\"x\":1}}'\nexit {exit_code}\n")
    runuser.chmod(0o755)
    subprocess.run(["sh", "-c", f"set -eu\nOUT={tmp_path}\n{write}\n{block}\necho after >> {tmp_path}/after"],
                   check=True, env={"PATH": f"{fake}:/usr/bin:/bin", **env})
    return json.loads((tmp_path / "codex-quota-status.json").read_text())


def test_snapshot_records_each_attempt_and_keeps_the_last_good_file(tmp_path):
    good = run_block(tmp_path, 0)
    assert good["ok"] is True and good["interval_minutes"] == 1 and type(good["attempted_at"]) is int
    before = (tmp_path / "codex-quota.json").read_text()
    bad = run_block(tmp_path, 1)
    assert bad["ok"] is False
    assert (tmp_path / "codex-quota.json").read_text() == before
    assert (tmp_path / "after").read_text().count("after") == 2


def test_snapshot_cadence_is_configurable(tmp_path):
    run_block(tmp_path, 0, CODEX_QUOTA_INTERVAL_MINUTES="15")
    status = run_block(tmp_path, 1, CODEX_QUOTA_INTERVAL_MINUTES="15")
    assert status["ok"] is True and status["interval_minutes"] == 15
    assert (tmp_path / "calls").read_text().count("call") == 1
    assert run_block(tmp_path, 0, CODEX_QUOTA_INTERVAL_MINUTES="x; rm")["interval_minutes"] == 1
