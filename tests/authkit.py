"""Apoio dos testes de autenticação: modo local, relógio falso, usuários, agentes e cookie."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from server.auth import cli as auth_cli
from server.auth import clock

PASSWORD = "correct horse battery"
ORIGIN = {"Origin": "http://testserver"}
SECURE_STUB = "i-know-this-is-insecure"


class FakeClock:
    def __init__(self):
        self.t = datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc)

    def now(self):
        return self.t

    def advance(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def fake_clock(monkeypatch):
    fc = FakeClock()
    monkeypatch.setattr(clock, "now", fc.now)
    return fc


@pytest.fixture
def local_mode(monkeypatch):
    """Troca o provedor para `local` (o conftest usa stub)."""
    monkeypatch.setenv("COCKPIT_AUTH_MODE", "local")
    monkeypatch.delenv("COCKPIT_AUTH_STUB_ACK", raising=False)


def add_user(conn, username="hil", password=PASSWORD):
    auth_cli.set_password(conn, username, password)


def cookie_of(resp) -> str | None:
    """Token do Set-Cookie (o TestClient é http e não reenvia cookie Secure sozinho)."""
    for raw in resp.headers.get_list("set-cookie"):
        if raw.startswith("zc_session="):
            value = raw.split(";", 1)[0].split("=", 1)[1]
            return value or None
    return None


def cookie_header(token: str) -> dict:
    return {"Cookie": f"zc_session={token}"}


def do_login(client, username="hil", password=PASSWORD, headers=ORIGIN):
    return client.post("/api/auth/login", json={"username": username, "password": password}, headers=headers)


def session_headers(client, username="hil", password=PASSWORD) -> dict:
    """Entra e devolve os headers (cookie e Origin) para escrever como esse humano."""
    r = do_login(client, username, password)
    assert r.status_code == 200, r.text
    return {**cookie_header(cookie_of(r)), **ORIGIN}


def add_agent(conn, slug="claude", grants=()):
    """Cadastra agente direto no banco. grants: [(scope, project_slug|None, [ações])]. Devolve o token."""
    from server.api_agents import _new_token

    token, digest = _new_token()
    cur = conn.execute("INSERT INTO agents (slug, name, token_hash) VALUES (?, ?, ?)", (slug, slug.title(), digest))
    for scope, project, actions in grants:
        pid = None
        if project:
            pid = conn.execute("SELECT id FROM projects WHERE slug = ?", (project,)).fetchone()["id"]
        conn.execute("INSERT INTO agent_grants (agent_id, project_id, granted_by, scope, actions) VALUES (?,?,?,?,?)",
                     (cur.lastrowid, pid, "hil", scope, json.dumps(actions)))
    conn.commit()
    return token


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


ALL = ["criar", "concluir", "editar"]
