"""Gestão de agentes executáveis (cadastro em `executors`). Ler é aberto; mudar exige o hil com sessão local."""

from __future__ import annotations

import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from server import executors as ex
from server import jobs_core as jc
from server.api_run_grants import local_owner_dependency
from server.collectors import iso
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api/executors", tags=["agentes"])
require_local_owner = local_owner_dependency("cadastro de agentes")


class TierSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    model: Optional[str] = Field(default=None, max_length=320)
    effort: Optional[str] = Field(default=None, max_length=20)


class ExecutorIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=2, max_length=40)
    type: str = Field(max_length=20)
    model: Optional[str] = Field(default=None, max_length=320)
    effort: Optional[str] = Field(default=None, max_length=20)
    tiers: Optional[dict[str, Optional[TierSpec]]] = None


class ExecutorPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: Optional[str] = Field(default=None, min_length=2, max_length=40)
    model: Optional[str] = Field(default=None, max_length=320)
    effort: Optional[str] = Field(default=None, max_length=20)
    tiers: Optional[dict[str, Optional[TierSpec]]] = None
    enabled: Optional[bool] = None
    position: Optional[int] = Field(default=None, ge=0, le=999)


def _bad(field: str, msg: str) -> HTTPException:
    return HTTPException(status_code=422, detail=[{"loc": [field], "msg": msg}])


def _out(row: sqlite3.Row) -> dict:
    return {"slug": row["slug"], "name": row["name"], "type": row["type"], "model": row["model"],
            "effort": row["effort"], "tiers": ex.tiers_of(row), "enabled": bool(row["enabled"]),
            "position": row["position"], "builtin": row["slug"] in ex.BUILTIN, "unattended": row["slug"] in jc.AGENTS}


def _clean_tiers_in(kind: str, raw: Optional[dict[str, Optional[TierSpec]]]) -> Optional[str]:
    if not raw:
        return None
    plain = {k: (v.model_dump() if v is not None else None) for k, v in raw.items()}
    try:
        return ex.clean_tiers(kind, plain)
    except ValueError as exc:
        raise _bad("tiers", str(exc)) from None


def _clean(kind: str, field: str, value: Optional[str]) -> Optional[str]:
    try:
        return (ex.clean_model if field == "model" else ex.clean_effort)(kind, value)
    except ValueError as exc:
        raise _bad(field, str(exc)) from None


@router.get("", summary="Agentes cadastrados e o que cada tipo aceita")
def list_executors(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return {"executors": [_out(r) for r in ex.listing(conn)],
            "types": [{"id": k, "label": v["label"], "efforts": list(v["efforts"]), "suggestions": v["suggestions"],
                       "tier_defaults": v["tier_defaults"],
                       "on_request": v["on_request"], "provider": v["provider"], "quota_prefixes": list(v["quota_prefixes"]), "ask_first": v["ask_first"]}
                      for k, v in ex.TYPES.items()]}


@router.post("", status_code=201, summary="Adicionar agente de um tipo conhecido",
             dependencies=[Depends(require_write), Depends(require_local_owner)])
def add_executor(body: ExecutorIn, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    if body.type not in ex.TYPES:
        raise _bad("type", f"tipo fora da lista ({', '.join(ex.TYPES)})")
    name = " ".join(body.name.split())
    slug = ex.slugify(name)
    if not ex.SLUG_RE.match(slug) or slug in ex.RESERVED:
        raise _bad("name", "escolha um nome que comece com letra e não seja reservado")
    if ex.get(conn, slug) or conn.execute("SELECT 1 FROM agents WHERE slug = ?", (slug,)).fetchone():
        raise _bad("name", f"já existe um agente com o identificador {slug}")
    model, effort = _clean(body.type, "model", body.model), _clean(body.type, "effort", body.effort)
    tiers_json = _clean_tiers_in(body.type, body.tiers)
    conn.execute("INSERT INTO executors (slug, name, type, model, effort, tiers_json, position, updated_at) VALUES "
                 "(?, ?, ?, ?, ?, ?, (SELECT COALESCE(MAX(position), 0) + 1 FROM executors), ?)",
                 (slug, name, body.type, model, effort, tiers_json, iso(jc.utcnow())))
    conn.commit()
    return _out(ex.get(conn, slug))


@router.patch("/{slug}", summary="Alterar nome, modelo, esforço, ordem ou ligar e desligar",
              dependencies=[Depends(require_write), Depends(require_local_owner)])
def change_executor(slug: str, body: ExecutorPatch, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    row = ex.get(conn, slug)
    if row is None:
        raise HTTPException(status_code=404, detail="agente não cadastrado")
    sent = body.model_dump(exclude_unset=True)
    changes: dict = {}
    for field in ("model", "effort"):
        if field in sent:
            changes[field] = _clean(row["type"], field, sent[field])
    if "tiers" in sent:
        changes["tiers_json"] = _clean_tiers_in(row["type"], body.tiers)
    if sent.get("name") is not None:
        changes["name"] = " ".join(sent["name"].split())
    if sent.get("enabled") is not None:
        changes["enabled"] = int(sent["enabled"])
    if sent.get("position") is not None:
        changes["position"] = sent["position"]
    if changes:
        changes["updated_at"] = iso(jc.utcnow())
        sets = ", ".join(f"{k} = ?" for k in changes)   # chaves fixas acima, nunca do cliente
        conn.execute(f"UPDATE executors SET {sets} WHERE slug = ?", (*changes.values(), slug))
        conn.commit()
    return _out(ex.get(conn, slug))
