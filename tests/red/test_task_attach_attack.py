"""Vermelhos: anexar subtarefa recusa abuso, troca de código e fila única forçada."""

from __future__ import annotations

import pytest

from tests.authkit import add_agent, bearer

NEW = {"scope": "projeto", "project": "alpha", "title": "Tarefa de teste"}


def make(client, **extra):
    r = client.post("/api/tasks", json={**NEW, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_patch_parent_is_accepted_field_not_extra_forbidden(client):
    parent = make(client, title="Mãe")
    child = make(client, title="Filha", code="10")
    r = client.patch(f"/api/tasks/{child['id']}", json={"parent": parent["code"]})
    assert r.status_code != 422 or "extra_forbidden" not in r.text
    assert r.status_code == 200, r.text


def test_kind_still_forbidden_on_patch(client):
    t = make(client)
    r = client.patch(f"/api/tasks/{t['id']}", json={"kind": "complexa"})
    assert r.status_code == 422


@pytest.mark.parametrize("bad", ["", "nao-existe", "../10", "10;drop", "x" * 80])
def test_bad_parent_code_refused(client, bad):
    child = make(client, title="Filha", code="11")
    r = client.patch(f"/api/tasks/{child['id']}", json={"parent": bad})
    assert r.status_code in (404, 422)
    assert client.get(f"/api/tasks/{child['id']}").json()["parent_id"] is None
    assert client.get(f"/api/tasks/{child['id']}").json()["code"] == "11"


def test_cannot_attach_across_projects(client):
    parent = make(client, title="Mãe alpha")
    foreign = client.post("/api/tasks", json={"scope": "projeto", "project": "beta", "title": "Filha beta", "code": "10"})
    assert foreign.status_code == 201, foreign.text
    r = client.patch(f"/api/tasks/{foreign.json()['id']}", json={"parent": parent["code"]})
    assert r.status_code == 404
    assert client.get(f"/api/tasks/{foreign.json()['id']}").json()["parent_id"] is None


def test_cannot_attach_across_scopes(client):
    parent = make(client, title="Mãe projeto")
    server = client.post("/api/tasks", json={"scope": "servidor", "title": "Tarefa servidor"})
    assert server.status_code == 201, server.text
    r = client.patch(f"/api/tasks/{server.json()['id']}", json={"parent": parent["code"]})
    assert r.status_code == 404
    assert client.get(f"/api/tasks/{server.json()['id']}").json()["parent_id"] is None


def test_cannot_attach_self(client):
    t = make(client, title="Sozinha", code="12")
    r = client.patch(f"/api/tasks/{t['id']}", json={"parent": t["code"]})
    assert r.status_code == 422
    assert client.get(f"/api/tasks/{t['id']}").json()["parent_id"] is None


def test_cannot_attach_recurring(client):
    parent = make(client, title="Mãe")
    rec = make(client, title="Recorrente", kind="recorrente")
    r = client.patch(f"/api/tasks/{rec['id']}", json={"parent": parent["code"]})
    assert r.status_code == 422
    under = make(client, title="Filha", code="13")
    assert client.patch(f"/api/tasks/{under['id']}", json={"parent": rec["code"]}).status_code == 422


def test_cannot_reparent_existing_subtask(client):
    a = make(client, title="Mãe A")
    b = make(client, title="Mãe B")
    child = make(client, title="Filha", code="14")
    assert client.patch(f"/api/tasks/{child['id']}", json={"parent": a["code"]}).status_code == 200
    r = client.patch(f"/api/tasks/{child['id']}", json={"parent": b["code"]})
    assert r.status_code == 409
    assert client.get(f"/api/tasks/{child['id']}").json()["parent"] == a["code"]


def test_agent_without_editar_cannot_attach(client, conn):
    token = add_agent(conn, "claude", [("projetos", "alpha", ["criar", "concluir"])])
    parent = make(client, title="Mãe")
    child = make(client, title="Filha", code="15")
    r = client.patch(f"/api/tasks/{child['id']}", json={"parent": parent["code"]}, headers=bearer(token))
    assert r.status_code == 403
    assert client.get(f"/api/tasks/{child['id']}").json()["parent_id"] is None


def test_attach_does_not_rewrite_code_to_mother_nn(client):
    parent = make(client, title="Mãe")
    child = make(client, title="Filha", code="10")
    r = client.patch(f"/api/tasks/{child['id']}", json={"parent": parent["code"]})
    assert r.status_code == 200, r.text
    assert r.json()["code"] == "10"
    assert not r.json()["code"].startswith(parent["code"] + ".")
