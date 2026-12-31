"""Rotas das rotinas, regras de execução e eventos (plano 09, fase 1). Regras em server/routines.py e server/gate.py.

Leitura (segue COCKPIT_AUTH_READS, como as outras leituras; agentes leem):
- GET /api/routines · /api/routines/{id} · /api/routines/{id}/runs · /api/routines/runs
- GET /api/routines/catalog · /api/routines/settings · /api/gate-rules · /api/pipeline-events

Escrita do humano `hil` com sessão `local` própria e, desde 30/12/2026 (decisão do Hil), do agente com token e a ação
`editar` no servidor. Outro humano 403, sem sessão 401, modo stub e sessão emprestada 403. Corpo estrito, até 16 KB, 422 em português por campo.
- POST /api/routines · PATCH /api/routines/{id} · DELETE /api/routines/{id}
- POST /api/routines/{id}/pause|resume|run-now
- PUT /api/gate-rules · DELETE /api/gate-rules/{id}
- PUT /api/routines/settings

Os eventos são gerados pelas operações, sem rota de edição. O disparo manual entra na fila do tick, que cria os jobs.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from server import gate, jobs_core, routines
from server.auth import settings as auth_settings
from server.api_run_grants import local_owner_dependency
from server.auth import Principal, authorize, require_principal
from server.deps import get_conn, require_write
from server.script_catalog import ScriptCatalog

MAX_PROPOSALS = 5        # propostas de rotina esperando o hil, por autor
router = APIRouter(prefix="/api", tags=["rotinas"])

BODY_MAX = 16_384
_hil_session = local_owner_dependency("rotinas e regras")


def require_editor(request: Request, principal: Principal = Depends(require_principal),
                   conn: sqlite3.Connection = Depends(get_conn)) -> Principal:
    """O hil com sessão local própria ou um agente com token e a ação `editar` no servidor. O autor fica nos eventos."""
    if principal.kind != "agent":
        return _hil_session(request, principal, conn)
    if auth_settings.mode() != "local":
        raise HTTPException(status_code=403, detail="rotinas e regras exige autenticação local "
                                                    "(o modo stub não é autenticação)")
    authorize(conn, principal, "editar", "servidor")
    return principal




async def _body(request: Request) -> Any:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > BODY_MAX:
        raise HTTPException(status_code=413, detail="corpo grande demais (máximo 16 KB)")
    raw = await request.body()
    if len(raw) > BODY_MAX:
        raise HTTPException(status_code=413, detail="corpo grande demais (máximo 16 KB)")
    if not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except (ValueError, RecursionError, UnicodeDecodeError):
        raise HTTPException(status_code=422, detail=[{"field": "(corpo)", "message": "JSON inválido"}]) from None


def _http(exc: Exception) -> HTTPException:
    status = getattr(exc, "status", 422)
    return HTTPException(status_code=status, detail=getattr(exc, "errors", [{"field": "(corpo)", "message": str(exc)}]))


def _routine_out(conn: sqlite3.Connection, row: sqlite3.Row, catalog: Optional[ScriptCatalog] = None) -> dict:
    out = routines.routine_dict(row)
    if catalog is not None:
        scripts, gaps = catalog.routine_scripts(out)
        out["scripts"] = [{"name": s["name"], "path": s["path"], "gaps": s["gaps"]} for s in scripts]
        out["script_gaps"] = gaps
    out["rules"] = [gate.rule_dict(r) for r in conn.execute(
        "SELECT * FROM gate_rules WHERE routine_id = ? ORDER BY kind", (row["id"],))]
    last = conn.execute("SELECT state, COALESCE(ended_at, started_at, created_at) at FROM routine_runs "
                        "WHERE routine_id = ? ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
    out["last_run_at"] = last["at"] if last else None
    out["last_state"] = last["state"] if last else None
    out["used_today"] = gate.used_today(conn, row["id"], gate.local_day(jobs_core.utcnow(), row["timezone"]))
    return out


def _routine_or_404(conn: sqlite3.Connection, rid: int) -> sqlite3.Row:
    row = routines.get_routine(conn, rid)
    if row is None:
        raise HTTPException(status_code=404, detail="rotina não encontrada")
    return row


def _run_dict(row: sqlite3.Row) -> dict:
    try:
        result = json.loads(row["result_json"]) if row["result_json"] else None
    except (ValueError, TypeError):
        result = None
    keys = ("id", "routine_id", "scheduled_for", "attempt", "state", "decision", "reason", "failure_kind", "job_id",
            "not_before", "local_day", "counted", "created_at", "started_at", "ended_at")
    return {**{k: row[k] for k in keys}, "counted": bool(row["counted"]), "result": result}


def _limit(value: int, cap: int = 500) -> int:
    return max(1, min(int(value), cap))


# ---------------------------------------------------------------- leitura

@router.get("/routines/catalog", summary="Vocabulário fechado: ações, gatilhos e tipos de regra")
def catalog() -> dict:
    return {
        "actions": {k: v.public() for k, v in routines.ACTIONS.items()},
        "triggers": {"cron": "5 campos (minuto hora dia mês dia-da-semana), no fuso da rotina",
                     "intervalo": f"minutos, de 1 a {routines.INTERVAL_MAX_MIN}",
                     "evento": "modelado, ainda não implementado (" + ", ".join(routines.EVENT_TRIGGERS) + ")"},
        "rules": {k: {"description": gate.DESCRIPTIONS[k], "params_schema": m.model_json_schema()}
                  for k, m in gate.MODELS.items()},
        "event_kinds": list(routines.EVENT_KINDS),
        "owners": list(routines.OWNERS),
    }


@router.get("/routines/settings", summary="Padrões globais das rotinas (concorrência, timeout, tentativas)")
def get_settings(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return routines.get_settings(conn)


@router.get("/routines/runs", summary="Disparos recentes (todas as rotinas)")
def list_all_runs(routine_id: Optional[int] = None, state: Optional[str] = None, limit: int = 100,
                  conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    sql, args = "SELECT * FROM routine_runs WHERE 1=1", []
    if routine_id is not None:
        sql += " AND routine_id = ?"
        args.append(routine_id)
    if state:
        sql += " AND state = ?"
        args.append(state[:20])
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, _limit(limit))).fetchall()
    return {"runs": [_run_dict(r) for r in rows]}


@router.get("/routines/status", summary="Relógio e concorrência: último tick, idade, jobs rodando e limites")
def routines_status(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    from server import alerts

    st = alerts.tick_status(conn)
    agent_max, script_max = routines.concurrency_limits(conn)
    running = {r["k"]: r["n"] for r in conn.execute(
        "SELECT CASE WHEN kind = 'run_agent' THEN 'agent' ELSE 'script' END k, COUNT(*) n FROM jobs "
        "WHERE state = 'running' GROUP BY k")}
    return {"last_tick_at": st["last_tick_at"], "tick_age_s": st["tick_age_s"], "stalled": st["stalled"],
            "stall_after_min": st["stall_after_min"],
            "running_agent_jobs": running.get("agent", 0), "running_script_jobs": running.get("script", 0),
            "limits": {"max_agent_jobs": agent_max, "max_script_jobs": script_max}}


@router.get("/routines/pipeline-events", summary="Eventos da automação (mesmo que /api/pipeline-events)")
def list_routine_events(routine_id: Optional[int] = None, kind: Optional[str] = None, agent: Optional[str] = None,
                        job_id: Optional[int] = None, severity: Optional[str] = None, since_id: Optional[int] = None,
                        before_id: Optional[int] = None, limit: int = 100,
                        conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return list_events(routine_id=routine_id, kind=kind, agent=agent, job_id=job_id, severity=severity,
                       since_id=since_id, before_id=before_id, limit=limit, conn=conn)


@router.get("/routines", summary="Listar rotinas (com regras próprias, próximo disparo, último disparo e uso do dia)")
def list_routines(owner: Optional[str] = None, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    sql, args = "SELECT * FROM routines WHERE deleted_at IS NULL", []
    if owner:
        sql += " AND owner = ?"
        args.append(owner[:40])
    rows = conn.execute(sql + " ORDER BY name", args).fetchall()
    catalog = ScriptCatalog(jobs_core.load_targets())
    return {"routines": [_routine_out(conn, r, catalog) for r in rows]}


@router.get("/routines/{rid}", summary="Ler uma rotina")
def get_routine(rid: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return _routine_out(conn, _routine_or_404(conn, rid), ScriptCatalog(jobs_core.load_targets()))


@router.get("/routines/{rid}/runs", summary="Histórico de disparos e tentativas da rotina")
def list_runs(rid: int, limit: int = 50, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    _routine_or_404(conn, rid)
    rows = conn.execute("SELECT * FROM routine_runs WHERE routine_id = ? ORDER BY id DESC LIMIT ?",
                        (rid, _limit(limit))).fetchall()
    return {"runs": [_run_dict(r) for r in rows]}


@router.get("/gate-rules", summary="Regras de execução (routine_id ausente = todas; scope=global = só as globais)")
def list_rules(routine_id: Optional[int] = None, scope: Optional[str] = None,
               conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    if scope == "global":
        rows = conn.execute("SELECT * FROM gate_rules WHERE routine_id IS NULL ORDER BY kind").fetchall()
    elif routine_id is not None:
        rows = conn.execute("SELECT * FROM gate_rules WHERE routine_id = ? ORDER BY kind", (routine_id,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM gate_rules ORDER BY routine_id IS NOT NULL, routine_id, kind").fetchall()
    return {"rules": [gate.rule_dict(r) for r in rows]}


@router.get("/pipeline-events", summary="Eventos da automação (só leitura; o mais novo primeiro)")
def list_events(routine_id: Optional[int] = None, kind: Optional[str] = None, agent: Optional[str] = None,
                job_id: Optional[int] = None, severity: Optional[str] = None, since_id: Optional[int] = None,
                before_id: Optional[int] = None, limit: int = 100,
                conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    sql, args = "SELECT * FROM pipeline_events WHERE 1=1", []
    for col, val in (("routine_id", routine_id), ("job_id", job_id)):
        if val is not None:
            sql += f" AND {col} = ?"
            args.append(val)
    if kind:
        sql += " AND kind = ?"
        args.append(kind[:40])
    if agent:
        sql += " AND agent = ?"
        args.append(agent[:40])
    if severity:
        sql += " AND severity = ?"
        args.append(severity[:20])
    if since_id is not None:
        sql += " AND id > ?"
        args.append(since_id)
    if before_id is not None:
        sql += " AND id < ?"
        args.append(before_id)
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, _limit(limit))).fetchall()
    out = []
    for r in rows:
        try:
            det = json.loads(r["detail_json"]) if r["detail_json"] else None
        except (ValueError, TypeError):
            det = None
        out.append({"id": r["id"], "ts": r["ts"], "kind": r["kind"], "severity": r["severity"],
                    "message": r["message"], "routine_id": r["routine_id"], "run_id": r["run_id"],
                    "job_id": r["job_id"], "agent": r["agent"], "detail": det})
    return {"events": out, "next_before_id": out[-1]["id"] if len(out) == _limit(limit) else None}


# ---------------------------------------------------------------- escrita (hil ou agente com `editar` no servidor)

@router.post("/routines", status_code=201, dependencies=[Depends(require_write)],
             summary="Criar rotina")
async def create_routine(request: Request, editor: Principal = Depends(require_editor),
                         conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    data = await _body(request)
    try:
        rid = routines.create_routine(conn, data, actor=editor.id)
    except routines.RoutineError as exc:
        raise _http(exc) from None
    return _routine_out(conn, _routine_or_404(conn, rid))


@router.post("/routines/propose", status_code=201, dependencies=[Depends(require_write)],
             summary="Agente (ou o hil) propõe uma rotina: ela nasce desligada")
async def propose_routine(request: Request, principal: Principal = Depends(require_principal),
                          conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    data = await _body(request)
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail=[{"field": "(corpo)", "message": "precisa ser um objeto JSON"}])
    waiting = conn.execute("SELECT COUNT(*) FROM routines WHERE deleted_at IS NULL AND enabled = 0 "
                           "AND created_by = ?", (principal.id,)).fetchone()[0]
    if waiting >= MAX_PROPOSALS:
        raise HTTPException(status_code=429, detail="muitas propostas de rotina esperando o hil")
    try:
        rid = routines.create_routine(conn, {**data, "enabled": False}, actor=principal.id)
    except routines.RoutineError as exc:
        raise _http(exc) from None
    routines.emit(conn, "routine.notice", f"rotina proposta por {principal.id}: ligue em Rotinas para valer",
                  severity="aviso", routine_id=rid)
    conn.commit()
    return _routine_out(conn, _routine_or_404(conn, rid))


@router.patch("/routines/{rid}", dependencies=[Depends(require_write)],
              summary="Editar rotina: descrição, gatilho, parâmetros da ação, ligada, tentativas e timeout")
async def update_routine(rid: int, request: Request, editor: Principal = Depends(require_editor),
                         conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    data = await _body(request)
    _routine_or_404(conn, rid)
    try:
        ok = routines.update_routine(conn, rid, data, actor=editor.id)
    except routines.RoutineError as exc:
        raise _http(exc) from None
    if not ok:
        raise HTTPException(status_code=404, detail="rotina não encontrada")
    return _routine_out(conn, _routine_or_404(conn, rid))


@router.post("/routines/{rid}/pause", dependencies=[Depends(require_write)], summary="Pausar rotina")
def pause_routine(rid: int, editor: Principal = Depends(require_editor),
                  conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    if not routines.pause(conn, rid, actor=editor.id):
        raise HTTPException(status_code=404, detail="rotina não encontrada")
    return _routine_out(conn, _routine_or_404(conn, rid))


@router.post("/routines/{rid}/resume", dependencies=[Depends(require_write)],
             summary="Retomar rotina (inclusive a pausada pelo portão por falhas)")
def resume_routine(rid: int, editor: Principal = Depends(require_editor),
                   conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    try:
        ok = routines.resume(conn, rid, actor=editor.id)
    except routines.RoutineError as exc:
        raise _http(exc) from None
    if not ok:
        raise HTTPException(status_code=404, detail="rotina não encontrada")
    return _routine_out(conn, _routine_or_404(conn, rid))


@router.post("/routines/{rid}/run-now", status_code=202, dependencies=[Depends(require_write)],
             summary="Solicitar disparo manual no próximo tick")
async def run_now(rid: int, request: Request, editor: Principal = Depends(require_editor),
                  conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    if await _body(request) != {}:
        raise HTTPException(status_code=422, detail="o disparo manual não recebe parâmetros")
    try:
        row = routines.request_run(conn, rid, actor=editor.id)
    except routines.RoutineError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.errors[0]["message"]) from None
    if row is None:
        raise HTTPException(status_code=404, detail="rotina não encontrada")
    return _run_dict(row)


@router.delete("/routines/{rid}", dependencies=[Depends(require_write)],
               summary="Apagar rotina (o histórico de disparos e eventos fica)")
def delete_routine(rid: int, editor: Principal = Depends(require_editor),
                   conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    if not routines.delete_routine(conn, rid, actor=editor.id):
        raise HTTPException(status_code=404, detail="rotina não encontrada")
    return {"id": rid, "deleted": True}


class RuleIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    routine_id: Optional[int] = Field(ge=1)           # obrigatório e explícito: null = regra global
    kind: str = Field(max_length=40)
    params: dict
    enabled: bool = True


@router.put("/gate-rules", dependencies=[Depends(require_write)],
            summary="Definir regra de execução (cria ou substitui a do mesmo tipo e escopo)")
async def put_rule(request: Request, editor: Principal = Depends(require_editor),
                   conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    data = await _body(request)
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail=[{"field": "(corpo)", "message": "precisa ser um objeto JSON"}])
    try:
        body = RuleIn.model_validate(data)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=gate.errors_pt(exc)) from None
    try:
        rule_id = gate.upsert_rule(conn, body.routine_id, body.kind, body.params, enabled=body.enabled,
                                   actor=editor.id)
    except gate.RuleError as exc:
        raise _http(exc) from None
    return gate.rule_dict(conn.execute("SELECT * FROM gate_rules WHERE id = ?", (rule_id,)).fetchone())


@router.delete("/gate-rules/{rule_id}", dependencies=[Depends(require_write)], summary="Remover regra de execução")
def delete_rule(rule_id: int, editor: Principal = Depends(require_editor),
                conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    if not gate.delete_rule(conn, rule_id, actor=editor.id):
        raise HTTPException(status_code=404, detail="regra não encontrada")
    return {"id": rule_id, "deleted": True}


@router.put("/routines/settings", dependencies=[Depends(require_write)],
            summary="Alterar os padrões globais das rotinas")
async def put_settings(request: Request, editor: Principal = Depends(require_editor),
                       conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    data = await _body(request)
    try:
        return routines.set_settings(conn, data, actor=editor.id)
    except routines.RoutineError as exc:
        raise _http(exc) from None
