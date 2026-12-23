"""Lê somente account/rateLimits/read do Codex. A saída contém apenas números."""
from datetime import datetime
from pathlib import Path
import json
import os
import select
import subprocess
import sys
import time

CODEX = "/usr/local/bin/codex"
TIMEOUT = 12
MAX_LINE = 1_000_000
OFFICIAL_WINDOWS = (300, 10080)
CALLS = (
    ("initialize", {"clientInfo": {"name": "z_cockpit", "version": "1"}}),
    ("account/rateLimits/read", {}),
)


class CollectorUnavailable(Exception):
    """A consulta da conta não devolveu leitura oficial utilizável."""


def _used_percent(value):
    if type(value) is bool or value is None:
        return None
    if type(value) is int and 0 <= value <= 100:
        return value
    if type(value) is float and value.is_integer() and 0 <= value <= 100:
        return int(value)
    return None


def _window(raw, now):
    if not isinstance(raw, dict):
        return None
    minutes = raw.get("windowDurationMins")
    pct = _used_percent(raw.get("usedPercent"))
    reset = raw.get("resetsAt")
    if (type(minutes) is int and minutes in OFFICIAL_WINDOWS and pct is not None
            and type(reset) is int and reset > now):
        return dict(minutes=minutes, used_pct=pct, resets_at=reset)
    return None


def _limits(result):
    if not isinstance(result, dict):
        return {}
    by_id = result.get("rateLimitsByLimitId")
    if isinstance(by_id, dict) and isinstance(by_id.get("codex"), dict):
        return by_id["codex"]
    limits = result.get("rateLimits")
    return limits if isinstance(limits, dict) else {}


def reduce_limits(result, now):
    limits = _limits(result)
    found = {}
    limit_id = limits.get("limitId")
    if limits and limit_id in (None, "codex"):
        for key in ("primary", "secondary"):
            row = _window(limits.get(key), now)
            if row:
                found[row["minutes"]] = row
    windows = [found[minutes] for minutes in OFFICIAL_WINDOWS if minutes in found]
    return dict(sampled_at=now, windows=windows)


def read_line(stream, deadline):
    fd = stream.fileno()
    buf = getattr(stream, "_codex_buf", bytearray())
    while True:
        newline = buf.find(b"\n")
        if newline >= 0:
            stream._codex_buf = buf[newline + 1:]
            return buf[:newline].decode("utf-8")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise CollectorUnavailable("timeout")
        ready, _, _ = select.select([fd], [], [], remaining)
        if not ready:
            raise CollectorUnavailable("timeout")
        chunk = os.read(fd, 4096)
        if not chunk:
            stream._codex_buf = buf
            raise CollectorUnavailable("eof")
        buf.extend(chunk)
        if len(buf) > MAX_LINE:
            raise CollectorUnavailable("protocol")


def _await_result(stream, request_id, deadline):
    while True:
        try:
            message = json.loads(read_line(stream, deadline))
        except (ValueError, UnicodeDecodeError) as exc:
            raise CollectorUnavailable("protocol") from exc
        if not isinstance(message, dict):
            raise CollectorUnavailable("protocol")
        if message.get("id") != request_id:
            continue
        if "error" in message or "result" not in message:
            raise CollectorUnavailable("protocol")
        return message["result"]


def collect():
    deadline = time.monotonic() + TIMEOUT
    proc = subprocess.Popen(
        [CODEX, "app-server"], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    try:
        result = None
        for request_id, (method, params) in enumerate(CALLS, 1):
            proc.stdin.write((json.dumps(dict(id=request_id, method=method, params=params)) + "\n").encode())
            proc.stdin.flush()
            result = _await_result(proc.stdout, request_id, deadline)
        return reduce_limits(result, int(time.time()))
    except (BrokenPipeError, OSError) as exc:
        raise CollectorUnavailable("protocol") from exc
    finally:
        if proc.stdin:
            proc.stdin.close()
        proc.terminate()
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=1)


def recent_session_limits(root, now):
    """No host com home somente leitura, usa o último token_count do CLI, com a data do evento."""
    best = {"sampled_at": 0, "windows": []}
    days = {datetime.fromtimestamp(now - offset).strftime("%Y/%m/%d") for offset in (0, 86400)}
    files = [path for day in days for path in (root / day).glob("rollout-*.jsonl")]
    for path in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)[:12]:
        if path.is_symlink() or not path.is_file() or path.stat().st_mtime < now - 300:
            continue
        with path.open("rb") as log:
            log.seek(max(0, path.stat().st_size - 2_000_000))
            for line in reversed(log.read().splitlines()):
                if b'"token_count"' not in line:
                    continue
                try:
                    event = json.loads(line)
                    payload = event["payload"]
                    if event["type"] != "event_msg" or payload["type"] != "token_count":
                        continue
                    limits = payload.get("rate_limits") or {}
                    if limits.get("limit_id") != "codex":
                        continue
                    stamp = int(datetime.fromisoformat(event["timestamp"]).timestamp())
                    if not max(best["sampled_at"], now - 300) < stamp <= now:
                        continue
                    account = {"limitId": "codex"}
                    for name in ("primary", "secondary"):
                        w = limits.get(name) or {}
                        account[name] = dict(usedPercent=w.get("used_percent"),
                                             windowDurationMins=w.get("window_minutes"), resetsAt=w.get("resets_at"))
                    result = reduce_limits({"rateLimits": account}, stamp)
                    if result["windows"]:
                        best = result
                        break
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
    return best


def main():
    try:
        result = collect()
    except (CollectorUnavailable, ValueError, OSError, KeyError, TimeoutError):
        result = recent_session_limits(Path.home() / ".codex/sessions", int(time.time()))
    if not result.get("windows"):
        print("codex-quota: unavailable", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
