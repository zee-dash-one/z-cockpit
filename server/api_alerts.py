"""Rotas dos alertas, canais, entregas e regras de aviso (plano 09, fase 2). Regras em server/alerts.py.

Leitura (segue COCKPIT_AUTH_READS, como as outras leituras):
- GET /api/alerts · /api/alerts/{id} · /api/alerts/catalog · /api/alerts/settings
- GET /api/alert-channels · /api/alert-deliveries · /api/notify-rules

Escrita: TODA só do humano `hil` com sessão `local` própria (a mesma de rotinas e permissões), inclusive o
"Ciente" (ack) e o dispensar. Decisão de segurança: uma sessão emprestada (grant-session) é um agente com o cookie
do hil; com "qualquer sessão" esse agente poderia reconhecer ou dispensar o alerta da própria falha e calar o
reaviso e os outros canais. O link das mensagens externas só ABRE a tela; nenhuma rota aceita token na URL e
nenhum GET muda estado.
- POST /api/alerts/{id}/ack · POST /api/alerts/{id}/dismiss · POST /api/alerts/{id}/task
- POST /api/alert-channels · PATCH /api/alert-channels/{id} · POST /api/alert-channels/{id}/test (202)
- POST /api/notify-rules · PATCH /api/notify-rules/{id} · DELETE /api/notify-rules/{id}
- PUT /api/alerts/settings
"""

from __future__ import annotations

import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from server import alert_detectors, alerts
from server.api_routines import _body
from server.api_run_grants import local_owner_dependency
from server.auth import Principal
from server.deps import get_conn, require_write

router = APIRouter(prefix="/api", tags=["alertas"])
require_owner = local_owner_dependency("alertas, canais e regras de aviso")


def _http(exc: alerts.AlertError) -> HTTPException:
    if exc.status == 404:
        return HTTPException(status_code=404, detail=exc.errors[0]["message"])
    return HTTPException(status_code=exc.status, detail=exc.errors)


def _limit(value: int, cap: int = 500) -> int:
    return max(1, min(int(value), cap))


# ---------------------------------------------------------------- leitura

@router.get("/alerts/catalog", summary="Tipos de alerta, detectores e o que ainda não está implementado")
def catalog() -> dict:
    return {
        "kinds": {k: {"title": v.title, "description": v.description, "oneshot": v.oneshot,
                      "resolve_on_ack": v.resolve_on_ack,
                      "default_channels": {s: list(alerts.default_channel_kinds(s, k)) for s in alerts.SEVERITIES}}
                  for k, v in alerts.KINDS.items()},
        "detectors": [d.public() for d in alert_detectors.REGISTRY],
        "not_implemented": alerts.NOT_IMPLEMENTED,
        "severities": list(alerts.SEVERITIES),
        "channel_kinds": ["sininho", "telegram", "email"],
    }


@router.get("/alerts/settings", summary="Configuração dos alertas (efetiva e padrões)")
def get_settings(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return {"effective": alerts.get_settings(conn), "defaults": alerts.default_settings()}


@router.get("/alerts", summary="Alertas (o mais novo primeiro). state=vivos = aberto+reconhecido")
def list_alerts(state: Optional[str] = None, severity: Optional[str] = None, kind: Optional[str] = None,
                include_dismissed: bool = False, before_id: Optional[int] = None, limit: int = 100,
                conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    sql, args = "SELECT * FROM alerts WHERE 1=1", []
    if state == "vivos":
        sql += " AND state IN ('aberto', 'reconhecido')"
    elif state:
        sql += " AND state = ?"
        args.append(state[:20])
    if severity:
        sql += " AND severity = ?"
        args.append(severity[:20])
    if kind:
        sql += " AND kind = ?"
        args.append(kind[:60])
    if not include_dismissed:
        sql += " AND dismissed_at IS NULL"
    if before_id is not None:
        sql += " AND id < ?"
        args.append(before_id)
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, _limit(limit))).fetchall()
    counts = {f"{r['state']}:{r['severity']}": r["n"] for r in conn.execute(
        "SELECT state, severity, COUNT(*) n FROM alerts WHERE dismissed_at IS NULL AND state IN ('aberto', "
        "'reconhecido') GROUP BY state, severity")}
    return {"alerts": [alerts.alert_dict(r) for r in rows], "live_counts": counts,
            "clock": alerts.tick_status(conn)}


@router.get("/alerts/{aid}", summary="Um alerta com as entregas")
def get_alert(aid: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    row = alerts.get_alert(conn, aid)
    if row is None:
        raise HTTPException(status_code=404, detail="alerta não encontrado")
    dl = conn.execute("SELECT * FROM deliveries WHERE alert_id = ? ORDER BY id", (aid,)).fetchall()
    return {**alerts.alert_dict(row), "deliveries": [alerts.delivery_dict(d) for d in dl]}


@router.get("/alert-channels", summary="Canais (sem segredo: só a referência do cofre)")
def list_channels(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return {"channels": [alerts.channel_dict(r) for r in conn.execute("SELECT * FROM channels ORDER BY id")]}


@router.get("/alert-deliveries", summary="Entregas (o mais novo primeiro)")
def list_deliveries(alert_id: Optional[int] = None, channel_id: Optional[int] = None, state: Optional[str] = None,
                    limit: int = 100, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    sql, args = "SELECT * FROM deliveries WHERE 1=1", []
    for col, val in (("alert_id", alert_id), ("channel_id", channel_id)):
        if val is not None:
            sql += f" AND {col} = ?"
            args.append(val)
    if state:
        sql += " AND state = ?"
        args.append(state[:20])
    rows = conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, _limit(limit))).fetchall()
    return {"deliveries": [alerts.delivery_dict(r) for r in rows]}


@router.get("/notify-rules", summary="Regras de aviso")
def list_rules(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return {"rules": [alerts.rule_dict(r) for r in conn.execute("SELECT * FROM notify_rules ORDER BY id")]}


# ---------------------------------------------------------------- escrita (só o hil, sessão local)

@router.post("/alerts/{aid}/ack", dependencies=[Depends(require_write)],
             summary="Ciente: para o reaviso e os outros canais (só o hil, sessão local)")
def ack(aid: int, owner: Principal = Depends(require_owner), conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    try:
        return alerts.acknowledge(conn, aid, actor=owner.id)
    except alerts.AlertError as exc:
        raise _http(exc) from None


@router.post("/alerts/{aid}/dismiss", dependencies=[Depends(require_write)],
             summary="Dispensar: some do sininho; apagado após 90 dias (só o hil, sessão local)")
def dismiss(aid: int, owner: Principal = Depends(require_owner),
            conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    try:
        return alerts.dismiss(conn, aid, actor=owner.id)
    except alerts.AlertError as exc:
        raise _http(exc) from None


@router.post("/alerts/{aid}/task", dependencies=[Depends(require_write)],
             summary="Chamar agente: abre ou reusa a tarefa do alerta (só o hil, sessão local)")
def alert_task(aid: int, owner: Principal = Depends(require_owner),
               conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    try:
        return alerts.task_for_alert(conn, aid, actor=owner.id)
    except alerts.AlertError as exc:
        raise _http(exc) from None


@router.post("/alert-channels", status_code=201, dependencies=[Depends(require_write)],
             summary="Cadastrar canal Telegram ou e-mail (nasce desligado; só a referência do segredo)")
async def create_channel(request: Request, owner: Principal = Depends(require_owner),
                         conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    data = await _body(request)
    try:
        cid = alerts.create_channel(conn, data, actor=owner.id)
    except alerts.AlertError as exc:
        raise _http(exc) from None
    return alerts.channel_dict(conn.execute("SELECT * FROM channels WHERE id = ?", (cid,)).fetchone())


@router.patch("/alert-channels/{cid}", dependencies=[Depends(require_write)],
              summary="Editar, ligar ou desligar canal (o sininho é fixo)")
async def update_channel(cid: int, request: Request, owner: Principal = Depends(require_owner),
                         conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    data = await _body(request)
    try:
        alerts.update_channel(conn, cid, data, actor=owner.id)
    except alerts.AlertError as exc:
        raise _http(exc) from None
    return alerts.channel_dict(conn.execute("SELECT * FROM channels WHERE id = ?", (cid,)).fetchone())


@router.post("/alert-channels/{cid}/test", status_code=202, dependencies=[Depends(require_write)],
             summary="Enfileira mensagem de teste (o envio é do passo de entrega; a rota não abre rede)")
def test_channel(cid: int, owner: Principal = Depends(require_owner),
                 conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    try:
        return alerts.test_channel(conn, cid, actor=owner.id)
    except alerts.AlertError as exc:
        raise _http(exc) from None


@router.post("/notify-rules", status_code=201, dependencies=[Depends(require_write)], summary="Criar regra de aviso")
async def create_rule(request: Request, owner: Principal = Depends(require_owner),
                      conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    data = await _body(request)
    try:
        rid = alerts.create_rule(conn, data, actor=owner.id)
    except alerts.AlertError as exc:
        raise _http(exc) from None
    return alerts.rule_dict(conn.execute("SELECT * FROM notify_rules WHERE id = ?", (rid,)).fetchone())


@router.patch("/notify-rules/{rid}", dependencies=[Depends(require_write)], summary="Editar regra de aviso")
async def update_rule(rid: int, request: Request, owner: Principal = Depends(require_owner),
                      conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    data = await _body(request)
    try:
        alerts.update_rule(conn, rid, data, actor=owner.id)
    except alerts.AlertError as exc:
        raise _http(exc) from None
    return alerts.rule_dict(conn.execute("SELECT * FROM notify_rules WHERE id = ?", (rid,)).fetchone())


@router.delete("/notify-rules/{rid}", dependencies=[Depends(require_write)], summary="Remover regra de aviso")
def delete_rule(rid: int, owner: Principal = Depends(require_owner),
                conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    if not alerts.delete_rule(conn, rid, actor=owner.id):
        raise HTTPException(status_code=404, detail="regra não encontrada")
    return {"id": rid, "deleted": True}


@router.put("/alerts/settings", dependencies=[Depends(require_write)],
            summary="Alterar configuração (chaves enviadas, cada uma inteira; silêncio até 24 h)")
async def put_settings(request: Request, owner: Principal = Depends(require_owner),
                       conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    data = await _body(request)
    try:
        return {"effective": alerts.set_settings(conn, data, actor=owner.id)}
    except alerts.AlertError as exc:
        raise _http(exc) from None
