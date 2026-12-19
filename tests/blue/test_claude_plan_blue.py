import importlib.util
import json
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

NOW = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def plan():
    spec = importlib.util.spec_from_file_location("claude_plan", Path("deploy/bin/claude-plan.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sample(five=None, seven=None, **payload_overrides):
    payload = {
        "behaviors": None,
        "rate_limits_available": True,
        "rate_limits": {
            "five_hour": five if five is not None else {
                "utilization": 51,
                "utilization_precise": 50.7,
                "resets_at": "2026-12-02T18:40:00+00:00",
                "limit_dollars": None,
            },
            "seven_day": seven if seven is not None else {
                "utilization": 84,
                "resets_at": "2026-12-03T04:00:00+00:00",
            },
            # Extras da 2.1.354: nada disso pode chegar ao retrato.
            "limits": [{"kind": "session", "percent": 51, "is_active": True}],
            "seven_day_breakdown": {"as_of": "2026-12-02T12:00:00+00:00"},
            "model_scoped": [{"model": "fable", "utilization": 11}],
            "credential": "do-not-copy",
        },
        "session": {"total_cost_usd": 0, "total_api_duration_ms": 0, "model_usage": {}},
        "subscription_type": "pro",
    }
    payload.update(payload_overrides)
    return {
        "type": "control_response",
        "response": {"subtype": "success", "request_id": "u1", "response": payload},
    }


def test_parse_both_windows_and_drop_everything_else(plan):
    windows = plan.parse_response(json.dumps(sample()), NOW)
    assert windows == {
        "5h": {"utilization": 51, "resets_at": "2026-12-02T18:40:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
    }
    dumped = json.dumps(windows)
    assert "do-not-copy" not in dumped
    assert "subscription_type" not in dumped
    assert "fable" not in dumped
    assert "breakdown" not in dumped


def test_reset_with_offset_is_normalized_to_utc(plan):
    windows = plan.parse_response(
        json.dumps(sample(five={"utilization": 51, "resets_at": "2026-12-02T15:40:00-03:00"})), NOW
    )
    assert windows["5h"] == {"utilization": 51, "resets_at": "2026-12-02T18:40:00Z"}


def test_inactive_window_zero_without_reset_is_valid(plan):
    windows = plan.parse_response(
        json.dumps(sample(five={"utilization": 0, "resets_at": None})), NOW
    )
    assert windows["5h"] == {"utilization": 0, "resets_at": None}
    assert windows["weekly"]["utilization"] == 84


@pytest.mark.parametrize("five", [
    {"utilization": 101, "resets_at": "2026-12-02T18:40:00+00:00"},
    {"utilization": -1, "resets_at": "2026-12-02T18:40:00+00:00"},
    {"utilization": True, "resets_at": "2026-12-02T18:40:00+00:00"},
    {"utilization": None, "resets_at": "2026-12-02T18:40:00+00:00"},
    {"utilization": math.nan, "resets_at": "2026-12-02T18:40:00+00:00"},
    {"utilization": 51, "resets_at": "2026-12-02T18:40:00"},
    {"utilization": 51, "resets_at": "not-a-date"},
    {"utilization": 51, "resets_at": "2026-12-02T11:59:59Z"},
    {"utilization": 5, "resets_at": None},
    "oops",
])
def test_failure_is_per_window_and_partial_reading_survives(plan, five):
    windows = plan.parse_response(json.dumps(sample(five=five)), NOW)
    assert set(windows) == {"weekly"}
    assert windows["weekly"] == {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"}


def test_missing_window_is_partial_not_global_failure(plan):
    doc = sample()
    del doc["response"]["response"]["rate_limits"]["five_hour"]
    assert set(plan.parse_response(json.dumps(doc), NOW)) == {"weekly"}


def test_no_valid_window_is_unavailable(plan):
    for five, seven in (
        ("oops", {"utilization": 200, "resets_at": "2026-12-03T04:00:00+00:00"}),
        (None, None),
    ):
        doc = sample()
        if five is not None:
            doc["response"]["response"]["rate_limits"]["five_hour"] = five
            doc["response"]["response"]["rate_limits"]["seven_day"] = seven
        else:
            doc["response"]["response"]["rate_limits"] = {}
        with pytest.raises(plan.CollectorUnavailable):
            plan.parse_response(json.dumps(doc), NOW)


@pytest.mark.parametrize("doc", [
    sample(rate_limits_available=False),
    sample(rate_limits=None),
    sample(rate_limits="oops"),
    {"type": "assistant", "message": "hi"},
    {"type": "control_response", "response": {"subtype": "error"}},
])
def test_divergent_or_unavailable_response_is_refused(plan, doc):
    with pytest.raises(plan.CollectorUnavailable):
        plan.parse_response(json.dumps(doc), NOW)


def test_multiple_messages_or_malformed_output_are_refused(plan):
    valid = json.dumps(sample())
    for raw in ("", "not json", valid + "\n" + json.dumps({"type": "result"}),
                valid + "\n" + json.dumps({"type": "assistant"})):
        with pytest.raises(plan.CollectorUnavailable):
            plan.parse_response(raw, NOW)


def test_main_uses_get_usage_without_prompt_and_prints_only_sanitized_fields(plan, monkeypatch, capsys):
    calls = {}

    def fake_run(cmd, **kwargs):
        calls["cmd"] = cmd
        calls["kwargs"] = kwargs
        return SimpleNamespace(stdout=json.dumps(sample()), returncode=0)

    monkeypatch.setattr(plan.subprocess, "run", fake_run)
    monkeypatch.setattr(plan, "current_time", lambda: NOW)

    assert plan.main() == 0
    out = json.loads(capsys.readouterr().out)
    assert out == {
        "v": 2,
        "sampled_at": "2026-12-02T12:00:00Z",
        "windows": {
            "5h": {"utilization": 51, "resets_at": "2026-12-02T18:40:00Z"},
            "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
        },
    }
    cmd, kwargs = calls["cmd"], calls["kwargs"]
    assert cmd[0] == plan.CLAUDE
    assert "--input-format" in cmd and cmd[cmd.index("--input-format") + 1] == "stream-json"
    assert "--output-format" in cmd and cmd[cmd.index("--output-format") + 1] == "stream-json"
    assert "--verbose" in cmd and "--no-session-persistence" in cmd
    assert "--tools" in cmd and cmd[cmd.index("--tools") + 1] == ""
    assert "/usage" not in cmd
    request = json.loads(kwargs["input"])
    assert request == {
        "type": "control_request",
        "request_id": "u1",
        "request": {"subtype": "get_usage", "skip_behaviors": True},
    }
    assert kwargs["timeout"] == plan.TIMEOUT
    assert kwargs["cwd"] == "/tmp"
    assert set(kwargs["env"]) <= {"HOME", "PATH", "LANG", "TZ"}
    assert "credential" not in capsys.readouterr().out


@pytest.mark.parametrize("error", [
    subprocess.TimeoutExpired(cmd=["claude"], timeout=15),
    subprocess.CalledProcessError(1, ["claude"], stderr="credential-like-noise"),
    OSError("missing binary"),
])
def test_main_reports_identifiable_failure_without_exposing_output(plan, monkeypatch, capsys, error):
    def fake_run(*args, **kwargs):
        raise error

    monkeypatch.setattr(plan.subprocess, "run", fake_run)
    assert plan.main() == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "claude-plan:" in captured.err
    assert "credential-like-noise" not in captured.err


def snapshot(at, windows):
    from server.collectors import iso

    return lambda: json.dumps({"v": 2, "sampled_at": iso(at), "windows": windows})


def test_collector_persists_utilization_and_resets_at(conn, now):
    from server.api_infra import _quotas
    from server.collectors import quotas
    from server.thresholds import load

    windows = {
        "5h": {"utilization": 51, "resets_at": "2026-12-02T18:40:00Z"},
        "weekly": {"utilization": 84.5, "resets_at": "2026-12-03T04:00:00Z"},
    }
    assert quotas.collect_claude_plan(conn, now, snapshot(now, windows)) == 2
    stored = {
        r["window"]: (r["used"], r["lim"], r["reset_at"])
        for r in conn.execute("SELECT window, used, lim, reset_at FROM quotas WHERE provider='claude:plan'")
    }
    assert stored == {
        "5h": (5100, 10000, "2026-12-02T18:40:00Z"),
        "weekly": (8450, 10000, "2026-12-03T04:00:00Z"),
    }
    shown = {(r["provider"], r["window"]): r for r in _quotas(conn, now, {"quotas": {"state": "ok"}}, load(conn))}
    assert {key: row["pct"] for key, row in shown.items()} == {("claude:plan", "5h"): 51.0, ("claude:plan", "weekly"): 84.5}
    assert shown[("claude:plan", "5h")]["reset_at"] == "2026-12-02T18:40:00Z"
    assert shown[("claude:plan", "weekly")]["reset_at"] == "2026-12-03T04:00:00Z"


def test_deduplicates_the_same_sample(conn, now):
    from server.collectors import quotas

    windows = {
        "5h": {"utilization": 51, "resets_at": "2026-12-02T18:40:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
    }
    read = snapshot(now, windows)
    quotas.collect_claude_plan(conn, now, read)
    quotas.collect_claude_plan(conn, now, read)
    assert conn.execute("SELECT count(*) FROM quotas").fetchone()[0] == 2


def test_partial_snapshot_hides_the_missing_window(conn, now):
    from server.api_infra import _quotas
    from server.collectors import iso, quotas
    from server.thresholds import load

    both = {
        "5h": {"utilization": 51, "resets_at": "2026-12-03T18:40:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-04T04:00:00Z"},
    }
    quotas.collect_claude_plan(conn, now, snapshot(now, both))
    later = now.replace(hour=12, minute=15)
    partial = {"weekly": {"utilization": 85, "resets_at": "2026-12-04T04:00:00Z"}}
    assert quotas.collect_claude_plan(conn, later, snapshot(later, partial)) == 1
    states = {"quotas": {"state": "ok"}}
    rows = {(r["provider"], r["window"], r["pct"]) for r in _quotas(conn, later, states, load(conn))}
    assert rows == {("claude:plan", "5h", 51.0), ("claude:plan", "weekly", 85.0)}
    latest = dict(conn.execute("SELECT window, used FROM quotas WHERE provider='claude:plan' ORDER BY id"))
    assert latest["5h"] == 5100
    assert iso(later) == "2026-12-02T12:15:00Z"


def test_stale_or_unavailable_snapshot_preserves_last_valid_reading(conn, now):
    from datetime import timedelta

    from server.collectors import quotas

    windows = {
        "5h": {"utilization": 51, "resets_at": "2026-12-03T18:40:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-04T04:00:00Z"},
    }
    quotas.collect_claude_plan(conn, now, snapshot(now, windows))
    old = now - timedelta(minutes=21)
    assert quotas.collect_claude_plan(conn, now, snapshot(old, windows)) == 0
    assert quotas.collect_claude_plan(conn, now, lambda: (_ for _ in ()).throw(OSError("offline"))) == 0
    rows = {r["window"]: r["used"] for r in conn.execute(
        "SELECT window, used FROM quotas WHERE provider='claude:plan'")}
    assert rows == {"5h": 5100, "weekly": 8400}


def test_expired_reset_is_treated_as_stale_window(conn, now):
    from server.collectors import quotas

    windows = {
        "5h": {"utilization": 51, "resets_at": "2026-12-02T11:00:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
    }
    assert quotas.collect_claude_plan(conn, now, snapshot(now, windows)) == 1
    rows = {
        r["window"]: (r["used"], r["reset_at"])
        for r in conn.execute("SELECT window, used, reset_at FROM quotas WHERE provider='claude:plan'")
    }
    assert rows == {"weekly": (8400, "2026-12-03T04:00:00Z")}


def test_all_windows_expired_is_unavailable_without_writing(conn, now):
    from server.collectors import quotas

    windows = {
        "5h": {"utilization": 51, "resets_at": "2026-12-02T11:00:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-01T04:00:00Z"},
    }
    assert quotas.collect_claude_plan(conn, now, snapshot(now, windows)) == 0
    assert conn.execute("SELECT count(*) FROM quotas").fetchone()[0] == 0


def test_inactive_window_is_stored_as_zero_not_unavailable(conn, now):
    from server.api_infra import _quotas
    from server.collectors import quotas
    from server.thresholds import load

    windows = {
        "5h": {"utilization": 0, "resets_at": None},
        "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
    }
    assert quotas.collect_claude_plan(conn, now, snapshot(now, windows)) == 2
    rows = {
        r["window"]: (r["used"], r["reset_at"])
        for r in conn.execute("SELECT window, used, reset_at FROM quotas WHERE provider='claude:plan'")
    }
    assert rows == {"5h": (0, None), "weekly": (8400, "2026-12-03T04:00:00Z")}
    shown = {r["window"]: r["pct"] for r in _quotas(conn, now, {"quotas": {"state": "ok"}}, load(conn))}
    assert shown == {"5h": 0.0, "weekly": 84.0}


@pytest.mark.parametrize("doc", [
    {"v": 1, "sampled_at": "2026-12-02T12:00:00Z", "windows": {"5h": 51, "weekly": 84}},
    {"v": 2, "sampled_at": "2026-12-02T12:00:00Z",
     "windows": {"5h": {"utilization": 51, "resets_at": None}, "fable": {"utilization": 1, "resets_at": None}}},
    {"v": 2, "sampled_at": "2026-12-02T12:00:00Z", "windows": {}},
    {"v": 2, "sampled_at": "2026-12-02T11:00:00Z", "windows": {}},
    {"v": 2, "sampled_at": "2026-12-02 12:00:00", "windows": {}},
])
def test_divergent_snapshot_is_refused_as_a_whole(conn, now, doc):
    from server.collectors import quotas

    assert quotas.collect_claude_plan(conn, now, lambda: json.dumps(doc)) == 0
    assert conn.execute("SELECT count(*) FROM quotas").fetchone()[0] == 0


def test_snapshot_older_than_max_age_is_refused(conn, now):
    from datetime import timedelta

    from server.collectors import quotas

    old = now - timedelta(minutes=21)
    windows = {
        "5h": {"utilization": 51, "resets_at": "2026-12-03T18:40:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-04T04:00:00Z"},
    }
    assert quotas.collect_claude_plan(conn, now, snapshot(old, windows)) == 0


def test_overview_exposes_official_claude_windows_with_reset(client, conn, now):
    from server.collectors import quotas

    windows = {
        "5h": {"utilization": 51, "resets_at": "2026-12-02T18:40:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
    }
    quotas.collect_claude_plan(conn, now, snapshot(now, windows))
    conn.commit()
    quota = client.get("/api/agents/overview").json()["quota"]
    official = {(q["provider"], q["window"]): q for q in quota if q["provider"] == "claude:plan"}
    assert set(official) == {("claude:plan", "5h"), ("claude:plan", "weekly")}
    assert official[("claude:plan", "5h")]["reset_at"] == "2026-12-02T18:40:00Z"
    assert official[("claude:plan", "weekly")]["reset_at"] == "2026-12-03T04:00:00Z"
    assert official[("claude:plan", "5h")]["available"] is True
    assert official[("claude:plan", "weekly")]["used"] == 8400


def test_overview_keeps_last_valid_claude_plan_when_latest_row_closed(client, conn, now):
    from server.collectors import quotas

    windows = {
        "5h": {"utilization": 51, "resets_at": "2026-12-02T18:40:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
    }
    quotas.collect_claude_plan(conn, now, snapshot(now, windows))
    conn.execute(
        "INSERT INTO quotas (provider, window, ts) VALUES ('claude:plan', '5h', '2026-12-02T12:21:00Z')"
    )
    conn.execute(
        "INSERT INTO quotas (provider, window, ts) VALUES ('claude:plan', 'weekly', '2026-12-02T12:21:00Z')"
    )
    conn.commit()
    official = {
        (q["provider"], q["window"]): q
        for q in client.get("/api/agents/overview").json()["quota"]
        if q["provider"] == "claude:plan"
    }
    assert official[("claude:plan", "5h")]["used"] == 5100
    assert official[("claude:plan", "5h")]["ts"] == "2026-12-02T12:00:00Z"
    assert official[("claude:plan", "5h")]["available"] is False
    assert official[("claude:plan", "weekly")]["reset_at"] == "2026-12-03T04:00:00Z"


def test_closed_latest_claude_plan_row_still_exposes_last_valid_reading(conn, now):
    from server.api_infra import _quotas
    from server.collectors import quotas
    from server.thresholds import load

    windows = {
        "5h": {"utilization": 51, "resets_at": "2026-12-02T18:40:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
    }
    quotas.collect_claude_plan(conn, now, snapshot(now, windows))
    conn.execute(
        "INSERT INTO quotas (provider, window, ts) VALUES ('claude:plan', '5h', '2026-12-02T12:21:00Z')"
    )
    conn.execute(
        "INSERT INTO quotas (provider, window, ts) VALUES ('claude:plan', 'weekly', '2026-12-02T12:21:00Z')"
    )
    shown = {(r["provider"], r["window"]): r for r in _quotas(conn, now, {"quotas": {"state": "ok"}}, load(conn))}
    assert shown[("claude:plan", "5h")]["pct"] == 51.0
    assert shown[("claude:plan", "5h")]["ts"] == "2026-12-02T12:00:00Z"
    assert shown[("claude:plan", "5h")]["reset_at"] == "2026-12-02T18:40:00Z"
    assert shown[("claude:plan", "weekly")]["pct"] == 84.0
    assert shown[("claude:plan", "weekly")]["available"] is False


def test_old_reading_expires_and_fresh_one_returns(conn, now):
    from datetime import timedelta

    from server.api_infra import _quotas
    from server.collectors import quotas
    from server.thresholds import load

    windows = {
        "5h": {"utilization": 51, "resets_at": "2026-12-03T18:40:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-04T04:00:00Z"},
    }
    quotas.collect_claude_plan(conn, now, snapshot(now, windows))
    expired = now + timedelta(minutes=21)
    states = {"quotas": {"state": "ok"}}
    assert len(_quotas(conn, expired, states, load(conn))) == 2
    fresh = expired + timedelta(seconds=1)
    quotas.collect_claude_plan(conn, fresh, snapshot(fresh, {
        "5h": {"utilization": 5, "resets_at": "2026-12-03T23:40:00Z"},
        "weekly": {"utilization": 95, "resets_at": "2026-12-04T04:00:00Z"},
    }))
    assert sorted(r["pct"] for r in _quotas(conn, fresh, states, load(conn))) == [5.0, 95.0]


def test_malformed_window_entry_is_partial(conn, now):
    from server.collectors import quotas

    windows = {
        "5h": {"utilization": 51, "resets_at": "2026-12-02T18:40:00Z", "extra": "no"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
    }
    assert quotas.collect_claude_plan(conn, now, snapshot(now, windows)) == 1
    rows = {
        r["window"]: r["used"]
        for r in conn.execute("SELECT window, used FROM quotas WHERE provider='claude:plan'")
    }
    assert rows == {"weekly": 8400}


def test_run_reads_claude_plan_once_and_counts_each_window_once(conn, now):
    from server.collectors import quotas

    calls = []
    windows = {
        "5h": {"utilization": 31, "resets_at": "2026-12-02T18:40:00Z"},
        "weekly": {"utilization": 72, "resets_at": "2026-12-03T04:00:00Z"},
    }

    def read():
        calls.append(1)
        return snapshot(now, windows)()

    sources = {
        "quotas_agent_control": lambda: "",
        "quotas_rate_limiter": lambda: "",
        "quotas_opencode": lambda: '{"v":1,"generated_at":"2026-12-02T12:00:00Z","windows":{}}',
        "quotas_claude": lambda: '{"v":1,"generated_at":"2026-12-02T12:00:00Z","windows":{"daily":{"requests":0,"tokens_in":0,"tokens_out":0,"top_models":[]},"weekly":{"requests":0,"tokens_in":0,"tokens_out":0,"top_models":[]},"monthly":{"requests":0,"tokens_in":0,"tokens_out":0,"top_models":[]}}}',
        "quotas_grok": lambda: '{"v":1,"generated_at":"2026-12-02T12:00:00Z","windows":[]}',
        "quotas_agy": lambda: '{"v":1,"generated_at":"2026-12-02T12:00:00Z","buckets":[],"rows":[]}',
        "quotas_claude_plan": read,
    }

    result = quotas.run(conn, now=now, sources=sources)
    assert calls == [1]
    assert result.detail["claude_plan"] == {"state": "ok", "items": 2}
    assert conn.execute("SELECT count(*) FROM quotas WHERE provider='claude:plan'").fetchone()[0] == 2
