"""Chamar agente no alerta: uma tarefa por alerta, reaberta no clique seguinte."""

from __future__ import annotations

import pytest

from tests.alertkit import raise_alert
from tests.authkit import add_user, local_mode, session_headers  # noqa: F401
from tests.routinekit import clock  # noqa: F401


@pytest.fixture
def hil(client, conn, local_mode):  # noqa: F811
    add_user(conn)
    return session_headers(client)


def test_alert_task_is_created_once_and_reused(client, conn, clock, hil):
    alert = raise_alert(conn, "servico.fora", "critico", summary="contêiner malice-hermes-dashboard fora do ar")
    first = client.post(f"/api/alerts/{alert['id']}/task", headers=hil)
    assert first.status_code == 200, first.text
    body = first.json()
    task = body["task"]
    assert body["created"] is True
    assert task["scope"] == "servidor" and task["status"] == "aberta" and task["priority"] == "alta"
    assert "malice-hermes-dashboard" in task["title"]
    assert "Não reinicie" in task["body"] and f"alerta #{alert['id']}" in task["body"]
    assert body["alert"]["task_id"] == task["id"]

    again = client.post(f"/api/alerts/{alert['id']}/task", headers=hil)
    assert again.status_code == 200
    assert again.json()["created"] is False
    assert again.json()["task"]["id"] == task["id"]
    assert conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 1
    listed = client.get(f"/api/alerts/{alert['id']}").json()
    assert listed["task_id"] == task["id"]


def test_project_alert_opens_a_project_task(client, conn, clock, hil):
    alert = raise_alert(conn, "rotina.falhou", "aviso", summary="a rotina x falhou", project="alpha")
    res = client.post(f"/api/alerts/{alert['id']}/task", headers=hil)
    assert res.status_code == 200, res.text
    task = res.json()["task"]
    assert task["scope"] == "projeto" and task["project"] == "alpha" and task["priority"] == "media"


def test_discarded_task_is_replaced(client, conn, clock, hil):
    alert = raise_alert(conn, summary="disco cheio")
    first = client.post(f"/api/alerts/{alert['id']}/task", headers=hil).json()["task"]
    conn.execute("UPDATE tasks SET status = 'descartada' WHERE id = ?", (first["id"],))
    conn.commit()
    second = client.post(f"/api/alerts/{alert['id']}/task", headers=hil)
    assert second.status_code == 200
    assert second.json()["created"] is True
    assert second.json()["task"]["id"] != first["id"]


def test_unknown_alert_task_is_404(client, hil):
    assert client.post("/api/alerts/999/task", headers=hil).status_code == 404
