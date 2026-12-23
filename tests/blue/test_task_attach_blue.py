"""Azuis: anexar tarefa simples já existente como subtarefa, sem trocar o código."""

from __future__ import annotations

NEW = {"scope": "projeto", "project": "alpha", "title": "Tarefa de teste"}


def make(client, **extra):
    r = client.post("/api/tasks", json={**NEW, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def attach(client, child, parent):
    return client.patch(f"/api/tasks/{child['id']}", json={"parent": parent["code"]})


def test_attach_keeps_code_and_depends_on(client):
    parent = make(client, title="Cadeia 10-15")
    a = make(client, title="Passo 10", code="10")
    b = make(client, title="Passo 11", code="11", depends_on=["10"])
    ra, rb = attach(client, a, parent), attach(client, b, parent)
    assert ra.status_code == 200, ra.text
    assert rb.status_code == 200, rb.text
    got_a, got_b = ra.json(), rb.json()
    assert got_a["code"] == "10" and got_b["code"] == "11"
    assert got_a["parent"] == parent["code"] and got_b["parent_id"] == parent["id"]
    assert got_a["depends_on"] == [] and got_b["depends_on"] == ["10"]
    mother = client.get(f"/api/tasks/{parent['id']}").json()
    assert mother["kind"] == "complexa"
    assert [s["code"] for s in mother["subtasks"]] == ["10", "11"]


def test_parallel_branches_keep_their_own_depends_on(client):
    chain_a = make(client, title="Cadeia 16-17")
    chain_b = make(client, title="Cadeia 18-20")
    t15 = make(client, title="Passo 15", code="15")
    t16 = make(client, title="Passo 16", code="16", depends_on=["15"])
    t17 = make(client, title="Passo 17", code="17", depends_on=["16"])
    t18 = make(client, title="Passo 18", code="18", depends_on=["15"])
    t19 = make(client, title="Passo 19", code="19", depends_on=["18"])
    for child, parent in ((t16, chain_a), (t17, chain_a), (t18, chain_b), (t19, chain_b)):
        r = attach(client, child, parent)
        assert r.status_code == 200, r.text
        assert r.json()["code"] == child["code"]
        assert r.json()["depends_on"] == child["depends_on"]
    assert client.get(f"/api/tasks/{t18['id']}").json()["depends_on"] == ["15"]
    assert "16" not in client.get(f"/api/tasks/{t18['id']}").json()["depends_on"]
    assert "17" not in client.get(f"/api/tasks/{t19['id']}").json()["depends_on"]
    # 15 feita libera 16 e 18 em paralelo; 19 ainda espera 18.
    client.patch(f"/api/tasks/{t15['id']}", json={"status": "feita"})
    ready_16 = client.post(f"/api/tasks/{t16['id']}/dispatch", json={"agent": "codex", "tier": "light"})
    ready_18 = client.post(f"/api/tasks/{t18['id']}/dispatch", json={"agent": "codex", "tier": "light"})
    blocked_19 = client.post(f"/api/tasks/{t19['id']}/dispatch", json={"agent": "codex", "tier": "light"})
    assert ready_16.status_code == 201, ready_16.text
    assert ready_18.status_code == 201, ready_18.text
    assert blocked_19.status_code == 409


def test_attach_to_simple_parent_makes_it_complex(client):
    parent = make(client, title="Ainda simples")
    child = make(client, title="Filha", code="21")
    assert parent["kind"] == "tarefa"
    r = attach(client, child, parent)
    assert r.status_code == 200, r.text
    assert client.get(f"/api/tasks/{parent['id']}").json()["kind"] == "complexa"


def test_closed_parent_refuses_attach(client):
    parent = make(client, title="Complexa")
    first = make(client, title="Já filha")
    assert attach(client, first, parent).status_code == 200
    client.patch(f"/api/tasks/{first['id']}", json={"status": "feita"})
    assert client.get(f"/api/tasks/{parent['id']}").json()["status"] == "feita"
    late = make(client, title="Tardia", code="30")
    r = attach(client, late, parent)
    assert r.status_code == 409
    discarded = make(client, title="Descartada", code="32")
    client.patch(f"/api/tasks/{discarded['id']}", json={"status": "descartada"})
    other = make(client, title="Outra", code="31")
    assert attach(client, other, discarded).status_code == 409


def test_one_level_subtask_cannot_become_parent(client):
    parent = make(client, title="Complexa")
    child = make(client, title="Filha", code="40")
    assert attach(client, child, parent).status_code == 200
    grandchild = make(client, title="Neta", code="41")
    r = attach(client, grandchild, child)
    assert r.status_code == 422


def test_task_with_subtasks_cannot_be_attached(client):
    mother = make(client, title="Já complexa")
    child = make(client, title="Filha")
    assert attach(client, child, mother).status_code == 200
    other = make(client, title="Outra mãe")
    r = attach(client, mother, other)
    assert r.status_code == 422
    assert client.get(f"/api/tasks/{mother['id']}").json()["parent_id"] is None


def test_attach_syncs_parent_status(client):
    parent = make(client, title="Cadeia")
    done = make(client, title="Já feita", code="50")
    client.patch(f"/api/tasks/{done['id']}", json={"status": "feita"})
    r = attach(client, done, parent)
    assert r.status_code == 200, r.text
    mother = client.get(f"/api/tasks/{parent['id']}").json()
    assert mother["status"] == "feita" and mother["progress"]["done"] == 1
