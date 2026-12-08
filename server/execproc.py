"""Execução de subprocesso para o runner: lista de argumentos, sem shell, timeout, saída limitada.

Só o runner e o wrapper de agente importam este módulo; nenhum handler HTTP.
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
from dataclasses import dataclass
from typing import Optional

MAX_OUTPUT = 1_000_000      # bytes guardados da saída; o resto é descartado (e contado)
TAIL = 4096


class ExecTimeout(TimeoutError):
    def __init__(self, seconds: float, result: "ExecResult"):
        super().__init__(f"timeout após {seconds:g}s")
        self.result = result


@dataclass
class ExecResult:
    rc: int
    output: bytes
    dropped: int = 0
    tail: bytes = b""          # últimos TAIL bytes, mesmo quando o começo estoura o limite


def minimal_env(*, with_home: bool = False) -> dict[str, str]:
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}
    if with_home:
        env["HOME"] = os.environ.get("HOME", "/nonexistent")
    return env


def run_limited(argv: list[str], *, timeout: float, env: dict[str, str], max_output: int = MAX_OUTPUT,
                cwd: Optional[str] = None) -> ExecResult:
    """Roda `argv` (shell=False), opcionalmente em `cwd` (já validado por quem chama).

    Levanta FileNotFoundError, PermissionError ou ExecTimeout.
    """
    if not argv or any((not isinstance(a, str)) or "\x00" in a for a in argv):
        raise ValueError("argumento inválido")
    if cwd is not None and (not isinstance(cwd, str) or "\x00" in cwd or not cwd.startswith("/")):
        raise ValueError("cwd inválido")
    proc = subprocess.Popen(
        argv, shell=False, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        start_new_session=True, close_fds=True, cwd=cwd,
    )
    chunks: list[bytes] = []
    state = {"kept": 0, "dropped": 0, "tail": b""}

    def drain() -> None:
        assert proc.stdout is not None
        while True:
            data = proc.stdout.read(65536)
            if not data:
                return
            state["tail"] = (state["tail"] + data)[-TAIL:]
            room = max_output - state["kept"]
            if room > 0:
                chunks.append(data[:room])
                state["kept"] += min(room, len(data))
                state["dropped"] += max(0, len(data) - room)
            else:
                state["dropped"] += len(data)

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()

    def kill_group() -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    timed_out = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_group()
        proc.wait()
    reader.join(timeout=2)
    if reader.is_alive():          # filho em segundo plano segurando o pipe
        kill_group()
        reader.join(timeout=2)
    if proc.stdout:
        proc.stdout.close()
    result = ExecResult(rc=proc.returncode, output=b"".join(chunks), dropped=state["dropped"], tail=state["tail"])
    if timed_out:
        raise ExecTimeout(timeout, result)
    return result
