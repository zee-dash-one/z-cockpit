"""Lê somente account/rateLimits/read do Codex. A saída contém apenas números."""
from datetime import datetime
from pathlib import Path
import json
import subprocess
import time


def reduce_limits(result, now):
    limits = (result.get("rateLimitsByLimitId") or {}).get("codex") or result.get("rateLimits") or {}
    rows = []
    if limits.get("limitId") == "codex":
        for key in ("primary", "secondary"):
            window = limits.get(key) or {}
            minutes, pct, reset = (window.get(k) for k in ("windowDurationMins", "usedPercent", "resetsAt"))
            if (type(minutes) is int and minutes > 0 and type(pct) in (int, float) and 0 <= pct <= 100
                    and type(reset) is int and reset > now):
                rows.append(dict(minutes=minutes, used_pct=pct, resets_at=reset))
    return dict(sampled_at=now, windows=rows)


def collect():
    with subprocess.Popen(["/usr/local/bin/codex", "app-server"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as cli:
        try:
            calls = [("initialize", {"clientInfo": {"name": "z_cockpit", "version": "1"}}),
                     ("account/rateLimits/read", {})]
            for i, (method, params) in enumerate(calls, 1):
                cli.stdin.write(json.dumps(dict(id=i, method=method, params=params)) + "\n")
                cli.stdin.flush()
                while True:
                    response = json.loads(cli.stdout.readline())
                    if response.get("id") == i:
                        break
                if "result" not in response:
                    raise ValueError("consulta indisponível")
            return reduce_limits(response["result"], int(time.time()))
        finally:
            cli.terminate()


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


if __name__ == "__main__":
    try:
        result = collect()
    except (ValueError, OSError, KeyError):
        result = recent_session_limits(Path.home() / ".codex/sessions", int(time.time()))
    print(json.dumps(result))
