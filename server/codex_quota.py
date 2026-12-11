"""Somente janelas medidas recentemente pelo CLI e ainda vigentes."""
import json
from pathlib import Path

from server.collectors._util import read_snapshot


def account_windows(directory, now):
    if not directory:
        return []
    try:
        data = json.loads(read_snapshot(Path(directory) / "codex-quota.json", now_ts=now))
        stamp = data["sampled_at"]
        if type(stamp) is not int or not 0 <= now - stamp <= 300:
            return []
        rows = []
        for w in data["windows"]:
            minutes, pct, reset = w["minutes"], w["used_pct"], w["resets_at"]
            if (type(minutes) is int and minutes > 0 and type(pct) in (float, int) and 0 <= pct <= 100
                    and type(reset) is int and now < reset <= 253402300799):
                rows.append(dict(minutes=minutes, used_pct=pct, resets_at=reset, sampled_at=stamp))
        return rows
    except (OSError, ValueError, TypeError, KeyError):
        return []
