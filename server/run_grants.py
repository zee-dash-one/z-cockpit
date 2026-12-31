"""Permissão de execução por agente (tarefa 40): avaliação e revogação. Nada aqui executa comando.

Com permissão vigente do agente, o job de despacho nasce `approved` (approved_by = "permissão:<agente>").
Fora dela, nasce `requested` e espera o Hil. Regras (falha fechada; qualquer dúvida = espera o Hil):

- vigente: linha ativa (revoked_at NULL), auto_run = 1, expires_at NULL ou no futuro, e o agente não
  está revogado na tabela `agents` (quando tem linha lá);
- tiers NULL = qualquer; senão o tier do job precisa estar na lista;
- repos NULL = qualquer projeto sob COCKPIT_REPOS_BASE; senão o slug precisa estar na lista. Tarefa de
  servidor (sem repositório) só é coberta com repos NULL;
- a pasta `<base>/<slug>` precisa existir e ficar dentro da base agora (o runner revalida ao executar);
- tarefa sensível (segurança, deploy, cofre, segredos) só com allow_sensitive = 1;
- daily_limit NULL = sem limite; senão conta os jobs pré-aprovados do agente no dia UTC, na mesma
  transação BEGIN IMMEDIATE do INSERT (dois criadores ao mesmo tempo não passam do limite).

A permissão é relida a cada criação: revogar vale no pedido seguinte. Revogar também rejeita os jobs
pré-aprovados que ainda não começaram.
"""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from datetime import datetime
from typing import Any, Callable, Optional

from server import executors
from server import jobs_core as jc
from server.agent_wrapper import CwdError, resolve_cwd
from server.collectors import iso, parse_iso

APPROVER_PREFIX = "permissão:"

# Palavras (sem acento, minúsculas) que marcam a tarefa como sensível. Busca por trecho, de propósito
# ampla: na dúvida o job espera o Hil.
SENSITIVE_WORDS = ("seguranca", "security", "deploy", "cofre", "vault", "segredo", "secret", "senha",
                   "password", "token", "credencia", "credential", "systemd", "sudoers", "nginx")


def approver(agent: str) -> str:
    return APPROVER_PREFIX + agent


def _plain(text: Optional[str]) -> str:
    norm = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in norm if not unicodedata.combining(c)).lower()


def is_sensitive(*texts: Optional[str]) -> bool:
    blob = " ".join(_plain(t) for t in texts)
    return any(w in blob for w in SENSITIVE_WORDS)


def _loads(raw: Optional[str]) -> Optional[list]:
    if raw is None:
        return None
    try:
        value = json.loads(raw)
    except (ValueError, TypeError):
        return []          # lixo no banco: lista vazia = nada coberto (falha fechada)
    return value if isinstance(value, list) else []


def grant_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"], "agent": row["agent"], "auto_run": bool(row["auto_run"]),
        "tiers": _loads(row["tiers_json"]), "repos": _loads(row["repos_json"]),
        "daily_limit": row["daily_limit"], "expires_at": row["expires_at"],
        "allow_sensitive": bool(row["allow_sensitive"]), "granted_by": row["granted_by"],
        "granted_at": row["granted_at"], "revoked_at": row["revoked_at"], "revoked_by": row["revoked_by"],
    }


def describe(g: dict) -> str:
    """Resumo curto da permissão para eventos de auditoria."""
    def lst(v):
        return "qualquer" if v is None else ",".join(map(str, v))
    return (f"permissão #{g['id']} de {g['agent']}: auto_run={'sim' if g['auto_run'] else 'não'}, "
            f"tiers={lst(g['tiers'])}, repos={lst(g['repos'])}, "
            f"limite/dia={'sem limite' if g['daily_limit'] is None else g['daily_limit']}, "
            f"validade={g['expires_at'] or 'até revogar'}, sensíveis={'sim' if g['allow_sensitive'] else 'não'}")


def active_row(conn: sqlite3.Connection, agent: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM agent_run_grants WHERE agent = ? AND revoked_at IS NULL "
                        "ORDER BY id DESC LIMIT 1", (agent,)).fetchone()


def used_today(conn: sqlite3.Connection, agent: str, now: datetime) -> int:
    """Jobs pré-aprovados do agente desde 00:00 UTC (por agente, não por linha: trocar a permissão não zera)."""
    day_start = iso(now.replace(hour=0, minute=0, second=0, microsecond=0))
    return conn.execute("SELECT COUNT(*) FROM jobs WHERE approved_by = ? AND approved_at >= ?",
                        (approver(agent), day_start)).fetchone()[0]


class Skipped(Exception):
    """O criador (cron) desistiu dentro da transação: nada é gravado."""


class NoGrant(Skipped):
    """Sem permissão vigente: o cron aborta em vez de criar job `requested` (só o pedido manual enche a fila)."""


def vigente(conn: sqlite3.Connection, agent: str, now: datetime) -> tuple[Optional[dict], str]:
    """(permissão, motivo). Permissão None = o agente não tem permissão vigente agora."""
    if agent not in jc.AGENTS:
        return None, "agente fora da lista de execução"
    row = active_row(conn, agent)
    if row is None:
        return None, "sem permissão vigente"
    g = grant_dict(row)
    if not g["auto_run"]:
        return None, "permissão sem execução automática"
    if g["expires_at"] is not None:
        exp = parse_iso(g["expires_at"])
        if exp is None or exp <= now:
            return None, "permissão vencida"
    a = conn.execute("SELECT revoked_at FROM agents WHERE slug = ?", (agent,)).fetchone()
    if a is not None and a["revoked_at"]:
        return None, "agente revogado"
    return g, "vigente"


def evaluate(conn: sqlite3.Connection, *, agent: str, tier: str, project_slug: Optional[str],
             task: Any, now: datetime) -> tuple[Optional[dict], str]:
    """(permissão usada, motivo). Permissão None = o job espera o Hil; o motivo diz por quê."""
    g, reason = vigente(conn, agent, now)
    if g is None:
        return None, reason
    if g["tiers"] is not None:
        allowed = {executors.normalize_tier(t) for t in g["tiers"]}
        if executors.normalize_tier(tier) not in allowed:
            return None, f"tier {tier} fora da permissão"
    if project_slug is None:
        if g["repos"] is not None:
            return None, "tarefa de servidor só é coberta com repos livre"
    else:
        if g["repos"] is not None and project_slug not in g["repos"]:
            return None, f"repositório {project_slug} fora da permissão"
        try:
            resolve_cwd(project_slug)
        except CwdError:
            return None, "pasta do projeto inválida ou fora de COCKPIT_REPOS_BASE"
    if not g["allow_sensitive"] and is_sensitive(task["title"], task["body"], project_slug):
        return None, "tarefa sensível (segurança, deploy, cofre ou segredo) exige o Hil"
    if g["daily_limit"] is not None:
        used = used_today(conn, agent, now)
        if used >= g["daily_limit"]:
            return None, f"limite diário atingido ({used}/{g['daily_limit']})"
    return g, "dentro da permissão"


def create_dispatch_job(conn: sqlite3.Connection, *, payload: dict, project_id: Optional[int], task: Any,
                        summary: str, requested_by: str, require_grant: bool = False,
                        force_requested: bool = False, routine_run_id: Optional[int] = None,
                        guard: Optional[Callable[[sqlite3.Connection], None]] = None,
                        not_before: Optional[str] = None, approve_as: Optional[str] = None) -> tuple[int, dict]:
    """Cria o job `run_agent` do despacho, avaliando a permissão na mesma transação. (job_id, aprovação).

    `require_grant` (rotina): sem permissão vigente nada é criado (levanta NoGrant, transação desfeita);
    com permissão vigente mas fora do escopo (tier, repositório) o job nasce `requested`. `force_requested`
    (regra `aprovacao: sempre_humana` ou `sensivel: pedir_aprovacao`): o job nasce `requested` mesmo dentro
    da permissão, mas a exigência de permissão vigente continua. `guard(conn)` roda na mesma transação antes
    de decidir e pode levantar Skipped. `approve_as` (despacho feito por agente autorizado na tarefa): sem permissão
    de execução que cubra o pedido, o job nasce aprovado em nome de quem despachou, sem esperar o Hil."""
    from server.api_jobs import _insert_job

    info: dict = {"approved": False, "approved_by": None, "grant_id": None, "reason": ""}

    def decide(c: sqlite3.Connection, now: datetime) -> Optional[dict]:
        if guard is not None:
            guard(c)            # dentro da transação: levanta Skipped para não gravar nada (ex.: job duplicado)
        g, reason = evaluate(c, agent=payload["agent"], tier=payload["tier"],
                             project_slug=payload.get("cwd_project"), task=task, now=now)
        info["reason"] = reason
        if g is None:
            if require_grant and vigente(c, payload["agent"], now)[0] is None:
                raise NoGrant(reason)      # revogada/vencida entre a seleção e a criação: não cria nada
            if approve_as is not None:
                info.update(approved=True, approved_by=approve_as, reason=f"despachado por {approve_as}")
                return {"approved_by": approve_as, "event": f"aprovado no despacho por {approve_as}"}
            return None
        if force_requested:
            info["reason"] = "regra da rotina: aprovação humana"
            return None
        info.update(approved=True, approved_by=approver(g["agent"]), grant_id=g["id"])
        usage = "" if g["daily_limit"] is None else f" (uso do dia: {used_today(c, g['agent'], now) + 1}/{g['daily_limit']})"
        return {"approved_by": approver(g["agent"]), "event": "aprovado pela " + describe(g) + usage}

    job_id = _insert_job(conn, kind="run_agent", payload=payload, project_id=project_id, summary=summary,
                         requested_by=requested_by, template_id=None, decide=decide,
                         routine_run_id=routine_run_id, not_before=not_before)
    return job_id, info


def revoke(conn: sqlite3.Connection, agent: str, actor: str, now: datetime) -> tuple[int, int]:
    """Revoga a permissão ativa e rejeita os jobs pré-aprovados que ainda não começaram. Não faz commit.

    Devolve (permissões revogadas, jobs rejeitados).
    """
    n = conn.execute("UPDATE agent_run_grants SET revoked_at = ?, revoked_by = ? WHERE agent = ? AND revoked_at IS NULL",
                     (iso(now), actor, agent)).rowcount
    rows = conn.execute("SELECT id, project_id, payload_json FROM jobs WHERE state = 'approved' AND approved_by = ?",
                        (approver(agent),)).fetchall()
    rejected = 0
    for r in rows:
        cur = conn.execute("UPDATE jobs SET state = 'rejected', ended_at = ?, "
                           "error = 'permissão de execução revogada antes de rodar' WHERE id = ? AND state = 'approved'",
                           (iso(now), r["id"]))
        if cur.rowcount == 1:
            jc.add_event(conn, r["project_id"],
                         f"job #{r['id']} rejeitado: permissão de execução de {agent} revogada por {actor}", "warning")
            jc.release_task(conn, r["payload_json"], now)
            rejected += 1
    return n, rejected
