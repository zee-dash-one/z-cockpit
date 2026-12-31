"""Wrapper de agente: roda `agent-fallback.sh` e grava `agent_runs` com a cota antes e depois.

Cota = tokens usados do agente em `agent-control.sh status`, na janela mais longa disponível
(monthly, weekly, daily). Saída malformada ou script ausente deixa a cota NULL, sem derrubar nada.
O prompt vai como argumento único; nada passa por shell.
"""

from __future__ import annotations

import fcntl
import os
import re
import sqlite3
import time
from typing import Any, Optional

from server import executors
from server import jobs_core as jc
from server.collectors import iso
from server.collectors._util import redact
from server.collectors.quotas import parse_agent_control
from server.config import (agent_control_path, agent_fallback_path, agent_timeout, job_timeout, grok_path,
                           opencode_backoff_429, opencode_interval, opencode_models, opencode_pace_file,
                           opencode_path, program_path, rate_limiter_path, docker_path, malice_container,
                           malice_hermes, repos_base)
from server.execproc import ExecResult, ExecTimeout, minimal_env, run_limited

TOKENS_ESTIMATE = {"junior": 2000, "light": 2000, "padrao": 4000, "senior": 8000, "heavy": 8000}
STATUS_TIMEOUT = 15
PERIOD_ORDER = ("monthly", "weekly", "daily")
ERROR_MAX = 500


def task_type(agent: str, tier: str) -> str:
    """Tipo de tarefa de agent-fallback.sh para (agent, tier)."""
    if agent == "opencode":
        return "opencode"
    norm = executors.normalize_tier(tier)
    legacy = "heavy" if norm == "senior" else "light"
    if agent == "gemini":
        return "gemini-light" if legacy == "light" else "gemini-pro"
    return f"{agent}-{legacy}"


def _flag(name: str, value: Optional[str]) -> list[str]:
    return [name, value] if value else []


def agent_argv(agent: str, tier: str, prompt: str, model: Optional[str] = None,
               effort: Optional[str] = None) -> list[str]:
    """Comando por TIPO de agente. Sem modelo nem esforço, o comando é o de sempre."""
    if agent == "malice":
        # roda dentro do container dela; o `timeout` de dentro vence antes, porque matar o `docker exec` não a mata
        limit = max(1, int(agent_timeout(tier)) - 30)
        return [docker_path(), "exec", malice_container(), "timeout", str(limit), malice_hermes(),
                "chat", "-q", prompt, *_flag("-m", model), *_flag("--reasoning", effort),
                "--oneshot", "-Q", "-t", "file,terminal"]
    if agent == "grok":   # sandbox off: o uso do plano grava em ~/.grok; falha sai com código diferente de 0
        return [grok_path(), "--always-approve", "--sandbox", "disabled", *_flag("-m", model),
                *_flag("--reasoning-effort", effort), "-p", prompt]
    if agent == "opencode":
        chosen = model or opencode_models()[0]
        return [opencode_path(), "run", "--auto", "--archived", "-m",
                f"{chosen}#{effort}" if effort else chosen, prompt]
    if not model and not effort:
        return [agent_fallback_path(), task_type(agent, tier), str(TOKENS_ESTIMATE[tier]), prompt]
    if agent == "codex":
        return [program_path("codex"), "exec", "--skip-git-repo-check", *_flag("-m", model),
                *(["-c", f"model_reasoning_effort={effort}"] if effort else []), prompt]
    if agent == "claude":
        return [program_path("claude"), *_flag("--model", model), *_flag("--effort", effort), "-p", prompt]
    if agent == "gemini":
        return [program_path("gemini"), *_flag("-m", model), "-p", prompt]
    return [program_path("agy"), f"--print={prompt}", *_flag("--model", model), *_flag("--effort", effort)]


def _gate(script: str, *args: str) -> bool:
    try:
        return run_limited([script, *args], timeout=STATUS_TIMEOUT, env=minimal_env(with_home=True)).rc == 0
    except (ExecTimeout, OSError):
        return False


class QuotaRefused(Exception):
    pass


def run_direct(kind: str, tier: str, argv: list[str], *, cwd: Optional[str], timeout: float) -> ExecResult:
    """Programa chamado sem o agent-fallback.sh, repetindo a regra de cota dele (checar, reservar, devolver)."""
    tokens = str(TOKENS_ESTIMATE[tier])
    wanted = [("tokens", tokens)] + ([("requests", "1")] if kind == "codex" else [])
    for metric, n in wanted:
        if not _gate(agent_control_path(), "check", kind, metric, n):
            raise QuotaRefused()
    for metric, n in (("requests", "1"), ("tokens", tokens)):
        if not _gate(rate_limiter_path(), "check", kind, metric, n):
            raise QuotaRefused()
    for metric, n in wanted:
        _gate(agent_control_path(), "reserve", kind, metric, n)
    ok = False
    try:
        result = run_limited(argv, timeout=timeout, env=minimal_env(with_home=True), cwd=cwd)
        ok = result.rc == 0
        return result
    finally:
        if ok:
            for metric, n in (("requests", "1"), ("tokens", tokens)):
                _gate(rate_limiter_path(), "record", kind, metric, n)
        else:
            for metric, n in wanted:
                _gate(agent_control_path(), "release", kind, metric, n)


def _opencode_free_limit(result: ExecResult) -> bool:
    """O gateway do free tier devolveu 429; outros erros não são de cota e não devem ser repetidos."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", (result.output + result.tail).decode("utf-8", errors="replace")).lower()
    return result.rc != 0 and any(mark in text for mark in (
        "provider.free-limit", "freeusagelimiterror", "free usage limit", "http 429",
    ))


def _ultima_chamada(arq) -> Optional[float]:
    try:
        arq.seek(0)
        return float(arq.read().strip())
    except (OSError, ValueError):
        return None


def _registrar_chamada(arq) -> None:
    arq.seek(0)
    arq.truncate()
    arq.write(f"{time.time():.6f}")
    arq.flush()


def run_opencode(prompt: str, *, cwd: Optional[str], timeout: float, models: Optional[list[str]] = None,
                 effort: Optional[str] = None) -> ExecResult:
    """Modelo fixo, sem fallback e sem paralelismo; respeita intervalo mínimo e retenta só o 429 do free tier.

    A trava no arquivo de ritmo serializa as vagas do runner e guarda o instante da última chamada,
    para que o cockpit não dispare rajadas ao OpenCode.
    """
    chosen = (models or opencode_models())[0]
    argv = agent_argv("opencode", "light", prompt, chosen, effort)
    deadline = time.time() + timeout
    interval = opencode_interval()
    backoff = opencode_backoff_429()
    tentativas = len(backoff) + 1
    log = b""
    with os.fdopen(os.open(opencode_pace_file(), os.O_CREAT | os.O_RDWR, 0o660), "r+") as arq:
        fcntl.flock(arq, fcntl.LOCK_EX)
        for tentativa in range(tentativas):
            restante = deadline - time.time()
            if restante <= 0:
                return ExecResult(rc=124, output=log + b"timeout antes da chamada ao OpenCode\n")
            ultima = _ultima_chamada(arq)
            if ultima is not None:
                espera = interval - (time.time() - ultima)
                if espera > 0:
                    time.sleep(min(espera, restante))
            restante = deadline - time.time()
            if restante <= 0:
                return ExecResult(rc=124, output=log + b"timeout antes da chamada ao OpenCode\n")
            try:
                result = run_limited(argv, timeout=restante, env=minimal_env(with_home=True), cwd=cwd)
            except ExecTimeout as exc:
                exc.result.output = log + exc.result.output
                raise
            _registrar_chamada(arq)
            result.output = log + result.output
            espera = backoff[tentativa] if tentativa < len(backoff) else 0
            if not _opencode_free_limit(result) or not espera or espera >= deadline - time.time():
                return result
            time.sleep(espera)
            log = result.output + f"\n[cockpit] 429 do OpenCode; retentando em {espera:g}s com {chosen}\n".encode()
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
    # tipo, modelo, esforço e ligado vêm do cadastro na hora de rodar, nunca do payload
    chosen = executors.enabled(conn, agent)
    kind = chosen["type"] if chosen else agent
    model, effort = executors.resolve_tier(chosen, tier) if chosen else (None, None)
    before = quota_tokens(kind)
    cur = conn.execute(
        "INSERT INTO agent_runs (project_id, job_id, agent, model, task, status, started_at, quota_before) "
        "VALUES (?, ?, ?, ?, ?, 'running', ?, ?)",
        (project_id, job_id, agent, model, redact(task_ref or prompt)[:200], iso(jc.utcnow()), before))
    run_id = cur.lastrowid
    conn.commit()

    result = ExecResult(rc=-1, output=b"")
    error = ""
    argv: list[str] = []
    limit = agent_timeout(tier)
    try:
        if chosen is None:
            raise LookupError()
        argv = agent_argv(kind, tier, prompt, model if kind != "opencode" else None, effort)
        if kind == "opencode":
            result = run_opencode(prompt, cwd=cwd, timeout=limit,
                                  models=executors.models_of(model), effort=effort)
        elif kind in executors.DIRECT_AGENTS and (model or effort):
            result = run_direct(kind, tier, argv, cwd=cwd, timeout=limit)
        else:
            result = run_limited(argv, timeout=limit, env=minimal_env(with_home=True), cwd=cwd)
        if result.rc != 0:
            error = _tail(result.output.decode("utf-8", errors="replace")) or f"saiu com código {result.rc}"
        elif kind == "malice":
            error = malice_verdict(result.tail.decode("utf-8", errors="replace"))
            result.rc = 1 if error else 0
    except ExecTimeout as exc:
        result = exc.result
        error = (f"timeout após {limit / 60:.0f} min (nível {executors.normalize_tier(tier)}): "
                 + _tail(result.output.decode("utf-8", errors="replace")))
        result.rc = 124
    except LookupError:
        result.rc = 1
        error = "agente não cadastrado ou desligado; nada foi executado"
    except QuotaRefused:
        result.rc = 1
        error = f"cota ou limite de uso de {kind} não permite executar agora"
    except FileNotFoundError:
        result.rc = 127
        error = f"executável não encontrado ({os.path.basename(argv[0]) if argv else 'agente'})"
    except PermissionError:
        result.rc = 126
        error = "sem permissão para executar o programa do agente"
    except Exception as exc:  # noqa: BLE001
        result.rc = 1
        error = f"falha ao executar: {type(exc).__name__}"
    finally:
        after = quota_tokens(kind)
        conn.execute(
            "UPDATE agent_runs SET status = ?, ended_at = ?, quota_after = ?, error = ? WHERE id = ?",
            ("success" if result.rc == 0 else "failed", iso(jc.utcnow()), after, error[:ERROR_MAX] or None, run_id))
        conn.commit()
    return result, error
