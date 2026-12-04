"""Azuis: responsável da tarefa (assigned_to)."""

from __future__ import annotations

from tests.authkit import ALL, add_agent, bearer

NEW = {"scope": "projeto", "project": "alpha", "title": "Tarefa de teste"}


def make(client, **extra):
    r = client.post("/api/tasks", json={**NEW, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_create_with_assignee_change_and_clear(client, conn):
    t = make(client, assigned_to="codex")
    assert t["assigned_to"] == "codex"
    r = client.patch(f"/api/tasks/{t['id']}", json={"assigned_to": "claude"})
    assert r.status_code == 200 and r.json()["assigned_to"] == "claude"
    r = client.patch(f"/api/tasks/{t['id']}", json={"assigned_to": ""})
    assert r.json()["assigned_to"] is None
    msgs = [e["detail_json"] for e in conn.execute("SELECT detail_json FROM task_events WHERE task_id = ?", (t["id"],))]
    assert any("atribuída a codex" in m for m in msgs) and any("atribuída a claude" in m for m in msgs)
    assert any("sem responsável" in m for m in msgs)


def test_default_is_null_and_filter(client):
    a = make(client, assigned_to="gemini")
    b = make(client)
    assert b["assigned_to"] is None
    got = client.get("/api/tasks", params={"assigned_to": "gemini"}).json()["tasks"]
    assert [t["id"] for t in got] == [a["id"]]
    none = client.get("/api/tasks", params={"assigned_to": "none"}).json()["tasks"]
    assert [t["id"] for t in none] == [b["id"]]


def test_registered_agent_is_valid_assignee(client, conn):
    add_agent(conn, "hermes")
    assert make(client, assigned_to="hermes")["assigned_to"] == "hermes"


def test_context_assigned_to_me(client, conn):
    token = add_agent(conn, "claude", [("projetos", "alpha", ALL)])
    mine = make(client, assigned_to="claude")
    other = make(client, assigned_to="codex")
    srv = make(client, scope="servidor", project=None, assigned_to="claude")
    done = make(client, assigned_to="claude")
    client.patch(f"/api/tasks/{done['id']}", json={"status": "feita"})
    r = client.get("/api/agent/context", params={"project": "alpha"}, headers=bearer(token)).json()
    ids = {t["id"] for t in r["assigned_to_me"]}
    assert ids == {mine["id"], srv["id"]}
    assert all(t["assigned_to"] == "claude" for t in r["assigned_to_me"])
    assert other["id"] not in ids
    listed = {t["id"]: t["assigned_to"] for t in r["tasks"]["project"]}
    assert listed[other["id"]] == "codex"


def test_migration_is_idempotent(conn):
    from server.db import connect, migrate

    migrate()
    migrate()
    c = connect()
    cols = [r[1] for r in c.execute("PRAGMA table_info(tasks)")]
    idx = [r[1] for r in c.execute("PRAGMA index_list(tasks)")]
    c.close()
    assert cols.count("assigned_to") == 1 and idx.count("idx_tasks_assigned") == 1


def test_migration_adds_column_to_old_db(tmp_path):
    import sqlite3

    from server.db import migrate

    path = str(tmp_path / "old.db")
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, scope TEXT, project_id INTEGER, code TEXT, title TEXT, "
              "status TEXT NOT NULL DEFAULT 'aberta', priority TEXT, body TEXT NOT NULL DEFAULT '', depends_on TEXT, "
              "proposed_by TEXT, origin TEXT, source_hash TEXT, created_at TEXT, updated_at TEXT, completed_at TEXT)")
    c.commit()
    c.close()
    migrate(path)
    migrate(path)
    c = sqlite3.connect(path)
    assert "assigned_to" in [r[1] for r in c.execute("PRAGMA table_info(tasks)")]
    assert "idx_tasks_assigned" in [r[1] for r in c.execute("PRAGMA index_list(tasks)")]
    c.close()
