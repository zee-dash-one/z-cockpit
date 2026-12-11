import json
import os
import runpy
from pathlib import Path

from server.codex_quota import account_windows


def test_only_codex_account_percentages_and_reset_times(tmp_path):
    collector = runpy.run_path(str(Path(__file__).resolve().parents[2] / "deploy/bin/codex-quota.py"))
    snapshot = collector["reduce_limits"]({"rateLimits": {"limitId": "codex", "credits": {"balance": "private"},
        "primary": {"windowDurationMins": 300, "usedPercent": 70, "resetsAt": 2000000000},
        "secondary": {"windowDurationMins": 10080, "usedPercent": 11, "resetsAt": 2000500000}}}, 1999999900)
    path = tmp_path / "codex-quota.json"
    path.write_text(json.dumps(snapshot))
    os.utime(path, (1999999900, 1999999900))
    windows = account_windows(tmp_path, 1999999901)
    assert [(w["minutes"], w["used_pct"]) for w in windows] == [(300, 70), (10080, 11)]
    assert "private" not in path.read_text()
    assert account_windows(tmp_path, 2000000500) == []
    assert collector["reduce_limits"]({"rateLimits": {"limitId": "premium"}}, 1999999900)["windows"] == []
