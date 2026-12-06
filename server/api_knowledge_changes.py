"""Gestão dos docs (fase 2): validar, propor, aprovar e rejeitar mudanças em `.docs/`. Regras em server/knowledge_ops.py.

- POST /api/knowledge/validate                  -> só valida (qualquer principal autenticado; nada é gravado)
- POST /api/knowledge/changes                   -> propõe (só o hil, sessão local): mudança + job `docs_write` requested
- GET  /api/knowledge/changes[?project=&state=&limit=] · GET /api/knowledge/changes/{id}  -> estado e resultado
- GET  /api/knowledge/changes/{id}/content      -> conteúdo proposto, enquanto aberta (só o hil, sessão local)
- POST /api/knowledge/changes/{id}/approve      -> aprova o job (só o hil, sessão local); revalida antes
- POST /api/knowledge/changes/{id}/reject       -> rejeita (só o hil, sessão local); apaga o conteúdo

Nenhum handler grava arquivo nem executa comando: quem grava é o executor `python -m server.docs_writer` (unidade
z-cockpit-docs-writer), a partir do job aprovado. As leituras nunca devolvem conteúdo (só metadados e sha256).
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from server import jobs_core as jc
from server import knowledge_ops as ko
from server.api_run_grants import local_owner_dependency
from server.auth import Principal, require_principal
from server.collectors import iso
from server.collectors._util import redact
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api/knowledge", tags=["conhecimento"])

require_owner = local_owner_dependency("gestão de docs")
ChangeState = Literal["proposed", "approved", "rejected", "expired", "applied", "failed"]


async def _body(request: Request) -> Any:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > ko.BODY_MAX:
        raise HTTPException(status_code=413, detail="corpo grande demais (máximo 64 KB)")
    raw = await request.body()
    if len(raw) > ko.BODY_MAX:
        raise HTTPException(status_code=413, detail="corpo grande demais (máximo 64 KB)")
    try:
        return json.loads(raw)
    except (ValueError, RecursionError, UnicodeDecodeError):
        raise HTTPException(status_code=422, detail=[{"field": "(corpo)", "message": "JSON inválido"}]) from None


def _project(conn: sqlite3.Connection, slug: str) -> sqlite3.Row:
    row = conn.execute("SELECT id, slug FROM projects WHERE slug = ?", (slug,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="projeto não encontrado")
    return row


def _field(issue: dict) -> str:
    i = issue.get("op")
    if i is None:
        return "ops"
    code = issue["code"]
    if code.startswith("path."):
        return f"ops[{i}].path"
    if code == "conflict.base":
        return f"ops[{i}].base_sha256"
    if code.startswith("delete."):
        return f"ops[{i}]"
    return f"ops[{i}].content"


def _detail(issues: list[dict]) -> list[dict]:
    """Problemas no formato de 422 da casa ({field, message}) com código, caminho e linha do zk."""
    out = []
    for iss in issues[:50]:
        d = {"field": _field(iss), "message": iss["msg"], "code": iss["code"], "path": iss["path"],
             "level": iss["level"]}
        if "line" in iss:
            d["line"] = iss["line"]
        out.append(d)
    return out


def _evaluate(root, ops: list[dict], *, expand: bool) -> ko.Evaluation:
    try:
        return ko.evaluate(root, ops, expand=expand)
    except OSError:
        raise HTTPException(status_code=422, detail=[{"field": "project", "message":
                                                      "repositório ilegível pelo serviço"}]) from None


def _ops_out(meta: list[dict]) -> list[dict]:
    return [{k: m.get(k) for k in ("op", "path", "new_path", "base_sha256", "after_sha256", "bytes", "tokens", "id",
                                   "auto", "reparent_children_to")} for m in meta]


def _change_out(conn: sqlite3.Connection, r: sqlite3.Row) -> dict:
    job = conn.execute("SELECT id, state FROM jobs WHERE id = ?", (r["job_id"],)).fetchone() if r["job_id"] else None
    try:
        meta = json.loads(r["ops_json"])
    except ValueError:
        meta = []
    try:
        warnings = json.loads(r["warnings_json"]) if r["warnings_json"] else []
    except ValueError:
        warnings = []
    return {
        "id": r["id"], "project": r["project_slug"], "state": r["state"], "reason": r["reason"],
        "ops": _ops_out(meta), "plan_sha256": r["plan_sha256"], "warnings": warnings,
        "requested_by": r["requested_by"], "requested_at": r["requested_at"], "decided_by": r["decided_by"],
        "decided_at": r["decided_at"], "job_id": r["job_id"],
        "job": {"id": job["id"], "state": job["state"]} if job else None,
        "applied_at": r["applied_at"], "commit": r["commit_sha"], "result_code": r["result_code"], "error": r["error"],
        "has_content": r["content_json"] is not None,
    }


def _refresh(conn: sqlite3.Connection) -> None:
    """Expira jobs vencidos e leva a expiração para as mudanças (com commit)."""
    jc.expire_stale(conn)
    n = ko.sync_expired(conn, now=jc.utcnow())
    n += ko.sync_orphaned(conn, now=jc.utcnow())
    if n:
        conn.commit()


def _load(conn: sqlite3.Connection, change_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM knowledge_changes WHERE id = ?", (change_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="mudança não encontrada")
    return row


# ---------------------------------------------------------------- validar

@router.post("/validate", summary="Valida uma mudança de docs com as regras do zk, sem gravar (qualquer autenticado)")
async def validate(request: Request, principal: Principal = Depends(require_principal),
                   conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    data = await _body(request)
    req, errors = ko.parse_request(data, reason_required=False)
    if req is None:
        raise HTTPException(status_code=422, detail=errors)
    p = _project(conn, req["project"])
    try:
        root = ko.repo_root(conn, p["id"], p["slug"])
    except ko.RepoError as exc:
        raise HTTPException(status_code=422, detail=[{"field": "project", "message": str(exc)}]) from None
    ev = _evaluate(root, req["ops"], expand=True)
    meta = ko.op_meta(ev) if not ev.blocking or ev.changes else []
    return {"ok": not ev.blocking, "project": p["slug"], "conflict": ev.conflict, "ops": _ops_out(meta),
            "errors": ev.errors, "warnings": ev.warnings}


# ---------------------------------------------------------------- propor

@router.post("/changes", status_code=201, dependencies=[Depends(require_write)],
             summary="Propõe criar, alterar, excluir ou mover docs (só o hil, sessão local); cria o job docs_write")
async def create_change(request: Request, owner: Principal = Depends(require_owner),
                        conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    data = await _body(request)
    req, errors = ko.parse_request(data, reason_required=True)
    if req is None:
        raise HTTPException(status_code=422, detail=errors)
    p = _project(conn, req["project"])
    try:
        root = ko.repo_root(conn, p["id"], p["slug"])
    except ko.RepoError as exc:
        raise HTTPException(status_code=422, detail=[{"field": "project", "message": str(exc)}]) from None
    ev = _evaluate(root, req["ops"], expand=True)
    if ev.blocking:
        raise HTTPException(status_code=409 if ev.conflict else 422, detail=_detail(ev.errors))
    meta = ko.op_meta(ev)
    contents = ko.contents_of(ev)
    plan = ko.plan_sha256(meta, contents)
    first = meta[0]
    more = f" (+{len(meta) - 1})" if len(meta) > 1 else ""
    summary = redact(f"docs_write {p['slug']}: {first['op']} {first['new_path'] or first['path']}{more}")[:200]
    warnings = [{k: w.get(k) for k in ("code", "path", "msg", "line")} for w in ev.warnings][:30]
    now = jc.utcnow()
    conn.execute("BEGIN IMMEDIATE")
    try:
        open_n = conn.execute("SELECT COUNT(*) FROM knowledge_changes WHERE project_id = ? AND state IN "
                              "('proposed', 'approved')", (p["id"],)).fetchone()[0]
        if open_n >= ko.MAX_PENDING:
            conn.rollback()
            raise HTTPException(status_code=429, detail=f"já há {open_n} mudanças abertas neste projeto: "
                                                        "aprove ou rejeite antes")
        cur = conn.execute(
            "INSERT INTO knowledge_changes (project_id, project_slug, repo_path, reason, ops_json, content_json, "
            "plan_sha256, warnings_json, state, requested_by, requested_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'proposed', ?, ?)",
            (p["id"], p["slug"], str(root), req["reason"], json.dumps(meta, ensure_ascii=False),
             json.dumps(contents, ensure_ascii=False), plan, json.dumps(warnings, ensure_ascii=False), owner.id, iso(now)))
        cid = cur.lastrowid
        payload = jc.docs_write_payload(cid, plan)
        job_id = conn.execute(
            "INSERT INTO jobs (project_id, kind, template_id, summary, payload_json, state, requested_by, requested_at) "
            "VALUES (?, 'docs_write', NULL, ?, ?, 'requested', ?, ?)",
            (p["id"], summary, json.dumps(payload, sort_keys=True), owner.id, iso(now))).lastrowid
        conn.execute("UPDATE knowledge_changes SET job_id = ? WHERE id = ?", (job_id, cid))
        jc.add_event(conn, p["id"], f"job #{job_id} docs_write pedido por {owner.id} (mudança de docs #{cid}; "
                                    "aguarda aprovação)")
        ko.emit(conn, "knowledge.change.proposed", f"mudança de docs #{cid} em {p['slug']} proposta por {owner.id}: "
                f"{len(meta)} arquivo(s)", job_id=job_id, now=now,
                detail={"mudanca": cid, "projeto": p["slug"], "ator": owner.id,
                        "ops": [f"{m['op']} {m['new_path'] or m['path']}" for m in meta][:20]})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return _change_out(conn, _load(conn, cid))


# ---------------------------------------------------------------- leitura

@router.get("/changes", summary="Mudanças de docs (estado e resultado; nunca o conteúdo)")
def list_changes(project: Optional[str] = Query(default=None, pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$"),
                 state: Optional[ChangeState] = None, limit: int = Query(default=50, ge=1, le=200),
                 conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    _refresh(conn)
    sql, args = "SELECT * FROM knowledge_changes WHERE 1=1", []
    if project:
        sql += " AND project_id = ?"
        args.append(_project(conn, project)["id"])
    if state:
        sql += " AND state = ?"
        args.append(state)
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
    return {"sampled_at": iso(jc.utcnow()), "changes": [_change_out(conn, r) for r in rows]}


@router.get("/changes/{change_id}", summary="Uma mudança de docs (estado, operações, commit; nunca o conteúdo)")
def get_change(change_id: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    _refresh(conn)
    return _change_out(conn, _load(conn, change_id))


@router.get("/changes/{change_id}/content", summary="Conteúdo proposto, enquanto a mudança está aberta (só o hil)")
def get_change_content(change_id: int, owner: Principal = Depends(require_owner),
                       conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    _refresh(conn)
    row = _load(conn, change_id)
    if row["content_json"] is None:
        raise HTTPException(status_code=410, detail="conteúdo apagado: a mudança já terminou")
    meta = json.loads(row["ops_json"])
    contents = json.loads(row["content_json"])
    return {"id": row["id"], "state": row["state"],
            "ops": [{**o, "content": c} for o, c in zip(_ops_out(meta), contents)]}


# ---------------------------------------------------------------- decidir

@router.post("/changes/{change_id}/approve", dependencies=[Depends(require_write)],
             summary="Aprova a mudança (só o hil, sessão local): o job docs_write fica approved para o executor")
def approve_change(change_id: int, owner: Principal = Depends(require_owner),
                   conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    _refresh(conn)
    row = _load(conn, change_id)
    if row["state"] != "proposed":
        raise HTTPException(status_code=409, detail=f"mudança está '{row['state']}', não 'proposed'")
    try:
        ops = ko.concrete_ops(json.loads(row["ops_json"]), json.loads(row["content_json"]))
        root = ko.repo_root(conn, row["project_id"], row["project_slug"])
    except (ValueError, TypeError, ko.RepoError) as exc:
        raise HTTPException(status_code=409, detail=f"mudança não pode ser aprovada: {redact(str(exc))[:200]}") from None
    if str(root) != row["repo_path"]:
        raise HTTPException(status_code=409, detail="a pasta do repositório mudou desde o pedido: proponha de novo")
    ev = _evaluate(root, ops, expand=False)
    if ev.blocking:
        raise HTTPException(status_code=409, detail=_detail(ev.errors))
    now = jc.utcnow()
    cutoff = iso(now - jc.EXPIRE_AFTER)
    conn.execute("BEGIN IMMEDIATE")
    try:
        n = conn.execute("UPDATE jobs SET state = 'approved', approved_by = ?, approved_at = ? WHERE id = ? AND "
                         "kind = 'docs_write' AND state = 'requested' AND julianday(requested_at) > julianday(?)",
                         (owner.id, iso(now), row["job_id"], cutoff)).rowcount
        m = conn.execute("UPDATE knowledge_changes SET state = 'approved', decided_by = ?, decided_at = ? WHERE id = ? "
                         "AND state = 'proposed'", (owner.id, iso(now), change_id)).rowcount
        if n != 1 or m != 1:
            conn.rollback()
            raise HTTPException(status_code=409, detail="mudança ou job não estão mais aguardando aprovação")
        jc.add_event(conn, row["project_id"], f"job #{row['job_id']} docs_write aprovado por {owner.id}")
        ko.emit(conn, "knowledge.change.approved", f"mudança de docs #{change_id} aprovada por {owner.id}",
                job_id=row["job_id"], now=now, detail={"mudanca": change_id, "projeto": row["project_slug"],
                                                       "ator": owner.id})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return _change_out(conn, _load(conn, change_id))


@router.post("/changes/{change_id}/reject", dependencies=[Depends(require_write)],
             summary="Rejeita a mudança (só o hil, sessão local); o conteúdo proposto é apagado")
def reject_change(change_id: int, owner: Principal = Depends(require_owner),
                  conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    _refresh(conn)
    row = _load(conn, change_id)
    if row["state"] != "proposed":
        raise HTTPException(status_code=409, detail=f"mudança está '{row['state']}', não 'proposed'")
    now = jc.utcnow()
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("UPDATE jobs SET state = 'rejected', approved_by = ?, approved_at = ?, ended_at = ? WHERE id = ? "
                     "AND kind = 'docs_write' AND state = 'requested'", (owner.id, iso(now), iso(now), row["job_id"]))
        m = conn.execute("UPDATE knowledge_changes SET state = 'rejected', decided_by = ?, decided_at = ?, "
                         "content_json = NULL WHERE id = ? AND state = 'proposed'",
                         (owner.id, iso(now), change_id)).rowcount
        if m != 1:
            conn.rollback()
            raise HTTPException(status_code=409, detail="mudança não está mais aguardando decisão")
        jc.add_event(conn, row["project_id"], f"job #{row['job_id']} docs_write rejeitado por {owner.id}")
        ko.emit(conn, "knowledge.change.rejected", f"mudança de docs #{change_id} rejeitada por {owner.id}",
                job_id=row["job_id"], now=now, detail={"mudanca": change_id, "projeto": row["project_slug"],
                                                       "ator": owner.id})
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    return _change_out(conn, _load(conn, change_id))
