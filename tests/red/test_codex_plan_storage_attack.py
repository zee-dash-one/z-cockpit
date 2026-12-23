"""A Codex snapshot dated in the future must not block later real readings (z-cockpit#32.05)."""
import json
from datetime import datetime, timezone

from server.codex_quota import plan_state
from server.collectors.quotas import collect_codex_plan

NOW = 1_999_999_000


def snapshot(sampled, pct):
    return json.dumps({"sampled_at": sampled, "windows": [{"minutes": 300, "used_pct": pct, "resets_at": sampled + 3600}]})


def test_future_sample_is_neither_stored_nor_shown(conn, tmp_path):
    now = datetime.fromtimestamp(NOW, timezone.utc)
    future = snapshot(NOW + 86_400, 99)
    assert collect_codex_plan(conn, now, lambda: future) == 0
    (tmp_path / "codex-quota.json").write_text(future)
    assert plan_state(conn, tmp_path, NOW)["windows"][0]["state"] == "missing"

    assert collect_codex_plan(conn, now, lambda: snapshot(NOW - 10, 12)) == 1
    rows = conn.execute("SELECT used FROM quotas WHERE provider='codex:plan'").fetchall()
    assert [r["used"] for r in rows] == [1200]
