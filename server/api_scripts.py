"""Curated script inventory. Editing prepares a review task and never runs code."""
import difflib
import hashlib
from pathlib import Path
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from server.script_catalog import FOLDER, SCRIPTS, inventory
from server.api_run_grants import local_owner_dependency
from server.api_tasks import TaskCreate, create_task
from server.auth import Principal, require_principal
from server.collectors._util import redact
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api/scripts", tags=["scripts"])
require_owner = local_owner_dependency("edição de scripts")
ROOT = Path("/data/git/z-one/custo-zero")
@router.get("", dependencies=[Depends(require_principal)])
def catalog(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return {"scripts": inventory(conn)["scripts"]}


@router.get("/{name}", dependencies=[Depends(require_owner)])
def source(name: str) -> dict:
    if name not in SCRIPTS:
        raise HTTPException(404, "Script fora do catálogo")
    path = ROOT / FOLDER / name
    if path.resolve() != path or not path.is_file():
        raise HTTPException(404, "Arquivo indisponível")
    with path.open("rb") as file:
        data = file.read(65537)
    if len(data) > 65536:
        raise HTTPException(413, "Script excede 64 KB")
    content = data.decode("utf-8")
    return {"content": content, "revision": hashlib.sha256(data).hexdigest()}


class Proposal(BaseModel):
    revision: str = Field(min_length=64, max_length=64)
    content: str = Field(max_length=65536)
    reason: str = Field(min_length=3, max_length=500)


@router.post("/{name}/propose", status_code=201, dependencies=[Depends(require_write)])
def propose(name: str, body: Proposal, principal: Principal = Depends(require_owner),
            conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    current = source(name)
    if current["revision"] != body.revision:
        raise HTTPException(409, "O script mudou. Reabra o editor antes de propor a edição.")
    if current["content"] == body.content:
        raise HTTPException(422, "Nenhuma alteração")
    path = f"{FOLDER}/{name}"
    patch = "\n".join(difflib.unified_diff(current["content"].splitlines(), body.content.splitlines(),
                                          f"a/{path}", f"b/{path}", lineterm=""))
    return create_task(TaskCreate(scope="projeto", project="custo-zero", status="proposta",
                                  title=f"Revisar alteração em {name}",
                                  body=f"{redact(body.reason)}\n\nRevisão de base: `{body.revision}`\n\n"
                                       f"````diff\n{redact(patch)}\n````"),
                       principal, conn)
