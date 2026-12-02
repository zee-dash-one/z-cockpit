"""Preenche project_access a partir das pastas em /data/git/z-one.

Para cada projeto cadastrado: caminho local, URL do origin (sem usuário ou senha embutidos),
branch de referência (HEAD do origin, ou 'main') e se é git. Idempotente: atualiza o que já existe.

Uso: python -m server.seed_access [raiz]
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from server.db import connect, migrate

DEFAULT_ROOT = Path("/data/git/z-one")


def _git(repo: Path, *args: str) -> str | None:
    try:
        # safe.directory: o seed roda como zcockpit e os repos são do melchior (sem isso o git recusa
        # o repo por "dubious ownership" e o seed marcaria todos como não-git).
        out = subprocess.run(
            ["git", "--no-optional-locks", "-c", f"safe.directory={repo}", "-c", "core.fsmonitor=false",
             "-C", str(repo), *args],
            capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else None


def clean_remote(url: str | None) -> str | None:
    """Remove credenciais de URLs http(s): https://user:token@host/... -> https://host/..."""
    if not url:
        return None
    return re.sub(r"^(https?://)[^/@]+@", r"\1", url)


def describe(path: Path) -> dict:
    is_git = path.is_dir() and _git(path, "rev-parse", "--git-dir") is not None
    remote = clean_remote(_git(path, "remote", "get-url", "origin")) if is_git else None
    head = _git(path, "symbolic-ref", "--short", "refs/remotes/origin/HEAD") if is_git else None
    branch = head.split("/", 1)[1] if head and "/" in head else "main"
    return {"local_path": str(path), "git_remote": remote, "default_branch": branch, "is_git": 1 if is_git else 0}


def seed_access(root: Path = DEFAULT_ROOT) -> int:
    migrate()
    conn = connect()
    count = 0
    try:
        for row in conn.execute("SELECT id, slug FROM projects").fetchall():
            info = describe(root / row["slug"])
            conn.execute(
                "INSERT INTO project_access (project_id, local_path, git_remote, default_branch, is_git) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(project_id) DO UPDATE SET local_path = excluded.local_path, "
                "git_remote = excluded.git_remote, default_branch = excluded.default_branch, "
                "is_git = excluded.is_git, updated_at = datetime('now')",
                (row["id"], info["local_path"], info["git_remote"], info["default_branch"], info["is_git"]),
            )
            count += 1
        conn.commit()
    finally:
        conn.close()
    return count


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_ROOT
    print(f"{seed_access(target)} projeto(s) com acesso registrado")
