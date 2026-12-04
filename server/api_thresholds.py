"""Faixas dos sinais (aviso e perigo) configuráveis pelo usuário. Ver server/thresholds.py.

- GET    /api/settings/thresholds: aberto como as outras leituras. {effective, defaults, overrides, units}.
- PUT    /api/settings/thresholds: só o dono humano. Corpo parcial, com merge sobre os overrides atuais.
- DELETE /api/settings/thresholds: só o dono humano. Volta ao padrão de fábrica.
Toda mudança grava um evento `note` (quem, o que mudou, antes e depois).
"""

from __future__ import annotations

import json
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from server import derive, thresholds
from server.auth import Principal, require_human_owner
from server.collectors import iso
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api/settings", tags=["configuração"])

BODY_MAX = 16 * 1024


def _fmt(v) -> str:
    return "ligado" if v is True else "desligado" if v is False else "sem faixa" if v is None else f"{v:g}"


def _changes(before: dict, after: dict) -> list[str]:
    out = []
    for sig_name, fields in after.items():
        for k, v in fields.items():
            if before[sig_name][k] != v:
                out.append(f"{sig_name}.{k}: {_fmt(before[sig_name][k])} -> {_fmt(v)}")
    return out


def _save_with_event(conn: sqlite3.Connection, actor: str, verb: str, patch, reset: bool) -> dict:
    """Leitura, merge, gravação e evento numa só transação (BEGIN IMMEDIATE): PUTs concorrentes não se perdem."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        current = thresholds.read_overrides(conn)
        before = thresholds.validate(thresholds._merge(thresholds.defaults(), current)).model_dump()
        if reset:
            eff, new_ov = thresholds.Thresholds(), {}
        else:
            eff, new_ov = thresholds.validate_patch(patch, current)
        after = eff.model_dump()
        changes = _changes(before, after)
        if reset:
            conn.execute("DELETE FROM ui_settings WHERE key = ?", (thresholds.KEY,))
        elif new_ov:
            conn.execute(
                "INSERT INTO ui_settings (key, value_json, updated_at) VALUES (?, ?, datetime('now')) "
                "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
                (thresholds.KEY, json.dumps(new_ov, sort_keys=True)))
        else:
            conn.execute("DELETE FROM ui_settings WHERE key = ?", (thresholds.KEY,))
        if changes:
            conn.execute("INSERT INTO events (project_id, ts, kind, severity, body) VALUES (NULL, ?, 'note', 'info', ?)",
                         (iso(derive._utcnow()), f"{verb} por {actor}: " + "; ".join(changes)[:3800]))
        conn.commit()
        return {"changed": bool(changes), **thresholds.snapshot(conn)}
    except BaseException:
        conn.rollback()
        raise


@router.get("/thresholds", summary="Faixas de aviso e perigo dos sinais (efetivas, padrões e overrides)")
def get_thresholds(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return thresholds.snapshot(conn)


@router.put("/thresholds", dependencies=[Depends(require_write)], summary="Altera faixas (parcial, só o dono humano)")
async def put_thresholds(request: Request, principal: Principal = Depends(require_human_owner),
                         conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > BODY_MAX:
        raise HTTPException(status_code=413, detail=f"corpo grande demais (máximo {BODY_MAX // 1024} KB)")
    raw = await request.body()
    if len(raw) > BODY_MAX:
        raise HTTPException(status_code=413, detail=f"corpo grande demais (máximo {BODY_MAX // 1024} KB)")
    try:
        patch = json.loads(raw)
    except (ValueError, RecursionError):
        raise HTTPException(status_code=422, detail=[{"field": "(corpo)", "message": "JSON inválido"}])
    try:
        return await run_in_threadpool(_save_with_event, conn, principal.id, "Faixas alteradas", patch, False)
    except thresholds.ThresholdError as exc:
        raise HTTPException(status_code=422, detail=exc.errors)


@router.delete("/thresholds", dependencies=[Depends(require_write)], summary="Restaura o padrão de fábrica")
def delete_thresholds(principal: Principal = Depends(require_human_owner),
                      conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return _save_with_event(conn, principal.id, "Faixas restauradas ao padrão", None, True)
