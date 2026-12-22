#!/usr/bin/python3 -I
"""Capture only subscription quota windows from the authenticated Claude Code client."""

import json
import math
import os
import subprocess
import sys
from datetime import datetime, timezone

CLAUDE = "/home/melchior/.local/bin/claude"
TIMEOUT = 15
STAMP = "%Y-%m-%dT%H:%M:%SZ"
WINDOWS = {"five_hour": "5h", "seven_day": "weekly"}
REQUEST = {"type": "control_request", "request_id": "u1",
           "request": {"subtype": "get_usage", "skip_behaviors": True}}


class CollectorUnavailable(Exception):
    """The client did not return a usable official reading."""


def current_time():
    return datetime.now(timezone.utc)


def parse_reset(value, collected_at):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("reset")
    try:
        reset = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("reset") from exc
    if reset.tzinfo is None:
        raise ValueError("reset without timezone")
    reset = reset.astimezone(timezone.utc)
    if reset <= collected_at:
        raise ValueError("stale reading")
    return reset.strftime(STAMP)


def parse_window(entry, collected_at):
    if not isinstance(entry, dict):
        raise ValueError("window")
    utilization = entry.get("utilization")
    if isinstance(utilization, bool) or not isinstance(utilization, (int, float)):
        raise ValueError("utilization")
    if not math.isfinite(utilization) or not 0 <= utilization <= 100:
        raise ValueError("utilization")
    resets_at = parse_reset(entry.get("resets_at"), collected_at)
    if resets_at is None and utilization != 0:
        raise ValueError("window without reset")
    return {"utilization": utilization, "resets_at": resets_at}


def parse_response(text, collected_at):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) != 1:
        raise CollectorUnavailable("unexpected response")
    try:
        message = json.loads(lines[0])
    except ValueError as exc:
        raise CollectorUnavailable("invalid response") from exc
    if not isinstance(message, dict) or message.get("type") != "control_response":
        raise CollectorUnavailable("unexpected response")
    envelope = message.get("response")
    if not isinstance(envelope, dict) or envelope.get("subtype") != "success":
        raise CollectorUnavailable("unsuccessful response")
    payload = envelope.get("response")
    if not isinstance(payload, dict) or payload.get("rate_limits_available") is not True:
        raise CollectorUnavailable("rate limits unavailable")
    rate_limits = payload.get("rate_limits")
    if not isinstance(rate_limits, dict):
        raise CollectorUnavailable("rate limits unavailable")
    windows = {}
    for source, target in WINDOWS.items():
        if source not in rate_limits:
            continue
        try:
            windows[target] = parse_window(rate_limits[source], collected_at)
        except ValueError:
            continue
    if not windows:
        raise CollectorUnavailable("no valid window")
    return windows


def query():
    request = json.dumps(REQUEST) + "\n"
    result = subprocess.run(
        [CLAUDE, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
         "--no-session-persistence", "--setting-sources", "", "--settings", '{"disableAllHooks":true}',
         "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--tools", ""],
        cwd="/tmp", input=request, capture_output=True, text=True, timeout=TIMEOUT, check=True,
        env={"HOME": os.path.expanduser("~"), "PATH": "/usr/local/bin:/usr/bin:/bin",
             "LANG": "C.UTF-8", "TZ": "America/Sao_Paulo"},
    )
    return result.stdout


def main():
    try:
        output = query()
        sampled_at = current_time()
        windows = parse_response(output, sampled_at)
    except subprocess.TimeoutExpired:
        print("claude-plan: timeout", file=sys.stderr)
        return 1
    except subprocess.SubprocessError as exc:
        print(f"claude-plan: client failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"claude-plan: client unavailable ({type(exc).__name__})", file=sys.stderr)
        return 1
    except CollectorUnavailable as exc:
        print(f"claude-plan: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({
        "v": 2,
        "sampled_at": sampled_at.strftime(STAMP),
        "windows": windows,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
