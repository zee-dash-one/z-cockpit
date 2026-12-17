#!/usr/bin/python3 -I
"""Agregado de uso do Claude Code para o retrato do host do z-cockpit.

Lê os transcritos locais (`~/.claude/projects/**/*.jsonl`) e soma só `message.id`, `message.usage` e o carimbo de tempo
de cada resposta do assistente. Nunca lê nem imprime conteúdo de mensagem, caminho de projeto ou credencial.
Cada resposta aparece em várias linhas (um bloco por linha): conta-se uma vez por `message.id`.
tokens_in = entrada + criação de cache; leitura de cache não conta (é reaproveitamento, não consumo novo).
Imprime só o JSON agregado em stdout; erro sai com código != 0 e sem stdout.
"""

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

MODEL_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,80}$")
BIG = 10**15


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v < 0:
        return 0
    return int(min(v, BIG))


def window_starts(now):
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return {"daily": day, "weekly": day - timedelta(days=day.weekday()), "monthly": day.replace(day=1)}


def parse_time(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def records(root, since):
    """Rende (id, quando, modelo, entrada, saída) de cada resposta com uso, sem repetir `message.id`."""
    seen = set()
    for base, _dirs, files in os.walk(root):
        for name in files:
            path = os.path.join(base, name)
            if not name.endswith(".jsonl") or os.path.islink(path):
                continue
            try:
                if datetime.fromtimestamp(os.path.getmtime(path), tz=timezone.utc) < since:
                    continue
                fh = open(path, encoding="utf-8", errors="replace")
            except OSError:
                continue
            with fh:
                for raw in fh:
                    if '"usage"' not in raw:
                        continue
                    try:
                        d = json.loads(raw)
                        m = d["message"]
                        usage = m["usage"]
                    except (ValueError, KeyError, TypeError):
                        continue
                    when = parse_time(d.get("timestamp"))
                    mid = m.get("id") if isinstance(m, dict) else None
                    if d.get("type") != "assistant" or when is None or when.tzinfo is None \
                            or not isinstance(mid, str) or mid in seen or not isinstance(usage, dict):
                        continue
                    seen.add(mid)
                    model = m.get("model")
                    yield (mid, when, model if isinstance(model, str) and MODEL_RE.match(model) else "outro",
                           _num(usage.get("input_tokens")) + _num(usage.get("cache_creation_input_tokens")),
                           _num(usage.get("output_tokens")))


def aggregate(recs, now):
    starts = window_starts(now)
    acc = {k: {"requests": 0, "tokens_in": 0, "tokens_out": 0, "models": {}} for k in starts}
    for _mid, when, model, tin, tout in recs:
        for name, start in starts.items():
            if when >= start:
                w = acc[name]
                w["requests"] += 1
                w["tokens_in"] += tin
                w["tokens_out"] += tout
                w["models"][model] = w["models"].get(model, 0) + 1
    out = {}
    for name, w in acc.items():
        top = sorted(w["models"].items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        out[name] = {"requests": w["requests"], "tokens_in": w["tokens_in"], "tokens_out": w["tokens_out"],
                     "top_models": [{"model": m, "requests": n} for m, n in top]}
    return out


def main():
    root = os.environ.get("CLAUDE_PROJECTS_DIR") or os.path.join(os.path.expanduser("~"), ".claude/projects")
    if os.path.islink(root) or not os.path.isdir(root):
        return 1
    now = datetime.now().astimezone()
    since = min(window_starts(now).values()).astimezone(timezone.utc)
    doc = {"v": 1, "generated_at": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "windows": aggregate(records(root, since), now)}
    sys.stdout.write(json.dumps(doc, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception:
        code = 1
    sys.exit(code)
