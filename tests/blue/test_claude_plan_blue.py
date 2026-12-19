import importlib.util
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location("claude_plan", Path("deploy/bin/claude-plan.py"))
plan = importlib.util.module_from_spec(spec)


USAGE = """Current session: 53% used · 3h 15m of 5h · resets Dec 19, 1:50am (America/Sao_Paulo)
Current week (all models): 92% used · day 4 of 7 · resets Dec 22, 1am (America/Sao_Paulo)
Current week (Fable): 11% used · resets Dec 22, 1am (America/Sao_Paulo)
Last 24h · 100 requests
"""


def test_parse_only_official_plan_windows():
    spec.loader.exec_module(plan)
    assert plan.parse_usage(USAGE) == {"5h": 53, "weekly": 92, "fable": 11}
    assert plan.parse_usage(USAGE.replace("Current week (Fable):", "Current week (Sonnet):")) == {
        "5h": 53, "weekly": 92,
    }


@pytest.mark.parametrize("text", ["92% used", USAGE.replace("53%", "153%"), "Cached usage\n" + USAGE])
def test_refuse_unrecognized_or_cached_usage(text):
    spec.loader.exec_module(plan)
    with pytest.raises(ValueError):
        plan.parse_usage(text)


def test_collected_windows_replace_missing_fable_and_deduplicate(conn, now):
    import json
    from datetime import timedelta

    from server.api_infra import _quotas
    from server.collectors import iso, quotas
    from server.thresholds import load

    def snapshot(at, windows):
        return lambda: json.dumps({"v": 1, "sampled_at": iso(at), "windows": windows})

    first = snapshot(now, {"5h": 53, "weekly": 92, "fable": 11})
    quotas.collect_claude_plan(conn, now, first)
    quotas.collect_claude_plan(conn, now, first)
    assert conn.execute("SELECT count(*) FROM quotas").fetchone()[0] == 3

    later = now + timedelta(minutes=15)
    states = {"quotas": {"state": "ok"}}
    quotas.collect_claude_plan(conn, later, snapshot(later, {"5h": 41, "weekly": 94}))
    assert {(r["provider"], r["window"], r["pct"]) for r in _quotas(conn, later, states, load(conn))} == {
        ("claude:plan", "5h", 41), ("claude:plan", "weekly", 94),
    }
    expired = later + timedelta(minutes=21)
    quotas.expire_claude_plan(conn, expired)
    assert _quotas(conn, expired, states, load(conn)) == []
    fresh = expired + timedelta(seconds=1)
    quotas.collect_claude_plan(conn, fresh, snapshot(fresh, {"5h": 5, "weekly": 95}))
    assert sorted(r["pct"] for r in _quotas(conn, fresh, states, load(conn))) == [5, 95]
