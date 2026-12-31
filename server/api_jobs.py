"""Jobs: fila, aprovação humana e modelos fixos (tarefa 03).

Nenhum handler aqui executa comando, abre rede ou lê arquivo de projeto. O runner (server/runner.py)
é um processo separado e só executa o que está `approved`.

- POST /api/jobs: produtor com `Authorization: Bearer <token>` (arquivo COCKPIT_PRODUCER_TOKEN_FILE).
- POST /api/jobs também aceita token de agente (zc_) com a ação `criar` no escopo servidor.
- approve/reject: só o humano `hil` autenticado (sessão), nunca agente nem produtor.
- docs_write (gestão dos docs) não é criado nem decidido aqui: só em /api/knowledge/changes (409 nestas rotas).
- deploy e restart_service exigem confirmação dupla: 1º approve devolve 428 com confirm_token
  (uso único, 5 min, guardado só como sha256); o 2º approve manda o token.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from datetime import timedelta
from typing import Any, Callable, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from server import delivery_actions
from server import job_templates as tpl
from server import jobs_core as jc
from server import run_report
from server.collectors import iso
from server.collectors._util import redact
from server.config import producer_token_file
from server.auth import Principal, authorize, require_human_owner, require_principal
from server.auth.agent import authenticate_agent_token, bearer_credential, looks_like_agent_token
from server.deps import ACTOR_RE, get_conn, require_write
from server.taskref import job_task_info, task_url

router = APIRouter(prefix="/api", tags=["jobs"])

MIN_TOKEN_LEN = 16
MAX_BODY = 2_000_000            # acima disso: 413 (o nginx já corta em 16k)
APPROVER = "hil"


# ---------------------------------------------------------------- token de produtor

def _producer_token() -> bytes:
    try:
        with open(producer_token_file(), "rb") as fh:
            raw = fh.read(4096)
    except OSError:
        raw = b""
    token = raw.strip()
    if len(token) < MIN_TOKEN_LEN or not all(0x21 <= b <= 0x7E for b in token):
        raise HTTPException(status_code=503, detail="token de produtor não configurado no servidor")
    return token


def require_job_creator(request: Request, conn: sqlite3.Connection = Depends(get_conn)) -> str:
    """Quem pode criar job: token de agente (com `criar` em servidor) ou o token de produtor.

    Devolve `requested_by`. Token zc_ é sempre tratado como agente (inválido = 401): nunca cai no produtor.
    """
    cred = bearer_credential(request)
    if looks_like_agent_token(cred):
        agent = authenticate_agent_token(conn, cred)
        claimed = request.headers.get("x-actor")
        if claimed is not None and claimed.strip().lower() != agent.id:
            raise HTTPException(status_code=403, detail="X-Actor não confere com o dono do token")
        authorize(conn, agent, "criar", "servidor")
        return f"agent:{agent.id}"
    require_producer(request.headers.get("authorization"))
    who = (request.headers.get("x-actor") or "").strip().lower()
    return "producer:" + who if who and ACTOR_RE.match(who) else "producer"


def require_producer(authorization: Optional[str] = None) -> None:
    expected = _producer_token()            # sem arquivo ou token fraco: falha fechada (503)
    scheme, _, cred = (authorization or "").partition(" ")
    ok = scheme.lower() == "bearer" and hmac.compare_digest(cred.encode("utf-8", "replace"), expected)
    if not ok:
        raise HTTPException(status_code=401, detail="token de produtor ausente ou inválido",
                            headers={"WWW-Authenticate": "Bearer"})


# ---------------------------------------------------------------- saída

def _report_of(conn: sqlite3.Connection, r: sqlite3.Row) -> Optional[dict]:
    try:
        report = json.loads(r["report_json"]) if r["report_json"] else None
    except (ValueError, TypeError):
        return None
    if isinstance(report, dict) and isinstance(report.get("actions"), list):
        out = []
        for raw in report["actions"]:
            if not isinstance(raw, dict):
                continue
            action = dict(raw)
            ok, why = delivery_actions.availability(action)
            action["available"], action["reason"] = ok, why
            jid = action.get("job_id")
            if isinstance(jid, int) and not isinstance(jid, bool):
                job = conn.execute("SELECT state, error, ended_at, exit_code FROM jobs WHERE id = ?", (jid,)).fetchone()
                if job is not None:
                    action["job_state"] = job["state"]
                    action["job_error"] = job["error"]
                    action["job_ended_at"] = job["ended_at"]
                    action["job_exit_code"] = job["exit_code"]
            out.append(action)
        report = {**report, "actions": out}
    return report


def _wait_reason(conn: sqlite3.Connection, r: sqlite3.Row):
    if r["kind"] != "run_agent" or r["state"] not in ("requested", "approved"):
        return None
    from server import runner   # import tardio: o runner importa este módulo de forma indireta

    return runner.wait_reason(conn, r)


def _job_out(conn: sqlite3.Connection, r: sqlite3.Row) -> dict:
    slug = None
    if r["project_id"] is not None:
        p = conn.execute("SELECT slug FROM projects WHERE id = ?", (r["project_id"],)).fetchone()
        slug = p["slug"] if p else None
    expires = None
    if r["state"] == "requested":
        from server.collectors import parse_iso
        t = parse_iso(r["requested_at"])
        expires = iso(t + jc.EXPIRE_AFTER) if t else None
    payload = json.loads(r["payload_json"])
    tref, status = job_task_info(conn, payload, r["summary"]) if r["kind"] == "run_agent" else (None, None)
    return {
        "id": r["id"], "kind": r["kind"], "state": r["state"], "summary": r["summary"],
        "task_ref": tref, "task_status": status, "task_url": task_url(tref) if tref else None,
        "template_id": r["template_id"], "project": slug, "payload": payload,
        "requested_by": r["requested_by"], "requested_at": r["requested_at"], "expires_at": expires,
        "approved_by": r["approved_by"], "approved_at": r["approved_at"], "started_at": r["started_at"],
        "ended_at": r["ended_at"], "not_before": r["not_before"], "exit_code": r["exit_code"], "log_path": r["log_path"], "error": r["error"],
        "needs_double_confirm": r["kind"] in jc.DOUBLE_CONFIRM_KINDS,
        "report": _report_of(conn, r),
        "previous_summarized": r["kind"] == "run_agent" and run_report.previous_summarized(payload.get("prompt")),
        "wait_reason": _wait_reason(conn, r),
    }


async def _json_body(request: Request, limit: int = MAX_BODY) -> Any:
    raw = await request.body()
    if len(raw) > limit:
        raise HTTPException(status_code=413, detail="corpo grande demais")
    try:
        return json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="JSON inválido") from None


def _insert_job(conn: sqlite3.Connection, *, kind: str, payload: dict, project_id: Optional[int],
                summary: str, requested_by: str, template_id: Optional[str],
                decide: Optional[Callable[[sqlite3.Connection, Any], Optional[dict]]] = None,
                routine_run_id: Optional[int] = None, not_before: Optional[str] = None) -> int:
    """Grava o job `requested` numa transação BEGIN IMMEDIATE.

    `decide(conn, now)` roda DENTRO da mesma transação (permissão de execução, tarefa 40): devolve None
    (o job espera o Hil) ou {"approved_by": str, "event": str} (o job nasce `approved`). Ler a permissão,
    contar o uso do dia e inserir ficam atômicos.
    """
    now = jc.utcnow()
    conn.execute("BEGIN IMMEDIATE")
    try:
        approval = decide(conn, now) if decide is not None else None
        if approval is None:
            pending = conn.execute("SELECT COUNT(*) FROM jobs WHERE state = 'requested'").fetchone()[0]
            if pending >= jc.MAX_PENDING:
                conn.rollback()
                raise HTTPException(status_code=429, detail="fila de aprovação cheia")
        payload_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        if approval is None:
            cur = conn.execute(
                "INSERT INTO jobs (project_id, kind, template_id, summary, payload_json, state, requested_by, "
                "requested_at, routine_run_id) VALUES (?, ?, ?, ?, ?, 'requested', ?, ?, ?)",
                (project_id, kind, template_id, summary, payload_json, requested_by, iso(now), routine_run_id))
            jc.add_event(conn, project_id, f"job #{cur.lastrowid} {kind} pedido por {requested_by} (aguarda aprovação)")
        else:
            cur = conn.execute(
                "INSERT INTO jobs (project_id, kind, template_id, summary, payload_json, state, requested_by, "
                "requested_at, approved_by, approved_at, routine_run_id) VALUES (?, ?, ?, ?, ?, 'approved', ?, ?, ?, ?, ?)",
                (project_id, kind, template_id, summary, payload_json, requested_by, iso(now),
                 approval["approved_by"], iso(now), routine_run_id))
            jc.add_event(conn, project_id, f"job #{cur.lastrowid} {kind} pedido por {requested_by}; "
                         + approval["event"])
        if not_before is not None:
            conn.execute("UPDATE jobs SET not_before = ? WHERE id = ?", (not_before, cur.lastrowid))
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return cur.lastrowid


# ---------------------------------------------------------------- criação

class JobIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    kind: Literal["run_agent", "deploy", "restart_service", "backup"]
    payload: dict[str, Any]
    summary: Optional[str] = Field(default=None, max_length=200)


def _422(errors: list[dict]) -> HTTPException:
    return HTTPException(status_code=422, detail=errors)


@router.post("/jobs", status_code=201, dependencies=[Depends(require_write)],
             summary="Produtor (token) ou agente com 'criar' em servidor cria um job (fica requested até a aprovação)")
async def create_job(request: Request, requested_by: str = Depends(require_job_creator),
                     conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    body = await _json_body(request)
    try:
        job_in = JobIn.model_validate(body)
    except ValidationError as exc:
        raise _422(jc._clean_errors(exc)) from None
    try:
        payload, project_id = jc.validate_payload(job_in.kind, job_in.payload, conn)
    except jc.PayloadError as exc:
        raise _422(exc.errors) from None
    target = payload.get("target") or payload.get("agent")
    summary = redact(job_in.summary or f"{job_in.kind}: {target}")[:200]
    job_id = _insert_job(conn, kind=job_in.kind, payload=payload, project_id=project_id, summary=summary,
                         requested_by=requested_by, template_id=None)
    return _job_out(conn, conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())


@router.get("/job-templates", summary="Modelos fixos de job (definidos no servidor)")
def job_templates() -> dict:
    targets = jc.load_targets()
    return {"templates": [tpl.describe(t, targets) for t in tpl.TEMPLATES]}


@router.post("/jobs/from-template", status_code=201, dependencies=[Depends(require_write)],
             summary="Cria job a partir de um modelo fixo (corpo: só template_id)")
async def create_from_template(request: Request, principal: Principal = Depends(require_principal),
                               conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    authorize(conn, principal, "criar", "servidor")
    body = await _json_body(request, limit=16_384)
    if not isinstance(body, dict) or set(body) != {"template_id"} or not isinstance(body["template_id"], str):
        raise HTTPException(status_code=400, detail="o corpo aceita somente {\"template_id\": \"...\"}")
    t = tpl.BY_ID.get(body["template_id"])
    if t is None:
        raise HTTPException(status_code=404, detail="modelo desconhecido")
    who = principal.id
    try:
        payload, project_id = jc.validate_payload(t.kind, t.payload_dict(conn), conn)
    except jc.PayloadError as exc:
        raise HTTPException(status_code=422, detail={"msg": "modelo indisponível neste servidor",
                                                     "errors": exc.errors}) from None
    job_id = _insert_job(conn, kind=t.kind, payload=payload, project_id=project_id, summary=t.title,
                         requested_by=who, template_id=t.id)
    return _job_out(conn, conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())


# ---------------------------------------------------------------- leitura

@router.get("/jobs", summary="Listar jobs (expira os vencidos antes de ler)")
def list_jobs(state: Optional[Literal["requested", "approved", "rejected", "running", "done", "failed", "expired"]] = None,
              limit: int = 100, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    jc.expire_stale(conn)
    limit = max(1, min(limit, 500))
    sql, args = "SELECT * FROM jobs", []
    if state:
        sql += " WHERE state = ?"
        args.append(state)
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
    return {"sampled_at": iso(jc.utcnow()), "jobs": [_job_out(conn, r) for r in rows]}


@router.get("/jobs/{job_id}", summary="Ler um job")
def get_job(job_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    jc.expire_stale(conn)
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="job não encontrado")
    return _job_out(conn, row)


# ---------------------------------------------------------------- ação proposta no relatório

@router.post("/jobs/{job_id}/actions/{action_id}", status_code=201, dependencies=[Depends(require_write)],
             summary="Cria o job da ação fixa proposta no relatório (humano hil; revisar alvo, commit e efeito)")
def create_job_action(job_id: int, action_id: str, owner: Principal = Depends(require_human_owner),
                      conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    """Cria `requested` a partir de `report.actions` da execução de origem. Nada vem do cliente além do id da ação.

    A ação é revalidada contra a definição fixa do servidor e a allowlist atual; o commit é o aprovado no
    relatório. Aprovar é o fluxo normal (`/approve`, confirmação dupla em deploy/restart_service).
    Evita duplicata: se a ação já aponta para um job `requested/approved/running/done`, responde 409.
    """
    actor = owner.id
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="job não encontrado")
        if row["kind"] != "run_agent" or not row["report_json"]:
            raise HTTPException(status_code=404, detail="esta execução não tem relatório de agente")
        try:
            report = json.loads(row["report_json"])
        except (ValueError, TypeError):
            report = None
        actions = report.get("actions") if isinstance(report, dict) else None
        if not isinstance(actions, list):
            raise HTTPException(status_code=404, detail="ação não encontrada neste relatório")
        action = next((a for a in actions if isinstance(a, dict) and a.get("id") == action_id), None)
        if action is None:
            raise HTTPException(status_code=404, detail="ação não encontrada neste relatório")
        spec, why = delivery_actions.action_payload(action)
        if spec is None:
            raise HTTPException(status_code=422, detail=why)
        try:
            payload, project_id = jc.validate_payload(spec["kind"], spec["payload"], conn)
        except jc.PayloadError as exc:
            raise HTTPException(status_code=422, detail=exc.errors) from None
        previous = action.get("job_id")
        if isinstance(previous, int) and not isinstance(previous, bool):
            prev = conn.execute("SELECT state FROM jobs WHERE id = ?", (previous,)).fetchone()
            if prev is not None and prev["state"] in ("requested", "approved", "running", "done"):
                raise HTTPException(status_code=409, detail=f"ação já pedida: job #{previous} está '{prev['state']}'")
        pending = conn.execute("SELECT COUNT(*) FROM jobs WHERE state = 'requested'").fetchone()[0]
        if pending >= jc.MAX_PENDING:
            raise HTTPException(status_code=429, detail="fila de aprovação cheia")
        now = jc.utcnow()
        commit = action.get("commit") or ""
        label = action.get("label") or action_id
        summary = redact(f"{label}: commit {commit[:7]} (execução #{job_id})" if commit else f"{label} (execução #{job_id})")[:200]
        payload_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        cur = conn.execute(
            "INSERT INTO jobs (project_id, kind, template_id, summary, payload_json, state, requested_by, requested_at) "
            "VALUES (?, ?, NULL, ?, ?, 'requested', ?, ?)",
            (project_id if project_id is not None else row["project_id"], spec["kind"], summary, payload_json,
             actor, iso(now)))
        new_id = cur.lastrowid
        action["job_id"] = new_id
        conn.execute("UPDATE jobs SET report_json = ? WHERE id = ?",
                     (json.dumps(report, ensure_ascii=False), job_id))
        jc.add_event(conn, row["project_id"],
                     f"job #{new_id} {spec['kind']} criado pela ação '{action_id}' do relatório da execução #{job_id} ({summary})")
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return _job_out(conn, conn.execute("SELECT * FROM jobs WHERE id = ?", (new_id,)).fetchone())


# ---------------------------------------------------------------- aprovação

class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    confirm_token: Optional[str] = Field(default=None, max_length=200)


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()


async def _decision_body(request: Request) -> DecisionIn:
    raw = await request.body()
    if not raw.strip():
        return DecisionIn()
    if len(raw) > 4096:
        raise HTTPException(status_code=413, detail="corpo grande demais")
    try:
        data = json.loads(raw)
        return DecisionIn.model_validate(data)
    except ValueError as exc:
        if isinstance(exc, ValidationError):
            raise _422(jc._clean_errors(exc)) from None
        raise HTTPException(status_code=400, detail="JSON inválido") from None


def _load_requested(conn: sqlite3.Connection, job_id: int) -> sqlite3.Row:
    jc.expire_stale(conn)
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="job não encontrado")
    if row["kind"] in jc.KNOWLEDGE_ONLY_KINDS:
        raise HTTPException(status_code=409, detail="docs_write é decidido só pela gestão de docs: "
                                                    "POST /api/knowledge/changes/{id}/approve|reject (sessão local)")
    if row["state"] != "requested":
        raise HTTPException(status_code=409, detail=f"job está '{row['state']}', não 'requested'")
    return row


def _may_decide(conn: sqlite3.Connection, principal: Principal, job_id: int) -> str:
    """Quem decide o job: o Hil, qualquer um; agente com `editar` no escopo, só a execução de agente (`run_agent`)."""
    if principal.kind == "agent":
        row = conn.execute("SELECT kind, project_id FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is not None and row["kind"] == "run_agent":
            authorize(conn, principal, "editar", "servidor" if row["project_id"] is None else "projetos", row["project_id"])
            return principal.id
    return require_human_owner(principal).id


@router.post("/jobs/{job_id}/approve", dependencies=[Depends(require_write)],
             summary="Aprova (deploy e restart_service: dois passos com confirm_token)")
async def approve(job_id: int, request: Request, principal: Principal = Depends(require_principal),
                  conn: sqlite3.Connection = Depends(get_conn)):
    actor = _may_decide(conn, principal, job_id)
    body = await _decision_body(request)
    row = _load_requested(conn, job_id)
    now = jc.utcnow()
    cutoff = iso(now - jc.EXPIRE_AFTER)

    if row["kind"] in jc.DOUBLE_CONFIRM_KINDS:
        token = body.confirm_token
        if not token:
            new = secrets.token_urlsafe(24)
            expires = iso(now + jc.CONFIRM_TTL)
            cur = conn.execute(
                "UPDATE jobs SET confirm_hash = ?, confirm_expires_at = ? "
                "WHERE id = ? AND state = 'requested' AND julianday(requested_at) > julianday(?)",
                (_sha(new), expires, job_id, cutoff))
            conn.commit()
            if cur.rowcount != 1:
                raise HTTPException(status_code=409, detail="job não está mais 'requested'")
            return JSONResponse(status_code=428, content={
                "detail": "confirmação dupla: repita o approve com este confirm_token (uso único)",
                "confirm_token": new, "expires_at": expires})
        stored = row["confirm_hash"] or ""
        if not stored or not hmac.compare_digest(_sha(token).encode(), stored.encode()) \
                or (row["confirm_expires_at"] or "") < iso(now):
            raise HTTPException(status_code=403, detail="confirm_token inválido, já usado ou vencido; "
                                                        "repita o approve sem token para receber outro")
        cur = conn.execute(
            "UPDATE jobs SET state = 'approved', approved_by = ?, approved_at = ?, confirm_hash = NULL, "
            "confirm_expires_at = NULL WHERE id = ? AND state = 'requested' AND confirm_hash = ? "
            "AND julianday(requested_at) > julianday(?)",
            (actor, iso(now), job_id, stored, cutoff))
    else:
        cur = conn.execute(
            "UPDATE jobs SET state = 'approved', approved_by = ?, approved_at = ? "
            "WHERE id = ? AND state = 'requested' AND julianday(requested_at) > julianday(?)",
            (actor, iso(now), job_id, cutoff))
    if cur.rowcount != 1:
        conn.rollback()
        raise HTTPException(status_code=409, detail="job não está mais 'requested' (já decidido ou expirado)")
    jc.add_event(conn, row["project_id"], f"job #{job_id} {row['kind']} aprovado por {actor}")
    conn.commit()
    return _job_out(conn, conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())


@router.post("/jobs/{job_id}/reject", dependencies=[Depends(require_write)],
             summary="Rejeita um job requested, ou cancela um agendado que ainda não começou")
async def reject(job_id: int, request: Request, principal: Principal = Depends(require_principal),
                 conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    actor = _may_decide(conn, principal, job_id)
    await _decision_body(request)
    now = iso(jc.utcnow())
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    scheduled = row is not None and row["state"] == "approved" and (row["not_before"] or "") > now
    if not scheduled:
        row = _load_requested(conn, job_id)
    cur = conn.execute(
        "UPDATE jobs SET state = 'rejected', approved_by = ?, approved_at = ?, ended_at = ?, confirm_hash = NULL, "
        "confirm_expires_at = NULL WHERE id = ? AND state = ?",
        (actor, now, now, job_id, "approved" if scheduled else "requested"))
    if cur.rowcount != 1:
        conn.rollback()
        raise HTTPException(status_code=409, detail="job não está mais aguardando")
    jc.add_event(conn, row["project_id"], f"job #{job_id} {row['kind']} {'cancelado' if scheduled else 'rejeitado'} por {actor}")
    jc.release_task(conn, row["payload_json"])
    conn.commit()
    return _job_out(conn, conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())
