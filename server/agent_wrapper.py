"""Wrapper de agente: roda `agent-fallback.sh` e grava `agent_runs` com a cota antes e depois.

Cota = tokens usados do agente em `agent-control.sh status`, na janela mais longa disponível
(monthly, weekly, daily). Saída malformada ou script ausente deixa a cota NULL, sem derrubar nada.
O prompt vai como argumento único; nada passa por shell.
"""

from __future__ import annotations

import os
import re
import sqlite3
import time
from typing import Any, Optional

from server import jobs_core as jc
from server.collectors import iso
from server.collectors._util import redact
from server.collectors.quotas import parse_agent_control
from server.config import agent_control_path, agent_fallback_path, job_timeout, grok_path, opencode_models, opencode_path, docker_path, malice_container, malice_hermes, repos_base
from server.execproc import ExecResult, ExecTimeout, minimal_env, run_limited

TOKENS_ESTIMATE = {"light": 2000, "heavy": 8000}
STATUS_TIMEOUT = 15
PERIOD_ORDER = ("monthly", "weekly", "daily")
ERROR_MAX = 500


def task_type(agent: str, tier: str) -> str:
    """Tipo de tarefa de agent-fallback.sh para (agent, tier)."""
    if agent == "opencode":
        return "opencode"
    if agent == "gemini":
        return "gemini-light" if tier == "light" else "gemini-pro"
    return f"{agent}-{tier}"


def agent_argv(agent: str, tier: str, prompt: str, model: Optional[str] = None) -> list[str]:
    """Comando do agente. OpenCode roda direto, sem tela (`run`), aprovando as próprias ferramentas dentro da pasta."""
    if agent == "malice":
        # roda dentro do container dela; o `timeout` de dentro vence antes, porque matar o `docker exec` não a mata
        limit = max(1, int(job_timeout("run_agent")) - 30)
        return [docker_path(), "exec", malice_container(), "timeout", str(limit), malice_hermes(),
                "chat", "-q", prompt, "--oneshot", "-Q", "-t", "file,terminal"]
    if agent == "grok":
        return [grok_path(), "--always-approve", "--sandbox", "enabled", "-p", prompt]   # grava só na pasta de trabalho; falha sai com código diferente de 0
    if agent == "opencode":
        return [opencode_path(), "run", "--standalone", "--auto", "--archived", "-m", model or opencode_models()[0], prompt]
    return [agent_fallback_path(), task_type(agent, tier), str(TOKENS_ESTIMATE[tier]), prompt]


def _opencode_error(result: ExecResult) -> bool:
    """O OpenCode desistiu (provedor, limite, modelo): a última linha escrita começa com `Error:`."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", result.tail.decode("utf-8", errors="replace"))
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    return result.rc != 0 and bool(lines) and lines[-1].startswith("Error:")


def run_opencode(prompt: str, *, cwd: Optional[str], timeout: float) -> ExecResult:
    """Tenta os modelos em ordem. Só passa ao próximo em erro do OpenCode; o tempo total é um só."""
    deadline = time.monotonic() + timeout
    log = b""
    models = opencode_models()
    for i, model in enumerate(models):
        try:
            result = run_limited(agent_argv("opencode", "light", prompt, model),
                                 timeout=max(0.1, deadline - time.monotonic()),
                                 env=minimal_env(with_home=True), cwd=cwd)
        except ExecTimeout as exc:
            exc.result.output = log + exc.result.output
            raise
        result.output = log + result.output
        if i + 1 == len(models) or not _opencode_error(result):
            break
        log = result.output + f"\n[cockpit] {model} falhou; tentando {models[i + 1]}\n".encode()
    return result


def quota_tokens(agent: str) -> Optional[int]:
    """Tokens usados do agente segundo `agent-control.sh status`; None se indisponível ou malformado."""
    try:
        res = run_limited([agent_control_path(), "status"], timeout=STATUS_TIMEOUT, env=minimal_env())
        if res.rc != 0:
            return None
        rows, _ = parse_agent_control(res.output.decode("utf-8", errors="replace"))
    except Exception:  # noqa: BLE001 - qualquer falha aqui só deixa a cota vazia
        return None
    by_window = {w: used for provider, w, used, _lim in rows if provider == f"{agent}:tokens"}
    for window in PERIOD_ORDER:
        if window in by_window:
            return by_window[window]
    return None


class CwdError(ValueError):
    """Pasta de trabalho recusada; a mensagem é segura para gravar (sem caminho do cliente)."""


def resolve_cwd(slug: Any) -> str:
    """Pasta real do projeto `slug` dentro da base dos repositórios. Chamada na hora de executar.

    Recusa: slug fora da regex (ou com `..`), pasta inexistente, que não seja diretório, ou cujo
    caminho real (symlinks resolvidos) saia de `realpath(base) + "/"`. Devolve o caminho resolvido.
    """
    if not jc.valid_slug(slug):
        raise CwdError("cwd_project inválido")
    base = os.path.realpath(repos_base())
    path = os.path.realpath(os.path.join(base, slug))
    if not path.startswith(base.rstrip("/") + "/"):
        raise CwdError("cwd_project fora da base dos repositórios")
    if not os.path.isdir(path):
        raise CwdError("pasta do projeto não existe ou não é diretório")
    return path


def _tail(text: str) -> str:
    return redact(text)[-ERROR_MAX:]


def malice_verdict(output: str) -> str:
    """'' quando a última linha `RESULTADO:` é OK; senão o motivo. O código de saída dela não diz se a tarefa deu certo."""
    lines = [l.strip() for l in output.splitlines() if l.strip().startswith("RESULTADO:")]
    if not lines:
        return "a MALICE terminou sem a linha RESULTADO (não dá para saber se fez a tarefa)"
    return "" if lines[-1] == "RESULTADO: OK" else redact(lines[-1])[:500]


def run_agent_job(conn: sqlite3.Connection, *, job_id: int, project_id: Optional[int], payload: dict,
                  cwd: Optional[str] = None, task_ref: Optional[str] = None) -> tuple[ExecResult, str]:
    """Executa o job `run_agent`. Devolve (resultado, erro_redigido). `agent_runs` é gravado aqui.

    `cwd` já vem resolvido por `resolve_cwd` (o runner valida antes de chamar); `task_ref` vai para
    `agent_runs.task` no lugar do prompt quando o job veio de um despacho de tarefa.
    """
    agent, tier, prompt = payload["agent"], payload["tier"], payload["prompt"]
    before = quota_tokens(agent)
    cur = conn.execute(
        "INSERT INTO agent_runs (project_id, job_id, agent, task, status, started_at, quota_before) "
        "VALUES (?, ?, ?, ?, 'running', ?, ?)",
        (project_id, job_id, agent, redact(task_ref or prompt)[:200], iso(jc.utcnow()), before))
    run_id = cur.lastrowid
    conn.commit()

    result = ExecResult(rc=-1, output=b"")
    error = ""
    try:
        argv = agent_argv(agent, tier, prompt)
        if agent == "opencode":
            result = run_opencode(prompt, cwd=cwd, timeout=job_timeout("run_agent"))
        else:
            result = run_limited(argv, timeout=job_timeout("run_agent"), env=minimal_env(with_home=True), cwd=cwd)
        if result.rc != 0:
            error = _tail(result.output.decode("utf-8", errors="replace")) or f"saiu com código {result.rc}"
        elif agent == "malice":
            error = malice_verdict(result.tail.decode("utf-8", errors="replace"))
            result.rc = 1 if error else 0
    except ExecTimeout as exc:
        result = exc.result
        error = "timeout: " + _tail(result.output.decode("utf-8", errors="replace"))
        result.rc = 124
    except FileNotFoundError:
        result.rc = 127
        error = f"executável não encontrado ({os.path.basename(argv[0]) if argv else 'agente'})"
    except PermissionError:
        result.rc = 126
        error = "sem permissão para executar agent-fallback.sh"
    except Exception as exc:  # noqa: BLE001
        result.rc = 1
        error = f"falha ao executar: {type(exc).__name__}"
    finally:
        after = quota_tokens(agent)
        conn.execute(
            "UPDATE agent_runs SET status = ?, ended_at = ?, quota_after = ?, error = ? WHERE id = ?",
            ("success" if result.rc == 0 else "failed", iso(jc.utcnow()), after, error[:ERROR_MAX] or None, run_id))
        conn.commit()
    return result, error
