"""Local Hil session only. A dedicated runner owns the fixed Firefox exception."""
import json
import sqlite3
import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from server import jobs_core as jc
from server.auth import Principal, require_human_owner
from server.collectors import iso
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api/browser-access", tags=["rede"])
STATUS = Path("/run/z-browser-access/status.json")


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["open", "close"]


def local_owner(actor: Principal = Depends(require_human_owner)):
    if actor.via != "local":
        raise HTTPException(403, "Entre com a sessão local do Hil.")
    return actor


def measurement():
    try:
        data = json.loads(STATUS.read_text())
        now = int(time.time())
        if 0 <= now - data["checked"] <= 15 and data["available"]:
            return max(0, min(3600, int(data["until"]) - now))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def latest(conn):
    return conn.execute("SELECT state,payload_json FROM jobs WHERE kind='script' "
                        "AND template_id='browser-access' ORDER BY id DESC LIMIT 1").fetchone()


@router.get("")
def read_access(conn: sqlite3.Connection = Depends(get_conn), owner: Principal = Depends(local_owner)):
    remaining = measurement()
    job = latest(conn)
    pending = job and job["state"] in ("approved", "running")
    failed = job and job["state"] == "failed"
    return {"state": "unavailable" if remaining is None else "open" if remaining else "closed",
            "remaining_seconds": remaining or 0,
            "pending": json.loads(job["payload_json"])["action"] if pending else None,
            "error": "O último pedido falhou. Confira o estado e tente de novo." if failed else None}


@router.post("", status_code=202, dependencies=[Depends(require_write)])
def set_access(body: Action, conn: sqlite3.Connection = Depends(get_conn), owner: Principal = Depends(local_owner)):
    # Only the authenticated owner's explicit click approves this immutable, parameter-free operation.
    conn.execute("BEGIN IMMEDIATE")
    with conn:
        job = latest(conn)
        if job and job["state"] in ("approved", "running"):
            raise HTTPException(409, "Há um pedido em andamento.")
        remaining = measurement()
        if remaining is None:
            raise HTTPException(503, "Controle sem medição recente.")
        if bool(remaining) == (body.action == "open"):
            raise HTTPException(409, "O acesso já está nesse estado.")
        summary = ("Liberar por 1 hora" if body.action == "open" else "Fechar agora") + " · Firefox → Preparo Urbano"
        now = iso(jc.utcnow())
        cur = conn.execute(
            "INSERT INTO jobs(kind,template_id,summary,payload_json,state,requested_by,requested_at,approved_by,approved_at)"
            " VALUES ('script','browser-access',?,?,'approved',?,?,?,?)",
            (summary, json.dumps({"action": body.action}), owner.id, now, owner.id, now))
        jc.add_event(conn, None, f"Hil · {summary} · job {cur.lastrowid}")
    return {"id": cur.lastrowid}
