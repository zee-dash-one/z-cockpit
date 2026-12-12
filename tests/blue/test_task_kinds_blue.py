"""Azuis: três tipos de tarefa (simples, complexa com subtarefas em sequência, recorrente ligada a uma rotina)."""

from __future__ import annotations

from server import routine_dispatch as rd
from server import routines

NEW = {"scope": "projeto", "project": "alpha", "title": "Tarefa de teste"}


def make(client, **extra):
    r = client.post("/api/tasks", json={**NEW, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def sub(client, parent, title, **extra):
    return make(client, title=title, parent=parent["code"], **extra)


def test_default_kind_is_simple(client):
    t = make(client)
    assert t["kind"] == "tarefa" and t["parent_id"] is None and t["routine_id"] is None


def test_subtasks_make_the_parent_complex_and_chain_in_order(client):
    parent = make(client, title="Complexa")
    a, b, c = (sub(client, parent, n) for n in ("passo A", "passo B", "passo C"))
    assert [a["code"], b["code"], c["code"]] == [f"{parent['code']}.01", f"{parent['code']}.02", f"{parent['code']}.03"]
    assert a["depends_on"] == [] and b["depends_on"] == [a["code"]] and c["depends_on"] == [b["code"]]
    got = client.get(f"/api/tasks/{parent['id']}").json()
    assert got["kind"] == "complexa"
    assert got["progress"] == {"total": 3, "done": 0, "next": {"id": a["id"], "code": a["code"], "title": "passo A"}}
    assert [s["code"] for s in got["subtasks"]] == [a["code"], b["code"], c["code"]]
    assert client.get(f"/api/tasks/{b['id']}").json()["parent"] == parent["code"]


def test_parent_status_follows_the_subtasks(client):
    parent = make(client, title="Complexa")
    a, b = sub(client, parent, "Passo A"), sub(client, parent, "Passo B")
    st = lambda: client.get(f"/api/tasks/{parent['id']}").json()["status"]
    assert st() == "aberta"
    client.patch(f"/api/tasks/{a['id']}", json={"status": "em_andamento"})
    assert st() == "em_andamento"
    client.patch(f"/api/tasks/{a['id']}", json={"status": "feita"})
    assert st() == "em_andamento"
    got = client.get(f"/api/tasks/{parent['id']}").json()
    assert got["progress"]["done"] == 1 and got["progress"]["next"]["code"] == b["code"]
    client.patch(f"/api/tasks/{b['id']}", json={"status": "feita"})
    done = client.get(f"/api/tasks/{parent['id']}").json()
    assert done["status"] == "feita" and done["completed_at"] and done["progress"]["next"] is None


def test_discarded_subtask_does_not_block_the_parent(client):
    parent = make(client, title="Complexa")
    a, b = sub(client, parent, "Passo A"), sub(client, parent, "Passo B")
    client.patch(f"/api/tasks/{a['id']}", json={"status": "feita"})
    client.patch(f"/api/tasks/{b['id']}", json={"status": "descartada"})
    assert client.get(f"/api/tasks/{parent['id']}").json()["status"] == "feita"


def test_only_one_level_and_not_under_recurring(client):
    parent = make(client, title="Complexa")
    child = sub(client, parent, "Passo A")
    r = client.post("/api/tasks", json={**NEW, "title": "neta", "parent": child["code"]})
    assert r.status_code == 422
    rec = make(client, title="Recorrente", kind="recorrente")
    assert client.post("/api/tasks", json={**NEW, "title": "xxx", "parent": rec["code"]}).status_code == 422
    assert client.post("/api/tasks", json={**NEW, "title": "xxx", "parent": "nao-existe"}).status_code == 404
    assert client.post("/api/tasks", json={**NEW, "title": "xxx", "kind": "recorrente", "parent": parent["code"]}).status_code == 422


def test_closed_complex_task_takes_no_new_subtask(client):
    parent = make(client, title="Complexa")
    a = sub(client, parent, "Passo A")
    client.patch(f"/api/tasks/{a['id']}", json={"status": "feita"})
    r = client.post("/api/tasks", json={**NEW, "title": "tardia", "parent": parent["code"]})
    assert r.status_code == 409


def test_filters_by_kind_and_parent(client):
    simple = make(client, title="Simples")
    parent = make(client, title="Complexa")
    a = sub(client, parent, "Passo A")
    ids = lambda **p: sorted(t["id"] for t in client.get("/api/tasks", params=p).json()["tasks"])
    assert ids(kind="complexa") == [parent["id"]]
    assert ids(parent=parent["code"]) == [a["id"]]
    assert simple["id"] in ids(kind="tarefa")


def test_complex_task_is_not_dispatched_and_order_is_enforced(client):
    parent = make(client, title="Complexa")
    a, b = sub(client, parent, "Passo A"), sub(client, parent, "Passo B")
    r = client.post(f"/api/tasks/{parent['id']}/dispatch", json={"agent": "codex", "tier": "light"})
    assert r.status_code == 409 and a["code"] in r.json()["detail"]
    r = client.post(f"/api/tasks/{b['id']}/dispatch", json={"agent": "codex", "tier": "light"})
    assert r.status_code == 409 and "fora de ordem" in r.json()["detail"]


def test_cron_dispatcher_takes_only_the_ready_subtask(client, conn):
    parent = make(client, title="Complexa", assigned_to="codex")
    a = sub(client, parent, "Passo A", assigned_to="codex")
    b = sub(client, parent, "Passo B", assigned_to="codex")
    rec = make(client, title="Recorrente", kind="recorrente", assigned_to="codex")
    picked = {r["id"] for r in conn.execute(
        "SELECT t.id FROM tasks t WHERE t.status = 'aberta' AND t.assigned_to IS NOT NULL AND t.kind = 'tarefa'")}
    assert picked == {a["id"], b["id"]} and parent["id"] not in picked and rec["id"] not in picked
    assert rd._deps_done(conn, conn.execute("SELECT * FROM tasks WHERE id = ?", (a["id"],)).fetchone())
    assert not rd._deps_done(conn, conn.execute("SELECT * FROM tasks WHERE id = ?", (b["id"],)).fetchone())


def test_recurring_task_links_to_a_routine(client, conn):
    conn.execute("INSERT INTO routines (name, description, owner, trigger_kind, trigger_expr, timezone, action_kind, "
                 "action_params_json, enabled, created_by, created_at, updated_at) VALUES ('reset-cotas', 'zera cotas', 'servidor', 'cron', '5 0 * * *', "
                 "'America/Sao_Paulo', 'despachar_tarefas', '{}', 1, 'hil', '2026-12-12T00:00:00Z', '2026-12-12T00:00:00Z')")
    conn.commit()
    rec = make(client, title="Zerar cotas", kind="recorrente", routine="reset-cotas")
    assert rec["routine_id"] and rec["routine"]["name"] == "reset-cotas"
    assert rec["routine"]["trigger"]["expr"] == "5 0 * * *" and rec["routine"]["enabled"] is True
    assert client.patch(f"/api/tasks/{rec['id']}", json={"routine": ""}).json()["routine_id"] is None
    assert client.patch(f"/api/tasks/{rec['id']}", json={"routine": "reset-cotas"}).json()["routine"]["name"] == "reset-cotas"
    assert client.post("/api/tasks", json={**NEW, "title": "xxx", "kind": "recorrente", "routine": "nao-existe"}).status_code == 404
    simple = make(client, title="Simples")
    assert client.patch(f"/api/tasks/{simple['id']}", json={"routine": "reset-cotas"}).status_code == 422
    assert client.post("/api/tasks", json={**NEW, "title": "yyy", "routine": "reset-cotas"}).status_code == 422
