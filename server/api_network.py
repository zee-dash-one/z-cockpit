"""Rede: Tailscale e sondas de saída definidas pelo dono (ver .docs/infra-rede.md). Nenhum handler sonda, resolve nome,
abre conexão ou executa comando: o coletor `rede` (processo separado) faz isso.

- GET    /api/network: alvos, última medição, nível por alvo, Tailscale e nível geral.
- POST   /api/network/targets: só o dono humano. Valida a SINTAXE do host (sem resolver nome).
- PATCH  /api/network/targets/{id}: só o dono humano (label, host, port, enabled).
- DELETE /api/network/targets/{id}: só o dono humano (apaga também as medições).
- POST   /api/network/targets/{id}/check: só o dono humano; só grava `collect_requests`, o timer executa.
"""

from __future__ import annotations

import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr

from server import derive, netreg
from server.auth import Principal, require_human_owner
from server.collectors import iso
from server.dbreg import RegError
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api/network", tags=["rede"])


class TargetBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: StrictStr
    kind: Literal["tcp", "dns"]
    host: StrictStr
    port: Optional[StrictInt] = None
    enabled: StrictBool = True


class TargetPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: Optional[StrictStr] = None
    host: Optional[StrictStr] = None
    port: Optional[StrictInt] = None
    enabled: Optional[StrictBool] = None


def _fail(exc: RegError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


def _locked(exc: sqlite3.OperationalError) -> HTTPException:
    return HTTPException(status_code=503, detail="banco ocupado, tente de novo")


@router.get("", summary="Rede: Tailscale, alvos, última medição e nível")
def get_network(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    now = derive._utcnow()
    states = derive.collector_states(conn, now)
    ov = derive.network_overview(conn, now, states)
    pending = {r["net_target_id"] for r in conn.execute(
        "SELECT net_target_id FROM collect_requests WHERE collector = 'rede' AND net_target_id IS NOT NULL "
        "AND state IN ('requested', 'running')")}
    for t in ov["targets"]:
        t["check_pending"] = t["id"] in pending
    return {"sampled_at": iso(now), **ov, "count": len(ov["targets"]), "max_targets": netreg.MAX_TARGETS,
            "collector": {k: states["rede"][k] for k in ("state", "age_s", "last_ok_at", "interval_s")}}


@router.post("/targets", status_code=201, dependencies=[Depends(require_write)],
             summary="Cadastra um alvo de sonda (só o dono humano)")
def create_target(body: TargetBody, principal: Principal = Depends(require_human_owner),
                  conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    try:
        return netreg.add_target(conn, label=body.label, kind=body.kind, host=body.host, port=body.port,
                                 enabled=body.enabled)
    except RegError as exc:
        raise _fail(exc)
    except sqlite3.OperationalError as exc:
        raise _locked(exc)


@router.patch("/targets/{target_id}", dependencies=[Depends(require_write)],
              summary="Altera label, host, port ou enabled (só o dono humano)")
def patch_target(target_id: int, body: TargetPatch, principal: Principal = Depends(require_human_owner),
                 conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="nenhum campo para alterar")
    if any(v is None for k, v in changes.items() if k != "port"):
        raise HTTPException(status_code=422, detail="label, host e enabled não aceitam null")
    try:
        return netreg.update_target(conn, target_id, changes)
    except RegError as exc:
        raise _fail(exc)
    except sqlite3.OperationalError as exc:
        raise _locked(exc)


@router.delete("/targets/{target_id}", dependencies=[Depends(require_write)],
               summary="Remove o alvo e as medições dele (só o dono humano)")
def delete_target(target_id: int, principal: Principal = Depends(require_human_owner),
                  conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    try:
        if not netreg.remove_target(conn, target_id):
            raise HTTPException(status_code=404, detail="alvo não encontrado")
    except RegError as exc:
        raise _fail(exc)
    except sqlite3.OperationalError as exc:
        raise _locked(exc)
    return {"id": target_id, "removed": True}


@router.post("/targets/{target_id}/check", status_code=202, dependencies=[Depends(require_write)],
             summary="Pede uma sondagem desse alvo ao coletor (só o dono humano)")
def request_check(target_id: int, principal: Principal = Depends(require_human_owner),
                  conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        raise _locked(exc)
    try:
        row = conn.execute("SELECT enabled FROM net_targets WHERE id = ?", (target_id,)).fetchone()
        if row is None:
            conn.rollback()
            raise HTTPException(status_code=404, detail="alvo não encontrado")
        if not row["enabled"]:
            conn.rollback()
            raise HTTPException(status_code=422, detail="alvo desligado: ligue antes de pedir a sondagem")
        dup = conn.execute("SELECT id FROM collect_requests WHERE collector = 'rede' AND net_target_id = ? "
                           "AND state = 'requested' ORDER BY id LIMIT 1", (target_id,)).fetchone()
        if dup is not None:
            conn.rollback()
            return {"id": dup["id"], "target_id": target_id, "state": "requested", "deduped": True}
        cur = conn.execute("INSERT INTO collect_requests (collector, net_target_id, requested_by) "
                           "VALUES ('rede', ?, ?)", (target_id, principal.id))
        conn.commit()
    except HTTPException:
        raise
    except BaseException:
        conn.rollback()
        raise
    return {"id": cur.lastrowid, "target_id": target_id, "state": "requested", "deduped": False}
