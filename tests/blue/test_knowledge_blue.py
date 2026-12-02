"""Azuis da tarefa 04 (Conhecimento): coletor knowledge e GET /api/knowledge."""

from __future__ import annotations

import os
from datetime import timedelta

import pytest

from server import collect
from server.collectors import iso, knowledge
from tests.conftest import add_access


def put(root, rel, text="# Título\n\ncorpo"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


@pytest.fixture
def repo(conn, pid, tmp_path):
    root = tmp_path / "alpha"
    root.mkdir()
    add_access(conn, pid["alpha"], root)
    return root


def paths(conn):
    return {(r["kind"], r["path"]): r["title"] for r in conn.execute("SELECT kind, path, title FROM knowledge_docs")}


def test_indexes_adr_doc_and_runbooks(conn, repo, now):
    put(repo, "docs/adr/001-banco.md", "# ADR 1: SQLite\n")
    put(repo, ".docs/api.md", "# API\n")
    put(repo, "docs/runbooks/restore.md", "# Restaurar backup\n")
    put(repo, "RUNBOOK.md", "# Runbook raiz\n")
    put(repo, "RUNBOOK-deploy.md", "sem titulo")
    put(repo, "README.md", "# nao indexa\n")
    put(repo, "docs/outro.md", "# nao indexa\n")
    res = knowledge.run(conn, now=now, sources={})
    assert res.ok and res.items == 5
    assert paths(conn) == {
        ("adr", "docs/adr/001-banco.md"): "ADR 1: SQLite", ("doc", ".docs/api.md"): "API",
        ("runbook", "docs/runbooks/restore.md"): "Restaurar backup", ("runbook", "RUNBOOK.md"): "Runbook raiz",
        ("runbook", "RUNBOOK-deploy.md"): "RUNBOOK-deploy"}


def test_new_adr_appears_after_collector(client, conn, repo, now):
    put(repo, "docs/adr/001-a.md", "# A\n")
    knowledge.run(conn, now=now, sources={})
    assert [d["path"] for d in client.get("/api/knowledge", params={"project": "alpha", "kind": "adr"}).json()["docs"]] == ["docs/adr/001-a.md"]
    put(repo, "docs/adr/002-novo.md", "# Decisão nova\n")
    assert "002-novo" not in str(client.get("/api/knowledge").json())      # antes do coletor
    knowledge.run(conn, now=now, sources={})
    docs = client.get("/api/knowledge", params={"project": "alpha", "kind": "adr"}).json()["docs"]
    assert [d["path"] for d in docs] == ["docs/adr/001-a.md", "docs/adr/002-novo.md"]
    assert docs[1]["title"] == "Decisão nova" and docs[1]["project"] == "alpha"


def test_new_adr_via_executor(conn, repo, now):
    put(repo, "docs/adr/001-a.md")
    assert collect.run_cycle(now, only=["knowledge"])["ran"] == {"knowledge": "ok"}
    assert ("adr", "docs/adr/001-a.md") in paths(conn)


def test_upsert_updates_title_and_keeps_one_row(conn, repo, now):
    f = put(repo, ".docs/x.md", "# Velho\n")
    knowledge.run(conn, now=now, sources={})
    f.write_text("# Novo título\nmais texto", encoding="utf-8")
    knowledge.run(conn, now=now + timedelta(hours=1), sources={})
    rows = conn.execute("SELECT title, size, seen_at FROM knowledge_docs").fetchall()
    assert len(rows) == 1 and rows[0]["title"] == "Novo título" and rows[0]["seen_at"] == iso(now + timedelta(hours=1))


def test_removed_doc_leaves_index(conn, repo, now):
    f = put(repo, ".docs/x.md")
    put(repo, ".docs/y.md")
    knowledge.run(conn, now=now, sources={})
    f.unlink()
    knowledge.run(conn, now=now, sources={})
    assert list(paths(conn)) == [("doc", ".docs/y.md")]


def test_stores_metadata_only_not_content(conn, repo, now):
    put(repo, ".docs/x.md", "# T\nSEGREDO-NO-CORPO\n")
    knowledge.run(conn, now=now, sources={})
    cols = [r[1] for r in conn.execute("PRAGMA table_info(knowledge_docs)")]
    assert "content" not in cols and "body" not in cols
    dump = " ".join(str(tuple(r)) for r in conn.execute("SELECT * FROM knowledge_docs"))
    assert "SEGREDO" not in dump
    r = conn.execute("SELECT mtime, size FROM knowledge_docs").fetchone()
    assert r["size"] == len("# T\nSEGREDO-NO-CORPO\n") and r["mtime"].endswith("Z")


def test_search_by_title_and_filters(client, conn, repo, pid, tmp_path, now):
    beta = tmp_path / "beta"
    beta.mkdir()
    add_access(conn, pid["beta"], beta)
    put(repo, "docs/adr/001.md", "# Usar SQLite\n")
    put(repo, ".docs/db.md", "# Banco de dados\n")
    put(beta, "docs/adr/001.md", "# Usar Postgres\n")
    knowledge.run(conn, now=now, sources={})
    get = lambda **p: [(d["project"], d["path"]) for d in client.get("/api/knowledge", params=p).json()["docs"]]
    assert len(get()) == 3
    assert get(q="sqlite") == [("alpha", "docs/adr/001.md")]
    assert get(q="USAR") == [("alpha", "docs/adr/001.md"), ("beta", "docs/adr/001.md")]
    assert get(project="beta") == [("beta", "docs/adr/001.md")]
    assert get(kind="doc") == [("alpha", ".docs/db.md")]
    assert get(q="usar", kind="adr", project="alpha") == [("alpha", "docs/adr/001.md")]
    assert client.get("/api/knowledge", params={"kind": "wiki"}).status_code == 422
    assert client.get("/api/knowledge", params={"project": "nada"}).status_code == 404


def test_knowledge_collector_in_status(client, conn, repo, now):
    knowledge.run(conn, now=now, sources={})
    names = [c["name"] for c in client.get("/api/collect/status").json()["collectors"]]
    assert "knowledge" in names and "infra" in names
