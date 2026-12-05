"""Segredos do projeto: espelho de metadados do zvault e reveal de dev/homol. Ver z-vault/.docs/cofre.md.

- GET  /api/projects/{slug}/secrets: metadados (presença, idade, último uso, rotação) e os últimos acessos. Sem valor.
- POST /api/projects/{slug}/secrets/{id}/reveal: devolve UM valor de `dev` ou `homol`, só para o dono humano `hil`
  com sessão do provedor `local` (não stub, não token de agente, não sessão emprestada por `grant-session`).
  `homol` exige `confirm` igual ao nome da chave. `prod` é sempre 403 com a instrução de CLI (`zvault get`).
  Todo pedido que chega a um segredo grava `secret_access` (ator, ação, resultado, hora), nunca o valor.

Não existe rota de rotação, escrita ou apagar valor: rotação é só `zvault rotate` no terminal.
"""

from __future__ import annotations

import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from server import derive, thresholds, vault_client
from server.auth import Principal, require_principal
from server.auth import settings as auth_settings
from server.auth.core import optional_principal
from server.auth.local import _session_token, sha256_hex
from server.collectors import iso
from server.config import zvault_socket, zvault_token_file
from server.deps import get_conn, project_row

router = APIRouter(prefix="/api", tags=["segredos"])

NO_STORE = {"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"}
REVEAL_POLICY = {"dev": "yes", "homol": "confirm", "prod": "cli"}
CLIPBOARD_TTL_S = 30
ACCESS_LIMIT = 20
LOAN_USER_AGENT = "grant-session"     # sessão emprestada a agente (server/auth/cli.py: grant_session)


def cli_command(slug: str, env: str, key: str) -> str:
    return f"zvault get {slug} {env} {key}"


def _is_loaned_session(request: Request, conn: sqlite3.Connection) -> bool:
    token = _session_token(request)
    if token is None:
        return True       # sem cookie de sessão não há humano local
    row = conn.execute("SELECT ip, user_agent FROM sessions WHERE id_hash = ?", (sha256_hex(token),)).fetchone()
    return row is None or row["user_agent"] == LOAN_USER_AGENT or row["ip"] == "cli"


def reveal_refusal(principal: Optional[Principal], request: Request, conn: sqlite3.Connection) -> Optional[str]:
    """Motivo para recusar o reveal a este principal, ou None se pode. Só o `hil` humano, com sessão local própria."""
    if principal is None:
        return "revelar exige entrar no cockpit"
    if principal.kind != "human" or not principal.is_owner:
        return "só o Hil revela segredo"
    if auth_settings.mode() != "local" or principal.via != "local":
        return "revelar exige autenticação local (o modo stub não é autenticação)"
    if _is_loaned_session(request, conn):
        return "sessão emprestada não revela segredo"
    return None


def _record(conn: sqlite3.Connection, secret_id: int, actor: str, result: str) -> None:
    conn.execute("INSERT INTO secret_access (secret_id, actor, action, result) VALUES (?, ?, 'reveal', ?)",
                 (secret_id, actor[:80], result))
    conn.commit()


@router.get("/projects/{slug}/secrets", summary="Segredos do projeto (só metadados)")
def project_secrets(slug: str, request: Request, response: Response, conn: sqlite3.Connection = Depends(get_conn),
                    principal: Optional[Principal] = Depends(optional_principal)) -> dict:
    p = project_row(conn, slug)
    now = derive._utcnow()
    states = derive.collector_states(conn, now)
    th = thresholds.load(conn)
    vs = derive.vault_status(conn, states)
    items = derive.secret_items(conn, now, th, p["id"])
    refusal = reveal_refusal(principal, request, conn)
    for i in items:
        i["reveal"] = REVEAL_POLICY[i["env"]]
        if i["env"] == "prod":
            i["cli"] = cli_command(p["slug"], i["env"], i["key"])
    access = conn.execute(
        "SELECT a.ts, a.actor, a.action, a.result, s.env, s.key FROM secret_access a JOIN secrets s ON s.id = a.secret_id "
        "WHERE s.project_id = ? ORDER BY a.id DESC LIMIT ?", (p["id"], ACCESS_LIMIT)).fetchall()
    response.headers.update(NO_STORE)
    return {"sampled_at": iso(now), "project": p["slug"], "vault": vs,
            "signal": derive.secrets_signal(conn, p["id"], now, states, th, vs),
            "items": items, "access": [dict(a) for a in access],
            "can_reveal": refusal is None, "reveal_refusal": refusal, "clipboard_ttl_s": CLIPBOARD_TTL_S}


class RevealBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: Optional[str] = Field(default=None, max_length=64)


@router.post("/projects/{slug}/secrets/{secret_id}/reveal", summary="Revela um valor de dev/homol (só o Hil, sessão local)")
def reveal(slug: str, secret_id: int, request: Request, response: Response, body: Optional[RevealBody] = None,
           principal: Principal = Depends(require_principal), conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    p = project_row(conn, slug)
    row = conn.execute("SELECT id, env, key, provider, present FROM secrets WHERE id = ? AND project_id = ?",
                       (secret_id, p["id"])).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="segredo não encontrado neste projeto", headers=NO_STORE)
    actor = f"{principal.kind}:{principal.id}"
    if row["env"] == "prod":
        _record(conn, row["id"], actor, "denied")
        raise HTTPException(status_code=403, headers=NO_STORE, detail=(
            "prod não é revelado no navegador; no terminal: " + cli_command(p["slug"], "prod", row["key"])))
    refusal = reveal_refusal(principal, request, conn)
    if refusal:
        _record(conn, row["id"], actor, "denied")
        raise HTTPException(status_code=403, detail=refusal, headers=NO_STORE)
    if row["env"] == "homol" and (body is None or body.confirm != row["key"]):
        raise HTTPException(status_code=409, headers=NO_STORE,
                            detail="homol exige confirmação: digite o nome da chave para revelar")
    if row["provider"] != "zvault" or row["present"] != 1:
        _record(conn, row["id"], actor, "error")
        raise HTTPException(status_code=409, detail="segredo ausente no cofre", headers=NO_STORE)
    try:
        token = vault_client.read_token(zvault_token_file())
    except vault_client.VaultClientError as exc:
        _record(conn, row["id"], actor, "error")
        raise HTTPException(status_code=503, detail=str(exc), headers=NO_STORE) from None
    try:
        value = vault_client.get(zvault_socket(), token, p["slug"], row["env"], row["key"])
    except vault_client.VaultClientError as exc:
        _record(conn, row["id"], actor, "error")
        code = 423 if isinstance(exc, vault_client.VaultLocked) else 404 if isinstance(exc, vault_client.VaultNotFound) else 503
        raise HTTPException(status_code=code, detail=str(exc), headers=NO_STORE) from None
    finally:
        del token
    _record(conn, row["id"], actor, "ok")
    response.headers.update(NO_STORE)
    return {"env": row["env"], "key": row["key"], "value": value, "clipboard_ttl_s": CLIPBOARD_TTL_S}
