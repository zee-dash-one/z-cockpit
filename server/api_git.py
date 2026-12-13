"""Sincronia com o GitHub. Ler é de qualquer autenticado; pedir é só do hil. Quem roda o git é `git_sync`."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from server import git_sync
from server.auth import Principal, require_human_owner, require_principal
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api/git", tags=["git"])


class SyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    repo: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
    check: bool = False   # só reler o estado dos repositórios, sem commitar nem enviar


@router.get("", summary="Repositórios do servidor: branch, arquivos soltos, a enviar, a trazer e o último resultado")
def status(principal: Principal = Depends(require_principal)) -> dict:
    return git_sync.read_status()


@router.post("/sync", status_code=202, dependencies=[Depends(require_write)],
             summary="Salvar, trazer e enviar um repositório (ou todos); só o hil")
def sync(body: SyncRequest, owner: Principal = Depends(require_human_owner),
         conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    inbox = git_sync.state_dir() / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    if list(inbox.glob("*.json")):
        raise HTTPException(status_code=409, detail="já há uma sincronia na fila; espere terminar")
    busy = [r[0] for r in conn.execute("SELECT DISTINCT json_extract(payload_json, '$.cwd_project') FROM jobs "
                                       "WHERE kind = 'run_agent' AND state = 'running'") if r[0]]
    rid = uuid.uuid4().hex
    tmp = inbox / f".{rid}.tmp"
    tmp.write_text(json.dumps({"repo": body.repo, "check": body.check, "busy": busy, "by": owner.id}), encoding="utf-8")
    os.chmod(tmp, 0o660)
    os.replace(tmp, inbox / f"{rid}.json")
    return {"id": rid, "state": "pending"}


@router.get("/sync/{rid}", summary="Resultado de um pedido de sincronia")
def result(rid: str, principal: Principal = Depends(require_principal)) -> dict:
    if not re.fullmatch(r"[0-9a-f]{32}", rid):
        raise HTTPException(status_code=404, detail="pedido não encontrado")
    base = git_sync.state_dir()
    try:
        return {"id": rid, **json.loads((base / "done" / f"{rid}.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        if (base / "inbox" / f"{rid}.json").exists() or (base / "inbox" / f"{rid}.processing").exists():
            return {"id": rid, "state": "pending", "results": []}
        raise HTTPException(status_code=404, detail="pedido não encontrado") from None
