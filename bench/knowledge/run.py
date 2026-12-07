#!/usr/bin/env python3
"""Benchmark of the knowledge system: same questions to several agents, read only, on a clean clone.

Usage: run.py <codex|opencode|malice> [--repo /var/tmp/zkbench] [--out /var/tmp/zkbench-out] [--only N1,N2]
The agents are the measuring instrument: what is measured is how much repository text each one had to load.
Raw transcripts stay in --out (never commit them); metrics.json and answers are written there too.
"""
import argparse, json, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
MALICE_DIR = "/opt/data/zkbench-tmp"  # disposable copy inside the MALICE container


def command(agent, prompt, repo):
    if agent == "codex":
        return ["codex", "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral", "--json", "-C", repo, prompt]
    if agent == "opencode":
        return ["opencode", "run", "-m", "opencode/hy4-flash-free", "--format", "json", "--archived", prompt]
    return ["sudo", "-n", "docker", "exec", "-w", MALICE_DIR, "malice-hermes", "timeout", "280", "/opt/hermes/.venv/bin/hermes",
            "chat", "-q", prompt, "--oneshot", "-Q", "--format", "stream-json", "-t", "file,terminal", "--in", MALICE_DIR]


def events(text):
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                yield json.loads(line)
            except ValueError:
                pass


def parse(agent, text):
    """-> (answer, [(call, output)], usage{input, cached, output})"""
    answer, calls, use = [], [], {"input": 0, "cached": 0, "output": 0}
    for e in events(text):
        if agent == "codex":
            it = e.get("item") or {}
            if e.get("type") == "item.completed" and it.get("type") == "agent_message":
                answer = [it.get("text", "")]
            if e.get("type") == "item.completed" and it.get("type") == "command_execution":
                calls.append((it.get("command", ""), it.get("aggregated_output", "")))
            if e.get("type") == "turn.completed":
                u = e.get("usage") or {}
                use = {"input": u.get("input_tokens", 0), "cached": u.get("cached_input_tokens", 0), "output": u.get("output_tokens", 0)}
        elif agent == "opencode":
            p = e.get("part") or {}
            if e.get("type") == "text":
                answer.append(p.get("text", ""))
            if p.get("type") == "tool":
                st = p.get("state") or {}
                calls.append((f'{p.get("tool")} {json.dumps(st.get("input"), ensure_ascii=False)}', str(st.get("output") or st.get("error") or "")))
            if e.get("type") == "step_finish":
                t = p.get("tokens") or {}
                c = (t.get("cache") or {}).get("read", 0)
                use["input"] += t.get("input", 0) + c
                use["cached"] += c
                use["output"] += t.get("output", 0) + t.get("reasoning", 0)
        else:
            kind = e.get("type")
            if kind == "result":
                answer = [e.get("text", "")]
                t = e.get("tokens") or {}
                use = {"input": t.get("input", 0) + t.get("cache_read", 0), "cached": t.get("cache_read", 0), "output": t.get("output", 0)}
            elif kind and "tool" in kind:
                if "result" in kind:
                    out = e.get("output") or e.get("result") or e.get("content") or e.get("text") or ""
                    out = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
                    if calls:
                        calls[-1] = (calls[-1][0], calls[-1][1] + out)
                else:
                    calls.append((f'{e.get("name") or e.get("tool")} {json.dumps(e.get("input") or e.get("args"), ensure_ascii=False)}', ""))
    return "\n".join(answer).strip(), calls, use


def malice_calls(raw, calls):
    """The stream cuts tool output at 5000 chars: take the full text from the exported session."""
    sid = next((e.get("session_id") for e in events(raw) if e.get("type") == "result"), None)
    if not sid or not re.match(r"^[A-Za-z0-9_-]+$", sid):
        return calls
    out = f"{MALICE_DIR}/.sess.jsonl"
    dock = ["sudo", "-n", "docker", "exec", "malice-hermes"]
    subprocess.run(dock + ["/opt/hermes/.venv/bin/hermes", "sessions", "export", "--session-id", sid, out], capture_output=True, timeout=60)
    got = subprocess.run(dock + ["cat", out], capture_output=True, text=True, timeout=60).stdout
    subprocess.run(dock + ["rm", "-f", out], capture_output=True, timeout=30)
    try:
        full = [m.get("content") or "" for m in json.loads(got.splitlines()[0])["messages"] if m.get("role") == "tool"]
    except (ValueError, KeyError, IndexError):
        return calls
    if len(full) != len(calls):
        return calls
    return [(c, str(f)) for (c, _), f in zip(calls, full)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("agent", choices=["codex", "opencode", "malice"])
    ap.add_argument("--repo", default="/var/tmp/zkbench")
    ap.add_argument("--out", default="/var/tmp/zkbench-out")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    spec = json.load(open(os.path.join(HERE, "tasks.json"), encoding="utf-8"))
    os.makedirs(a.out, exist_ok=True)
    for task in spec["tasks"]:
        if a.only and task["id"] not in a.only.split(","):
            continue
        prompt = spec["preamble"] + "\n\nPERGUNTA: " + task["question"]
        t0 = time.time()
        try:
            r = subprocess.run(command(a.agent, prompt, a.repo), cwd=a.repo, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
            raw, rc = r.stdout + ("\n" + r.stderr if r.returncode else ""), r.returncode
        except subprocess.TimeoutExpired as ex:
            raw, rc = (ex.stdout.decode() if isinstance(ex.stdout, bytes) else ex.stdout or ""), "timeout"
        base = os.path.join(a.out, f'{a.agent}-{task["id"]}')
        open(base + ".raw", "w", encoding="utf-8").write(raw)
        answer, calls, use = parse(a.agent, raw)
        if a.agent == "malice":
            calls = malice_calls(raw, calls)
        names = " || ".join(c for c, _ in calls)
        m = {"agent": a.agent, "task": task["id"], "level": task["level"], "rc": rc, "seconds": round(time.time() - t0, 1),
             "calls": len(calls), "repo_chars": sum(len(o) for _, o in calls),
             "used_zk": bool(re.search(r"\bzk(/__main__\.py)?\s+(find|show|tree)", names)),
             "used_grep_r": bool(re.search(r"\bgrep\b[^|;&]*\s-\w*[rR]\w*\b|\brg\b|search_files", names)),
             "input": use["input"], "cached": use["cached"], "output": use["output"], "answered": bool(answer)}
        json.dump(m, open(base + ".json", "w"), indent=1)
        open(base + ".answer.md", "w", encoding="utf-8").write(answer + "\n")
        open(base + ".calls", "w", encoding="utf-8").write("\n".join(f"{len(o):>7} {c[:300]}" for c, o in calls) + "\n")
        print(json.dumps(m, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
