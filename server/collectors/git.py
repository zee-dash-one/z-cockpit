"""Coletor git: data do último commit, quantos arquivos estão alterados e o commit da `main`, por projeto.

Só leitura: `git --no-optional-locks`, sem hooks e sem fsmonitor (um repo hostil não executa nada).
O commit da main é a referência LOCAL `refs/heads/main` (sem fetch, sem rede); sem main = NULL e o resto da
coleta não muda. Uma linha por projeto e coleta em `git_state`.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from typing import Callable

from server.collectors import CollectResult, clip, iso, parse_iso
from server.collectors._util import project_dir, projects_with_path, redact, run_cmd, safe_env

TIMEOUT = 10
SHA_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?\Z")


def _real_git(path: str, args: list[str], timeout: float) -> tuple[int, str]:
    cmd = ["git", "--no-optional-locks", "-c", f"safe.directory={path}", "-c", "core.fsmonitor=false",
           "-c", "core.hooksPath=/dev/null", "-C", path, *args]
    return run_cmd(cmd, timeout, env=safe_env())


def _collect_one(git: Callable, path: str) -> tuple[bool, str | None, int | None, str | None]:
    """(ok, last_commit_iso, dirty, error)"""
    try:
        rc, out = git(path, ["log", "-1", "--format=%cI"], TIMEOUT)
        if rc != 0:
            return False, None, None, "não é repositório git ou sem commits"
        last = parse_iso(out.strip())
        if last is None:
            return False, None, None, "data de commit ilegível"
        rc2, out2 = git(path, ["status", "--porcelain"], TIMEOUT)
        dirty = len([ln for ln in out2.splitlines() if ln.strip()]) if rc2 == 0 else None
        return True, iso(last), dirty, None
    except TimeoutError as exc:
        return False, None, None, str(exc)
    except (FileNotFoundError, PermissionError) as exc:
        return False, None, None, f"git indisponível: {type(exc).__name__}"


def _main_commit(git: Callable, path: str) -> str | None:
    """Commit de refs/heads/main ou None (sem main, erro ou saída fora do formato). Nunca derruba a coleta."""
    try:
        rc, out = git(path, ["rev-parse", "--verify", "--quiet", "refs/heads/main^{commit}"], TIMEOUT)
    except (TimeoutError, FileNotFoundError, PermissionError):
        return None
    sha = (out or "").strip()
    return sha if rc == 0 and SHA_RE.match(sha) else None


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    git = sources.get("git_run") or _real_git
    ts = iso(now)
    res = CollectResult()
    rows = projects_with_path(conn)
    for r in rows:
        if not r["is_git"]:
            continue
        root = project_dir(r["local_path"])
        if root is None:
            ok, last, dirty, err = False, None, None, "caminho inexistente ou inválido"
        else:
            ok, last, dirty, err = _collect_one(git, str(root))
        main = _main_commit(git, str(root)) if ok else None
        conn.execute(
            "INSERT OR IGNORE INTO git_state (project_id, ts, ok, last_commit_at, dirty, error, main_commit) "
            "VALUES (?,?,?,?,?,?,?)",
            (r["id"], ts, 1 if ok else 0, last, dirty, clip(redact(err), 200) if err else None, main),
        )
        if ok:
            res.items += 1
        else:
            res.warnings.append(f"{r['slug']}: {err}")
    conn.commit()
    return res
