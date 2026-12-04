"""Vermelhos: ataques ao responsável da tarefa."""

from __future__ import annotations

import pytest

from tests.authkit import ALL, add_agent, bearer

NEW = {"scope": "projeto", "project": "alpha", "title": "Tarefa de teste"}


def make(client, headers=None, **extra):
    return client.post("/api/tasks", json={**NEW, **extra}, headers=headers or {})


def test_unknown_agent_422(client):
    r = make(client, assigned_to="fantasma")
    assert r.status_code == 422 and "agente desconhecido" in r.text


def test_revoked_agent_422(client, conn):
    add_agent(conn, "velho")
    conn.execute("UPDATE agents SET revoked_at = datetime('now') WHERE slug = 'velho'")
    conn.commit()
    t = make(client).json()
    r = client.patch(f"/api/tasks/{t['id']}", json={"assigned_to": "velho"})
    assert r.status_code == 422 and "agente desconhecido" in r.text


@pytest.mark.parametrize("bad", ["../etc", "a b", "cla\x00ude", "x" * 200, " claude", "claude ", "CLAUDE", "a/b"])
def test_malformed_slug_422(client, bad):
    assert make(client, assigned_to=bad).status_code == 422
    t = make(client).json()
    assert client.patch(f"/api/tasks/{t['id']}", json={"assigned_to": bad}).status_code == 422
    assert client.get(f"/api/tasks/{t['id']}").json()["assigned_to"] is None


def test_extra_field_422(client):
    assert make(client, responsavel="claude").status_code == 422
    t = make(client).json()
    assert client.patch(f"/api/tasks/{t['id']}", json={"assignee": "claude"}).status_code == 422


def test_agent_without_editar_cannot_assign_403(client, conn):
    token = add_agent(conn, "claude", [("projetos", "alpha", ["criar", "concluir"])])
    t = make(client).json()
    r = client.patch(f"/api/tasks/{t['id']}", json={"assigned_to": "claude"}, headers=bearer(token))
    assert r.status_code == 403
    r = make(client, headers=bearer(token), assigned_to="claude")
    assert r.status_code == 403
    assert client.get(f"/api/tasks/{t['id']}").json()["assigned_to"] is None


def test_agent_without_any_grant_cannot_self_assign(client, conn):
    token = add_agent(conn, "claude", [])
    t = make(client).json()
    r = client.patch(f"/api/tasks/{t['id']}", json={"assigned_to": "claude"}, headers=bearer(token))
    assert r.status_code == 403


def test_agent_with_editar_can_assign(client, conn):
    token = add_agent(conn, "claude", [("projetos", "alpha", ALL)])
    t = make(client).json()
    r = client.patch(f"/api/tasks/{t['id']}", json={"assigned_to": "claude"}, headers=bearer(token))
    assert r.status_code == 200 and r.json()["assigned_to"] == "claude"


def test_actor_header_mismatch_403(client, conn):
    token = add_agent(conn, "claude", [("projetos", "alpha", ALL)])
    t = make(client).json()
    r = client.patch(f"/api/tasks/{t['id']}", json={"assigned_to": "claude"},
                     headers={**bearer(token), "X-Actor": "hil"})
    assert r.status_code == 403
    assert client.get(f"/api/tasks/{t['id']}").json()["assigned_to"] is None


def test_context_without_token_does_not_leak(client, conn):
    make(client, assigned_to="claude")
    r = client.get("/api/agent/context", params={"project": "alpha"})
    assert r.status_code == 200 and "assigned_to_me" not in r.json()
