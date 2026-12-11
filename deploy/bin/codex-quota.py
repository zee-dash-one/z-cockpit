"""Lê somente account/rateLimits/read do Codex. A saída contém apenas números."""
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


if __name__ == "__main__":
    print(json.dumps(collect()))
