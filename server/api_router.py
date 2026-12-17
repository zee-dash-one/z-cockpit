"""Private dashboard API. Never echo body validation errors, even on malformed secrets."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from server.api_secrets import reveal_refusal
from server.auth import require_principal
from server.deps import get_conn, require_write
from server.router_admin import RADAR, catalog_snapshot, radar_alerts
from server.router_service import manager, ensure, field


def owner(
    request: Request,
    response: Response,
    principal=Depends(require_principal),
    conn=Depends(get_conn),
):
    if reveal_refusal(principal, request, conn):
        raise HTTPException(403, "Exige sessão local própria do Hil.")
    response.headers["Cache-Control"] = "no-store"
    if request.method != "GET":
        require_write()


async def payload(request: Request):
    try:
        ensure(
            request.headers.get("content-type", "").split(";")[0] == "application/json"
        )
        ensure(len(await request.body()) <= 65536)
        body = await request.json()
        ensure(isinstance(body, dict))
        return body
    except (ValueError, UnicodeError):
        raise HTTPException(422, "JSON inválido.") from None


router = APIRouter(prefix="/api/9router", dependencies=[Depends(owner)])


@router.get("")
def read(conn=Depends(get_conn)):
    with manager.lock:
        if manager.client.cookie:
            try:
                return manager.snapshot(conn, catalog_snapshot())[0]
            except HTTPException:
                if manager.client.cookie:
                    raise
        return dict(
            connected=False,
            alerts=radar_alerts(),
            detail="Conecte o painel para iniciar o monitoramento.",
            radar_url=RADAR,
        )


@router.post("/connect")
def login(body=Depends(payload)):
    with manager.lock:
        manager.client.call(
            "auth/login", "POST", dict(password=field(body, "password", r".{1,1024}"))
        )
        manager.error = ""
    return {"ok": True}


@router.post("/disconnect")
def disconnect():
    with manager.lock:
        manager.client.cookie = ""
    return {"ok": True}


@router.post("/combos")
@router.patch("/combos/{identifier}")
def save(identifier: str = "", body=Depends(payload), conn=Depends(get_conn)):
    with manager.lock:
        if identifier:
            field({"id": identifier}, "id", r"[a-zA-Z0-9_-]+")
        manager.save_combo(conn, body, identifier)
    return {"ok": True}


@router.patch("/providers/{identifier}/{operation}")
def account(
    identifier: str, operation: str, body=Depends(payload), conn=Depends(get_conn)
):
    field({"id": identifier}, "id", r"[a-zA-Z0-9_-]+")
    ensure(operation in ("checks", "token"))
    with manager.lock:
        manager.provider(conn, identifier, operation, body)
    return {"ok": True}


@router.post("/providers")
@router.post("/models")
def add(request: Request, body=Depends(payload)):
    with manager.lock:
        manager.add(request.url.path.split("/")[-1], body)
    return {"ok": True}


@router.post("/models/test")
def test(body=Depends(payload), conn=Depends(get_conn)):
    with manager.lock:
        overview, _ = manager.snapshot(conn, catalog_snapshot())
        model = next(
            (
                m
                for m in overview["models"]
                if m["id"] == body.get("model")
                and body.get("provider_id", m["account"]) == m["account"]
            ),
            None,
        )
        return manager.probe(conn, model)
