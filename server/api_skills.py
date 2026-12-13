"""Skills dos agentes. Ler é de qualquer autenticado; pedir mudança é só do hil. A API não escreve no z-skills:
grava o pedido numa caixa de entrada que o `skills_sync` (como melchior) aplica em segundos."""

from __future__ import annotations

import json
import os
import re
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from server import skills_core as sk
from server.auth import Principal, require_human_owner, require_principal
from server.deps import require_write

router = APIRouter(prefix="/api", tags=["skills"])
MAX_PENDING = 10


class SkillRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    op: Literal["save", "create", "install", "import"]
    path: Optional[str] = Field(default=None, max_length=300)
    text: Optional[str] = Field(default=None, max_length=sk.MAX_TEXT)
    base_sha: Optional[str] = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    category: Optional[str] = Field(default=None, max_length=60)
    name: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = Field(default=None, max_length=sk.MAX_DESCRIPTION)
    agent: Optional[str] = Field(default=None, max_length=20)


NEEDS = {"save": ("path", "text", "base_sha"), "create": ("category", "name", "description"),
         "install": ("path", "agent"), "import": ("agent", "name")}


@router.get("/skills", summary="Skills do z-skills, quem as tem instaladas e as nossas ainda fora dele")
def list_skills(principal: Principal = Depends(require_principal)) -> dict:
    return sk.catalog()


@router.get("/skills/item", summary="Uma skill do z-skills: texto e hash (para editar sem sobrescrever)")
def get_skill(id: str = Query(max_length=300), principal: Principal = Depends(require_principal)) -> dict:
    try:
        path = sk.skill_path(sk.repo_dir(), id)
        data = path.read_bytes()
    except (ValueError, OSError):
        raise HTTPException(status_code=404, detail="skill não encontrada") from None
    row = next((s for s in sk.catalog()["skills"] if s["id"] == id), None)
    if row is None:
        raise HTTPException(status_code=404, detail="skill não encontrada")
    files = [] if sk.is_flow(id) else sorted(f.relative_to(path.parent).as_posix() for f in path.parent.rglob("*")
                                             if f.is_file() and f.name != "SKILL.md" and "__pycache__" not in f.parts)[:40]
    return {**row, "text": data.decode("utf-8", "replace"), "sha": sk.sha(data), "files": files, "agents": sk.agents()}


@router.post("/skills/requests", status_code=202, dependencies=[Depends(require_write)],
             summary="Pedir para salvar, criar, instalar ou trazer uma skill (só o hil)")
def create_request(body: SkillRequest, owner: Principal = Depends(require_human_owner)) -> dict:
    missing = [f for f in NEEDS[body.op] if not getattr(body, f)]
    if missing:
        raise HTTPException(status_code=422, detail=f"faltam campos: {', '.join(missing)}")
    if body.op == "save":
        bad = sk.problems(body.text or "", flow=sk.is_flow(body.path or ""))
        if bad:
            raise HTTPException(status_code=422, detail="; ".join(bad))
    inbox = sk.state_dir() / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    if len(list(inbox.glob("*.json"))) >= MAX_PENDING:
        raise HTTPException(status_code=429, detail="há muitos pedidos esperando; o serviço de skills está parado?")
    rid = uuid.uuid4().hex
    tmp = inbox / f".{rid}.tmp"
    tmp.write_text(json.dumps({**body.model_dump(exclude_none=True), "by": owner.id}, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o660)
    os.replace(tmp, inbox / f"{rid}.json")
    return {"id": rid, "state": "pending"}


@router.get("/skills/requests/{rid}", summary="Resultado de um pedido de skill")
def get_request(rid: str, principal: Principal = Depends(require_principal)) -> dict:
    if not re.fullmatch(r"[0-9a-f]{32}", rid):
        raise HTTPException(status_code=404, detail="pedido não encontrado")
    try:
        return {"id": rid, **json.loads((sk.state_dir() / "done" / f"{rid}.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        if (sk.state_dir() / "inbox" / f"{rid}.json").exists():
            return {"id": rid, "state": "pending", "message": ""}
        raise HTTPException(status_code=404, detail="pedido não encontrado") from None
