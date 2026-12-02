"""Utilitários comuns: subprocesso seguro, leitura limitada de arquivo e projetos com caminho."""

from __future__ import annotations

import os
import re
import sqlite3
import stat
import subprocess
from pathlib import Path
from typing import Optional

MAX_FILE = 1_000_000          # arquivos acima de 1 MB são ignorados
MAX_OUTPUT = 262_144          # saída de subprocesso: no máximo 256 KB

# Segredos que podem aparecer em mensagens de erro.
_SECRET_RES = [
    (re.compile(r"(://)[^/\s@]+@"), r"\1***@"),
    (re.compile(r"(?i)\bbearer\s+\S+"), "bearer ***"),
    (re.compile(r"(?i)\b(token|password|passwd|secret|api[_-]?key|authorization)\b\s*[=:]\s*\S+"), r"\1=***"),
]


_CONTROL_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|[\x00-\x08\x0b-\x1f\x7f]")


def redact(text: str) -> str:
    """Tira segredos e caracteres de controle (ANSI, NUL) antes de gravar ou exibir."""
    text = _CONTROL_RE.sub("", text)
    for rx, rep in _SECRET_RES:
        text = rx.sub(rep, text)
    return text


def run_cmd(args: list[str], timeout: float, env: Optional[dict] = None) -> tuple[int, str]:
    """Roda um comando sem shell. Devolve (rc, stdout). Levanta TimeoutError, FileNotFoundError, PermissionError."""
    try:
        proc = subprocess.run(
            args, capture_output=True, timeout=timeout, shell=False, env=env, stdin=subprocess.DEVNULL, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"timeout após {timeout:g}s") from exc
    out = proc.stdout[:MAX_OUTPUT].decode("utf-8", errors="replace")
    return proc.returncode, out


def safe_env() -> dict:
    return {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/nonexistent"),
        "LANG": "C",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
    }


def project_dir(local_path: str) -> Optional[Path]:
    """Pasta do projeto validada: absoluta, sem `..`, sem NUL, existente. None se não servir."""
    if not local_path or "\x00" in local_path or not os.path.isabs(local_path):
        return None
    if ".." in Path(local_path).parts:
        return None
    p = Path(local_path)
    try:
        if not p.is_dir():
            return None
        return Path(os.path.realpath(p))
    except OSError:
        return None


def read_inside(root: Path, entry: Path, max_size: int = MAX_FILE) -> Optional[str]:
    """Lê um arquivo regular que, depois de resolvido, continua dentro de `root`. None se recusado.

    Recusa symlink que sai da pasta, arquivo especial (FIFO, device) e arquivo acima de `max_size`.
    """
    try:
        real = Path(os.path.realpath(entry))
        real.relative_to(root)
        st = os.stat(real)
        if not stat.S_ISREG(st.st_mode) or st.st_size > max_size:
            return None
        with open(real, "rb") as fh:
            data = fh.read(max_size + 1)
    except (OSError, ValueError):
        return None
    if len(data) > max_size:
        return None
    return data.decode("utf-8", errors="replace")


def inside(root: Path, entry: Path) -> bool:
    try:
        Path(os.path.realpath(entry)).relative_to(root)
        return True
    except (OSError, ValueError):
        return False


def projects_with_path(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT p.id, p.slug, a.local_path, a.is_git FROM projects p "
        "JOIN project_access a ON a.project_id = p.id WHERE p.stage != 'arquivado' ORDER BY p.id"
    ).fetchall()


SNAPSHOT_MAX_AGE = 300  # retrato do host mais velho que 5 min conta como indisponível


def read_snapshot(path: str, now_ts: float | None = None, max_age: float = SNAPSHOT_MAX_AGE) -> str:
    """Lê um arquivo do retrato do host: sem symlink, até 256 KB, e recente.

    Levanta OSError (arquivo ausente, symlink, grande demais) ou TimeoutError (retrato velho).
    """
    import time

    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise OSError("retrato não é arquivo regular")
    if st.st_size > MAX_OUTPUT:
        raise OSError("retrato grande demais")
    age = (now_ts if now_ts is not None else time.time()) - st.st_mtime
    if age > max_age:
        raise TimeoutError(f"retrato com {int(age)}s")
    with open(path, "rb") as fh:
        return fh.read(MAX_OUTPUT).decode("utf-8", errors="replace")
