"""Cron de tarefas (tarefa 40, fase 3): pega tarefas prontas e cria o job de despacho. Nada aqui executa comando.

Uma execução (`python -m server.task_cron --once`) seleciona tarefas PRONTAS e cria o job pelo mesmo caminho
do despacho manual (`api_tasks.build_dispatch` + `run_grants.create_dispatch_job`): dentro da permissão do
agente o job nasce `approved` por `permissão:<agente>`; fora dela, `requested`. Regras:

- pronta: status `aberta`, com `assigned_to` (agente da lista de execução), dependências todas `feita`
  (mesmo escopo; código desconhecido ou lixo = espera) e sem job de despacho da tarefa aberto
  (requested/approved/running) nem terminado nas últimas 24 h (evita laço de repetição);
- agente sem permissão vigente (ou revogado, vencido, auto_run desligado): NÃO cria nada. Só o pedido manual
  enche a fila de aprovação. Se a permissão cair entre a seleção e a criação, a transação é desfeita;
- tarefa sensível sem `allow_sensitive` e agente com limite diário esgotado também são puladas (o job
  `requested` só ficaria na fila). Repositório ou tier fora da permissão vigente: job `requested`;
- tier: `light`; `heavy` só se a tarefa tem prioridade `alta` e a permissão aceita heavy;
- no máximo `--max-jobs` (padrão 5) jobs por execução, por prioridade (alta, media, sem, baixa) e id;
- 3 últimos jobs concluídos do agente falharam: o agente é pulado (evento de aviso, no máximo 1 a cada 6 h);
- a permissão é relida a cada tarefa; revogar vale na hora; o limite diário é checado na transação do INSERT.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException

from server import jobs_core as jc
from server import run_grants
from server.api_tasks import _event, _now, build_dispatch
from server.collectors import iso
from server.db import connect, migrate

ACTOR = "cron"
DEFAULT_MAX_JOBS = 5
MAX_JOBS_CAP = 50
RETRY_WINDOW = timedelta(hours=24)
FAIL_STREAK = 3
PAUSE_EVENT_EVERY = timedelta(hours=6)
OPEN_STATES = ("requested", "approved", "running")


def _deps_done(conn: sqlite3.Connection, task: sqlite3.Row) -> bool:
    raw = task["depends_on"]
    if not raw:
        return True
    try:
        codes = json.loads(raw)
    except (ValueError, TypeError):
        return False
    if not isinstance(codes, list) or not all(isinstance(c, str) for c in codes):
        return False
    for code in codes:
        row = conn.execute("SELECT status FROM tasks WHERE scope = ? AND project_id IS ? AND code = ?",
                           (task["scope"], task["project_id"], code)).fetchone()
        if row is None or row["status"] != "feita":
            return False
    return True


def _guard(task_id: int, now: datetime):
    """Guarda executada dentro da transação do INSERT: sem job de despacho aberto ou recente da tarefa."""
    cutoff = iso(now - RETRY_WINDOW)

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


def _log_pause(conn: sqlite3.Connection, agent: str, now: datetime) -> None:
    body = f"cron pulou {agent}: os últimos {FAIL_STREAK} jobs do agente falharam; despache à mão para retomar"
    recent = conn.execute("SELECT 1 FROM events WHERE body = ? AND julianday(ts) > julianday(?) LIMIT 1",
                          (body, iso(now - PAUSE_EVENT_EVERY))).fetchone()
    if recent is None:
        jc.add_event(conn, None, body, "warning")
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


def run_once(max_jobs: int = DEFAULT_MAX_JOBS, now: Optional[datetime] = None) -> dict:
    migrate()
    conn = connect()
    result: dict = {"created": [], "skipped": [], "paused_agents": [], "stopped": None}
    try:
        now = now or jc.utcnow()
        jc.expire_stale(conn, now)
        tasks = conn.execute(
            "SELECT t.*, p.slug AS project_slug FROM tasks t LEFT JOIN projects p ON p.id = t.project_id "
            "WHERE t.status = 'aberta' AND t.assigned_to IS NOT NULL").fetchall()
        for task in sorted(tasks, key=_priority_key):
            if len(result["created"]) >= max_jobs:
                result["stopped"] = "limite de jobs por execução"
                break
            ref = f"{task['project_slug'] or 'servidor'}#{task['code']}"

            def skip(reason: str) -> None:
                result["skipped"].append({"task_id": task["id"], "ref": ref, "reason": reason})

            agent = task["assigned_to"]
            now_task = now
            g, reason = run_grants.vigente(conn, agent, now_task)
            if g is None:
                skip(reason)
                continue
            if _failing(conn, agent):
                if agent not in result["paused_agents"]:
                    result["paused_agents"].append(agent)
                    _log_pause(conn, agent, now_task)
                skip("últimos 3 jobs do agente falharam")
                continue
            if not _deps_done(conn, task):
                skip("dependência não concluída")
                continue
            try:
                _guard(task["id"], now_task)(conn)
            except run_grants.Skipped as exc:
                skip(str(exc))
                continue
            if not g["allow_sensitive"] and run_grants.is_sensitive(task["title"], task["body"], task["project_slug"]):
                skip("tarefa sensível exige o Hil")
                continue
            if g["daily_limit"] is not None and run_grants.used_today(conn, agent, now_task) >= g["daily_limit"]:
                skip("limite diário do agente atingido")
                continue
            tier = _choose_tier(conn, task, now_task)
            try:
                ref, payload, project_id = build_dispatch(conn, task, agent, tier)
                job_id, approval = run_grants.create_dispatch_job(
                    conn, payload=payload, project_id=project_id, task=task, require_grant=True,
                    summary=f"Tarefa {ref} → {agent} (cron)"[:200], requested_by=ACTOR,
                    guard=_guard(task["id"], now_task))
            except run_grants.Skipped as exc:
                skip(str(exc))
                continue
            except HTTPException as exc:
                if exc.status_code == 429:
                    result["stopped"] = "fila de aprovação cheia"
                    break
                skip(f"despacho recusado ({exc.status_code})")
                continue
            except sqlite3.OperationalError as exc:      # banco ocupado por outro processo: tenta na próxima
                skip(f"banco ocupado ({exc})")
                continue
            state = "approved" if approval["approved"] else "requested"
            message = (f"cron: despachada para {agent} ({tier}); job #{job_id} "
                       + (f"aprovado pela permissão #{approval['grant_id']} de {agent}" if approval["approved"]
                          else f"aguarda aprovação ({approval['reason']})"))
            _event(conn, task["id"], ref, ACTOR, "update",
                   {"message": message, "source": "cron", "job_id": job_id, "approved_by": approval["approved_by"],
                    "grant_id": approval["grant_id"], "auto_approval": approval["reason"], "tier": tier})
            conn.commit()
            result["created"].append({"task_id": task["id"], "ref": ref, "agent": agent, "tier": tier,
                                      "job_id": job_id, "state": state, "reason": approval["reason"]})
    finally:
        conn.close()
    return result


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="server.task_cron", description="Cria jobs para tarefas prontas do z-cockpit")
    ap.add_argument("--once", action="store_true", required=True, help="processa e termina")
    ap.add_argument("--max-jobs", type=int, default=DEFAULT_MAX_JOBS, help="máximo de jobs criados por execução")
    args = ap.parse_args(argv)
    if not 1 <= args.max_jobs <= MAX_JOBS_CAP:
        ap.error(f"--max-jobs deve ficar entre 1 e {MAX_JOBS_CAP}")
    print(json.dumps(run_once(args.max_jobs), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
