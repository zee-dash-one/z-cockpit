"""Ação `despachar_tarefas` (plano 09): pega tarefas prontas e cria o job de despacho. Nada aqui executa comando.

É a lógica do antigo `server/task_cron.py` (tarefa 40, fase 3), agora chamada pelo tick como ação de rotina.
Cria o job pelo mesmo caminho do despacho manual (`api_tasks.build_dispatch` + `run_grants.create_dispatch_job`):
dentro da permissão do agente o job nasce `approved` por `permissão:<agente>`; fora dela, `requested`. Regras:

- pronta: status `aberta`, com `assigned_to` (agente da lista de execução), dependências todas `feita`
  (mesmo escopo; código desconhecido ou lixo = espera) e sem job de despacho da tarefa aberto
  (requested/approved/running) nem terminado nas últimas 24 h (evita laço de repetição);
- agente sem permissão vigente (ou revogado, vencido, auto_run desligado): NÃO cria nada, nem com a regra
  `aprovacao: sempre_humana` ou `sensivel: pedir_aprovacao`. Só o pedido manual enche a fila de aprovação. Se a
  permissão cair entre a seleção e a criação, a transação é desfeita;
- tarefa sensível: sem regra `sensivel`, só com `allow_sensitive` na permissão (senão pula); regra `bloquear` pula
  sempre; regra `pedir_aprovacao` cria `requested`. Limite diário do agente esgotado: pula. Repositório ou tier
  fora da permissão vigente: job `requested`;
- regra `aprovacao: sempre_humana`: todo job nasce `requested` (a permissão vigente continua obrigatória);
- tier: `light`; `heavy` só se a tarefa tem prioridade `alta` e a permissão aceita heavy;
- no máximo `max_jobs` (padrão 5) jobs por disparo, por prioridade (alta, media, sem, baixa) e id;
- 3 últimos jobs concluídos do agente falharam: o agente é pulado (evento `dispatch.agent_paused`, 1 a cada 6 h);
- a permissão é relida a cada tarefa; revogar vale na hora; o limite diário é checado na transação do INSERT.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from typing import Optional

from server import jobs_core as jc
from server import run_grants
from server.collectors import iso

DEFAULT_ROUTINE = "despachar_tarefas"
RETRY_WINDOW = timedelta(hours=24)
FAIL_STREAK = 3
PAUSE_EVENT_EVERY = timedelta(hours=6)
OPEN_STATES = ("requested", "approved", "running")


def _deps_done(conn: sqlite3.Connection, task: sqlite3.Row) -> bool:
    """Dependências locais e entre projetos (`projeto#codigo`, `servidor#codigo`) todas `feita`."""
    from server import delegations

    return delegations.deps_status(conn, task)["ready"]


def _guard(task_id: int, now: datetime, window: timedelta = RETRY_WINDOW, unlocked_at: Optional[str] = None):
    """Guarda executada dentro da transação do INSERT: sem job de despacho aberto ou recente da tarefa.

    `unlocked_at`: tarefa que saiu de `aguardando` (dependência concluída) retoma na hora; só contam jobs
    encerrados depois desse instante, então a janela de repetição de 24 h não segura a retomada."""
    cutoff = iso(now - window)
    if unlocked_at and unlocked_at > cutoff:
        cutoff = unlocked_at

    def guard(c: sqlite3.Connection) -> None:
        marks = ",".join("?" * len(OPEN_STATES))
        dup = c.execute(
            f"SELECT 1 FROM jobs WHERE kind = 'run_agent' AND json_extract(payload_json, '$.task_id') = ? AND "
            f"(state IN ({marks}) OR julianday(COALESCE(ended_at, requested_at)) > julianday(?)) LIMIT 1",
            (task_id, *OPEN_STATES, cutoff)).fetchone()
        if dup is not None:
            raise run_grants.Skipped("já existe job de despacho aberto ou recente para a tarefa")
    return guard


def _failing(conn: sqlite3.Connection, agent: str) -> bool:
    rows = conn.execute(
        "SELECT state FROM jobs WHERE kind = 'run_agent' AND json_extract(payload_json, '$.agent') = ? "
        "AND state IN ('done', 'failed') ORDER BY julianday(ended_at) DESC, id DESC LIMIT ?",
        (agent, FAIL_STREAK)).fetchall()
    return len(rows) == FAIL_STREAK and all(r["state"] == "failed" for r in rows)


def _log_pause(conn: sqlite3.Connection, agent: str, now: datetime, routine_id: Optional[int]) -> None:
    from server.routines import emit

    recent = conn.execute("SELECT 1 FROM pipeline_events WHERE kind = 'dispatch.agent_paused' AND agent = ? "
                          "AND julianday(ts) > julianday(?) LIMIT 1", (agent, iso(now - PAUSE_EVENT_EVERY))).fetchone()
    if recent is None:
        emit(conn, "dispatch.agent_paused", f"despacho pulou {agent}: os últimos {FAIL_STREAK} jobs do agente "
             "falharam; despache à mão para retomar", severity="aviso", routine_id=routine_id, agent=agent)
        conn.commit()


def _priority_key(row: sqlite3.Row) -> tuple:
    return ({"alta": 0, "media": 1, None: 2, "baixa": 3}.get(row["priority"], 2), row["id"])


def _choose_tier(conn: sqlite3.Connection, task: sqlite3.Row, now: datetime) -> str:
    """`heavy` só para prioridade alta e quando a permissão vigente cobre heavy neste mesmo repositório."""
    if task["priority"] != "alta":
        return "light"
    g, _ = run_grants.evaluate(conn, agent=task["assigned_to"], tier="heavy", project_slug=task["project_slug"],
                               task=task, now=now)
    return "heavy" if g is not None else "light"


def run(conn: sqlite3.Connection, *, max_jobs: int = 5, now: Optional[datetime] = None,
        approval: str = "automatica_por_permissao", sensitive: Optional[str] = None,
        routine_name: str = DEFAULT_ROUTINE, routine_id: Optional[int] = None,
        run_id: Optional[int] = None, only: Optional[dict] = None) -> dict:
    """`only` = {"task_id", "agent", "tier"}: despacha só essa tarefa (ação rodar_agente), simples ou recorrente."""
    from fastapi import HTTPException

    from server.api_tasks import SUMMARIZED_NOTE, _event, build_dispatch, previous_summarized

    actor = f"rotina:{routine_name}"
    result: dict = {"created": [], "skipped": [], "paused_agents": [], "stopped": None}
    now = now or jc.utcnow()
    jc.expire_stale(conn, now)
    base = "SELECT t.*, p.slug AS project_slug FROM tasks t LEFT JOIN projects p ON p.id = t.project_id "
    if only is None:
        tasks = conn.execute(base + "WHERE t.status = 'aberta' AND t.assigned_to IS NOT NULL "
                             "AND t.kind = 'tarefa'").fetchall()
    else:
        tasks = conn.execute(base + "WHERE t.id = ? AND t.status = 'aberta' AND t.kind IN ('tarefa', 'recorrente')",
                             (only["task_id"],)).fetchall()
        if not tasks:
            result["skipped"].append({"task_id": only["task_id"], "ref": None,
                                      "reason": "tarefa não existe, não está aberta ou não é simples nem recorrente"})
    for task in sorted(tasks, key=_priority_key):
        if len(result["created"]) >= max_jobs:
            result["stopped"] = "limite de jobs por disparo"
            break
        ref = f"{task['project_slug'] or 'servidor'}#{task['code']}"
        window = timedelta(0) if task["kind"] == "recorrente" else RETRY_WINDOW

        def skip(reason: str) -> None:
            result["skipped"].append({"task_id": task["id"], "ref": ref, "reason": reason})

        agent = only["agent"] if only else task["assigned_to"]
        g, reason = run_grants.vigente(conn, agent, now)
        if g is None:
            skip(reason)
            continue
        if _failing(conn, agent):
            if agent not in result["paused_agents"]:
                result["paused_agents"].append(agent)
                _log_pause(conn, agent, now, routine_id)
            skip("últimos 3 jobs do agente falharam")
            continue
        if not _deps_done(conn, task):
            skip("dependência não concluída")
            continue
        try:
            _guard(task["id"], now, window, task["unlocked_at"])(conn)
        except run_grants.Skipped as exc:
            skip(str(exc))
            continue
        force = approval == "sempre_humana"
        if run_grants.is_sensitive(task["title"], task["body"], task["project_slug"]):
            if sensitive == "bloquear":
                skip("tarefa sensível bloqueada pela regra sensivel da rotina")
                continue
            if sensitive == "pedir_aprovacao":
                force = True
            elif not g["allow_sensitive"]:
                skip("tarefa sensível exige o Hil")
                continue
        if not force and g["daily_limit"] is not None and run_grants.used_today(conn, agent, now) >= g["daily_limit"]:
            skip("limite diário do agente atingido")
            continue
        tier = only["tier"] if only else _choose_tier(conn, task, now)
        try:
            ref, payload, project_id = build_dispatch(conn, task, agent, tier)
            job_id, approval_info = run_grants.create_dispatch_job(
                conn, payload=payload, project_id=project_id, task=task, require_grant=True,
                force_requested=force, routine_run_id=run_id,
                summary=f"Tarefa {ref} → {agent} (rotina {routine_name})"[:200], requested_by=actor,
                guard=_guard(task["id"], now, window, task["unlocked_at"]))
        except run_grants.Skipped as exc:
            skip(str(exc))
            continue
        except HTTPException as exc:
            if exc.status_code == 429:
                result["stopped"] = "fila de aprovação cheia"
                break
            skip(f"despacho recusado ({exc.status_code})")
            continue
        except sqlite3.OperationalError as exc:      # banco ocupado por outro processo: tenta no próximo disparo
            skip(f"banco ocupado ({exc})")
            continue
        state = "approved" if approval_info["approved"] else "requested"
        message = (f"rotina {routine_name}: despachada para {agent} ({tier}); job #{job_id} "
                   + (f"aprovado pela permissão #{approval_info['grant_id']} de {agent}" if approval_info["approved"]
                      else f"aguarda aprovação ({approval_info['reason']})")
                   + (SUMMARIZED_NOTE if previous_summarized(payload) else ""))
        detail = {"message": message, "source": "rotina", "routine_id": routine_id, "run_id": run_id,
                  "job_id": job_id, "approved_by": approval_info["approved_by"], "grant_id": approval_info["grant_id"],
                  "auto_approval": approval_info["reason"], "tier": tier}
        before = jc.hold_task(conn, task["id"])
        if before:
            detail["status"] = [before, "em_andamento"]
        _event(conn, task["id"], ref, actor, "update", detail)
        conn.commit()
        result["created"].append({"task_id": task["id"], "ref": ref, "agent": agent, "tier": tier,
                                  "job_id": job_id, "state": state, "reason": approval_info["reason"]})
    return result
