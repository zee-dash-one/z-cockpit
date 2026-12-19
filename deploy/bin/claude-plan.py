#!/usr/bin/python3 -I
"""Capture only subscription windows from the authenticated Claude Code client."""

import json
import os
import re
import subprocess
from datetime import datetime, timezone

CLAUDE = "/home/melchior/.local/bin/claude"
WINDOWS = {"current session": "5h", "current week (all models)": "weekly", "current week (fable)": "fable"}
USAGE_LINE = re.compile(r"^(.+?):\s*(\d{1,3})% used(?:\s*·.*)?$", re.IGNORECASE)
STALE_USAGE = re.compile(r"\bcached usage\b|\busage data.*\b(?:stale|ago)\b|\bshowing.*\blast known\b", re.IGNORECASE)


def parse_usage(text):
    if STALE_USAGE.search(text):
        raise ValueError("stale usage")
    windows = {}
    for line in text.splitlines():
        match = USAGE_LINE.fullmatch(line.strip())
        if not match:
            continue
        label, percentage = match.groups()
        window = WINDOWS.get(label.lower())
        if window is None:
            continue
        used = int(percentage)
        if used > 100 or window in windows:
            raise ValueError("invalid usage window")
        windows[window] = used
    if not {"5h", "weekly"} & windows.keys():
        raise ValueError("no recognized account windows")
    return windows


def main():
    try:
        result = subprocess.run(
            [CLAUDE, "-p", "--output-format", "json", "--no-session-persistence",
             "--setting-sources", "", "--settings", '{"disableAllHooks":true}',
             "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
             "--tools", "", "--max-turns", "1", "--max-budget-usd", "0.01", "/usage"],
            cwd="/tmp", capture_output=True, stdin=subprocess.DEVNULL, timeout=15, check=True,
            env={"HOME": os.path.expanduser("~"), "PATH": "/usr/local/bin:/usr/bin:/bin",
                 "LANG": "C.UTF-8", "TZ": "America/Sao_Paulo"},
        )
        payload = json.loads(result.stdout)
        if payload["is_error"] is not False or payload["num_turns"] != 0 or payload["total_cost_usd"] != 0:
            return 1
        windows = parse_usage(payload["result"])
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
        return 1
    print(json.dumps({
        "v": 1,
        "sampled_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "windows": windows,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
