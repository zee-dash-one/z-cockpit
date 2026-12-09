"""PRDs: uma fonte só (.docs/fonte-unica.md). Um PRD é um doc do `.docs/` com a tag `prd` no cabeçalho; o cockpit lê o
índice do zk. A tabela `project_docs` e as rotas de versão deixaram de existir."""

from __future__ import annotations

import json
import sqlite3

import pytest

from server import db as dbmod


def add_doc(conn, project_id, doc_id, title, tags, parent=None, path=None, status="draft"):
    conn.execute(
        "INSERT INTO knowledge_docs (project_id, kind, path, title, seen_at, doc_id, doc_kind, summary, tags_json, parent_id, status, "
        "updated, tokens) VALUES (?, 'doc', ?, ?, 'x', ?, 'plan', ?, ?, ?, ?, '2026-12-09', 100)",
        (project_id, path or f".docs/{doc_id}.md", title, doc_id, f"resumo de {title}", json.dumps(tags), parent, status))
    conn.commit()


@pytest.fixture
def prds(conn, pid):
    a = pid["alpha"]
    add_doc(conn, a, "alpha.prd", "PRD do Alpha", ["alpha", "prd"], path=".docs/prd.md")
    add_doc(conn, a, "alpha.prd.visao", "Visão", ["prd", "visao"], parent="alpha.prd", path=".docs/prd/visao.md")
    add_doc(conn, a, "alpha.prd.telas", "Telas", ["telas"], parent="alpha.prd", path=".docs/prd/telas.md")
    add_doc(conn, a, "alpha.guia", "Guia comum", ["guia"], path=".docs/guia.md")
    add_doc(conn, pid["beta"], "beta.prd-bots", "PRD dos bots", ["prd"], path=".docs/prd-bots.md", status="stable")
    return pid


def test_the_list_has_the_prd_roots_of_the_project_and_nothing_else(client, prds):
    body = client.get("/api/projects/alpha/prds").json()
    assert body["project"] == "alpha"
    assert [p["id"] for p in body["prds"]] == ["alpha.prd"], "sections of a PRD and ordinary docs are not PRDs of their own"
    p = body["prds"][0]
    assert (p["title"], p["path"], p["status"], p["sections"]) == ("PRD do Alpha", ".docs/prd.md", "draft", 2)
    assert [x["id"] for x in client.get("/api/projects/beta/prds").json()["prds"]] == ["beta.prd-bots"]
    assert client.get("/api/projects/gamma/prds").json()["prds"] == []
    assert client.get("/api/projects/nope/prds").status_code == 404


def test_the_agent_context_carries_the_prds_from_the_docs(client, prds):
    ctx = client.get("/api/agent/context?project=alpha", headers={"X-Actor": "hil"}).json()
    assert [p["id"] for p in ctx["prds"]] == ["alpha.prd"]
    assert "docs" not in ctx


def test_the_version_routes_are_gone(client, prds):
    assert client.get("/api/projects/alpha/docs").status_code == 404
    assert client.post("/api/projects/alpha/docs", json={"kind": "prd", "title": "PRD", "body": "texto longo o bastante"}).status_code in (404, 405)


def _legacy(tmp_path, rows):
    c = sqlite3.connect(tmp_path / "old.db")
    c.row_factory = sqlite3.Row
    c.executescript("CREATE TABLE project_docs (id INTEGER PRIMARY KEY, project_id INTEGER, kind TEXT, title TEXT, version INTEGER, "
                    "status TEXT, body TEXT, created_by TEXT);")
    for i in range(rows):
        c.execute("INSERT INTO project_docs (project_id, kind, title, version, status, body, created_by) VALUES (1, 'prd', 'x', ?, 'vigente', 'b', 'hil')", (i + 1,))
    c.commit()
    return c


def test_the_old_table_is_dropped_when_empty_and_kept_when_it_has_data(tmp_path):
    empty = _legacy(tmp_path, 0)
    dbmod._drop_old_tables(empty)
    assert not empty.execute("SELECT 1 FROM sqlite_master WHERE name = 'project_docs'").fetchone()
    (tmp_path / "old.db").unlink()
    full = _legacy(tmp_path, 2)
    dbmod._drop_old_tables(full)
    assert full.execute("SELECT COUNT(*) FROM project_docs").fetchone()[0] == 2, "data is never dropped"
