"""Azuis do conhecimento em níveis: coletor `knowledge` com front matter e rotas de leitura tree/search/doc."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import timedelta

import pytest

from server.collectors import knowledge
from tests.conftest import add_access
from tests.zkkit import node, put, small_repo


@pytest.fixture
def repo(conn, pid, tmp_path):
    root = small_repo(tmp_path / "alpha")
    add_access(conn, pid["alpha"], root)
    return root


def collect(conn, now):
    res = knowledge.run(conn, now=now, sources={})
    assert res.ok, res.error
    return res


def row(conn, path):
    return conn.execute("SELECT * FROM knowledge_docs WHERE path = ?", (path,)).fetchone()


# ------------------------------------------------------------------ coletor

def test_collector_indexes_nested_nodes_with_front_matter(conn, repo, now):
    collect(conn, now)
    paths = {r["path"] for r in conn.execute("SELECT path FROM knowledge_docs WHERE kind = 'doc'")}
    assert paths == {".docs/INDEX.md", ".docs/seguranca/INDEX.md", ".docs/seguranca/auth.md",
                     ".docs/seguranca/segredos.md", ".docs/velho.md"}
    r = row(conn, ".docs/seguranca/auth.md")
    assert r["doc_id"] == "demo.seguranca.auth" and r["doc_kind"] == "reference" and r["title"] == "Autenticação"
    assert r["summary"].startswith("Como o login") and json.loads(r["tags_json"]) == ["seguranca", "auth"]
    assert r["parent_id"] == "demo.seguranca" and r["status"] == "stable" and r["updated"] == "2026-12-06"
    assert r["tokens"] > 0 and len(r["sha256"]) == 64 and r["child_order"] == 0
    assert row(conn, ".docs/seguranca/segredos.md")["child_order"] == 1
    secs = conn.execute("SELECT anchor, title, level, tokens FROM knowledge_sections WHERE doc_row_id = ? ORDER BY ord",
                        (r["id"],)).fetchall()
    assert [(s["anchor"], s["level"]) for s in secs] == [("contexto", 2), ("sessão", 2), ("renovação", 3),
                                                         ("token-de-agente", 2)]
    legacy = row(conn, ".docs/velho.md")
    assert legacy["doc_id"] is None and legacy["title"] == "Documento velho"
    assert [i["code"] for i in json.loads(legacy["issues_json"])] == ["fm.missing"]


def test_section_rows_follow_doc_changes_and_deletion(conn, repo, now):
    collect(conn, now)
    f = repo / ".docs/seguranca/auth.md"
    f.write_text(node("demo.seguranca.auth", "Autenticação", "s", kind="reference", parent="demo.seguranca",
                      body="## Única\n\nx\n"), encoding="utf-8")
    collect(conn, now)
    rid = row(conn, ".docs/seguranca/auth.md")["id"]
    assert [s["anchor"] for s in conn.execute("SELECT anchor FROM knowledge_sections WHERE doc_row_id = ? ORDER BY ord",
                                              (rid,))] == ["contexto", "única"]
    f.unlink()
    collect(conn, now)
    assert conn.execute("SELECT COUNT(*) FROM knowledge_sections WHERE doc_row_id = ?", (rid,)).fetchone()[0] == 0


def test_ids_can_swap_between_runs(conn, repo, now):
    collect(conn, now)
    a, b = repo / ".docs/seguranca/auth.md", repo / ".docs/seguranca/segredos.md"
    ta, tb = a.read_text(encoding="utf-8"), b.read_text(encoding="utf-8")
    a.write_text(tb, encoding="utf-8")
    b.write_text(ta, encoding="utf-8")
    collect(conn, now)
    assert row(conn, ".docs/seguranca/auth.md")["doc_id"] == "demo.seguranca.segredos"
    assert row(conn, ".docs/seguranca/segredos.md")["doc_id"] == "demo.seguranca.auth"


def test_migration_from_old_table_is_idempotent(tmp_path):
    from server import db
    path = str(tmp_path / "velho.db")
    db.migrate(path)                                   # banco completo de hoje...
    c = sqlite3.connect(path)
    c.executescript("""
        DROP TABLE IF EXISTS knowledge_sections;
        DROP TABLE knowledge_docs;
        CREATE TABLE knowledge_docs (
            id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            kind TEXT NOT NULL, path TEXT NOT NULL, title TEXT NOT NULL, mtime TEXT, size INTEGER,
            seen_at TEXT NOT NULL, CHECK (kind IN ('adr', 'doc', 'runbook')));
        CREATE UNIQUE INDEX idx_knowledge_project_path ON knowledge_docs(project_id, path);
        CREATE INDEX idx_knowledge_kind ON knowledge_docs(kind);
        INSERT INTO projects (slug, name) VALUES ('alpha', 'Alpha');
        INSERT INTO knowledge_docs (project_id, kind, path, title, seen_at) VALUES (1, 'doc', '.docs/a.md', 'A', 'x');
    """)                                               # ...com a tabela de conhecimento do jeito antigo
    c.commit()
    c.close()
    db.migrate(path)
    db.migrate(path)
    c = db.connect(path)
    cols = {r[1] for r in c.execute("PRAGMA table_info(knowledge_docs)")}
    assert {"doc_id", "doc_kind", "summary", "tags_json", "parent_id", "status", "updated", "tokens", "sha256",
            "issues_json", "child_order"} <= cols
    assert c.execute("SELECT title FROM knowledge_docs").fetchone()[0] == "A"
    assert c.execute("SELECT name FROM sqlite_master WHERE name = 'knowledge_sections'").fetchone()
    c.close()


def test_migrate_twice_on_current_schema(tmp_path):
    from server import db
    p = str(tmp_path / "novo.db")
    db.migrate(p)
    db.migrate(p)
    c = db.connect(p)
    assert c.execute("SELECT name FROM sqlite_master WHERE name = 'idx_knowledge_project_docid'").fetchone()
    c.close()


# ------------------------------------------------------------------ rota antiga (compatível)

def test_old_list_keeps_fields_and_gains_new(client, conn, repo, now):
    collect(conn, now)
    docs = client.get("/api/knowledge", params={"project": "alpha", "kind": "doc"}).json()["docs"]
    auth = next(d for d in docs if d["path"] == ".docs/seguranca/auth.md")
    for k in ("project", "kind", "path", "title", "mtime", "size", "seen_at"):
        assert k in auth
    assert auth["kind"] == "doc" and auth["doc_id"] == "demo.seguranca.auth" and auth["doc_kind"] == "reference"
    assert auth["tags"] == ["seguranca", "auth"] and auth["tokens"] > 0 and auth["summary"]
    got = client.get("/api/knowledge", params={"q": "como o login"}).json()["docs"]   # q vê o summary
    assert [d["path"] for d in got] == [".docs/seguranca/auth.md"]


# ------------------------------------------------------------------ árvore

def test_tree_nested_with_depth_and_legacy(client, conn, repo, now):
    collect(conn, now)
    r = client.get("/api/knowledge/tree", params={"project": "alpha"})
    assert r.status_code == 200
    p = r.json()["projects"][0]
    assert p["project"] == "alpha" and p["root"]["id"] == "demo"
    seg = p["root"]["children"][0]
    assert seg["id"] == "demo.seguranca" and [c["id"] for c in seg["children"]] == ["demo.seguranca.auth",
                                                                                      "demo.seguranca.segredos"]
    assert seg["tokens"] > 0 and seg["summary"] and seg["kind"] == "index"
    assert [x["path"] for x in p["legacy"]] == [".docs/velho.md"] and p["orphans"] == []
    shallow = client.get("/api/knowledge/tree", params={"project": "alpha", "depth": 1}).json()["projects"][0]
    seg1 = shallow["root"]["children"][0]
    assert seg1["children"] == [] and seg1["children_count"] == 2


def test_tree_all_projects(client, conn, repo, now):
    collect(conn, now)
    projects = client.get("/api/knowledge/tree").json()["projects"]
    assert [p["project"] for p in projects] == ["alpha"]


# ------------------------------------------------------------------ busca

def test_search_by_tag_text_kind_and_sections(client, conn, repo, now):
    collect(conn, now)
    get = lambda **p: client.get("/api/knowledge/search", params=p).json()
    assert [d["id"] for d in get(tag="cofre")["results"]] == ["demo.seguranca.segredos"]
    assert [d["id"] for d in get(tag=["seguranca", "auth"])["results"]] == ["demo.seguranca.auth"]
    ids = [d["id"] for d in get(q="SEGURANCA")["results"]]
    assert "demo.seguranca" in ids
    res = get(q="renovacao")["results"]
    assert res[0]["id"] == "demo.seguranca.auth" and res[0]["sections"][0]["anchor"] == "renovação"
    assert res[0]["tokens"] > 0 and res[0]["sections"][0]["tokens"] > 0
    assert [d["id"] for d in get(kind="runbook")["results"]] == ["demo.seguranca.segredos"]
    assert get(q="documento velho")["results"][0]["path"] == ".docs/velho.md"     # legado entra pela busca
    assert get(q="nada-disso")["count"] == 0


# ------------------------------------------------------------------ documento e seção

def test_doc_whole_section_and_toc(client, conn, repo, now):
    collect(conn, now)
    r = client.get("/api/knowledge/doc/demo.seguranca.auth", params={"project": "alpha"})
    assert r.status_code == 200
    d = r.json()
    assert d["id"] == "demo.seguranca.auth" and d["path"] == ".docs/seguranca/auth.md" and d["kind"] == "reference"
    assert d["content"].lstrip().startswith("# Autenticação") and "id: demo" not in d["content"]
    assert d["bytes"] > d["content_bytes"] > 0 and d["tokens"] > d["content_tokens"] > 0
    assert d["stale_index"] is False and d["section"] is None
    assert [t["anchor"] for t in d["toc"]] == ["contexto", "sessão", "renovação", "token-de-agente"]
    assert d["toc"][1]["summary"].startswith("Cookie") and d["toc"][1]["tokens"] > 0
    s = client.get("/api/knowledge/doc/demo.seguranca.auth", params={"project": "alpha", "section": "sessão"}).json()
    assert s["section"] == "sessão" and s["content"].startswith("## Sessão") and "Token de agente" not in s["content"]
    assert s["content_tokens"] < d["content_tokens"]
    t = client.get("/api/knowledge/doc/demo.seguranca.auth", params={"project": "alpha", "toc": 1}).json()
    assert t["content"] is None and t["content_bytes"] == 0 and len(t["toc"]) == 4


def test_doc_by_path_for_legacy(client, conn, repo, now):
    collect(conn, now)
    r = client.get("/api/knowledge/doc", params={"project": "alpha", "path": ".docs/velho.md", "section": "uma-seção"})
    assert r.status_code == 200
    d = r.json()
    assert d["id"] is None and d["content"].startswith("## Uma seção") and d["source"] == "doc"


def test_doc_marks_stale_index_when_file_changed(client, conn, repo, now):
    collect(conn, now)
    f = repo / ".docs/seguranca/auth.md"
    f.write_text(f.read_text(encoding="utf-8") + "\nnovo\n", encoding="utf-8")
    d = client.get("/api/knowledge/doc/demo.seguranca.auth", params={"project": "alpha"}).json()
    assert d["stale_index"] is True and "novo" in d["content"]


def leaf_doc(repo):
    return sorted((repo / ".docs").rglob("*.md"), key=lambda p: (len(p.parts), p.name))[-1]


# ------------------------------------------------------------------ mudança fora do cockpit: o coletor percebe no próximo minuto

def test_changed_projects_sees_edits_new_files_and_removals_only(conn, repo, pid, now):
    collect(conn, now)
    def at(path, delta):
        stamp = (now + timedelta(seconds=delta)).timestamp()
        os.utime(path, (stamp, stamp))
    for p in (repo / ".docs").rglob("*.md"):
        at(p, -3600)
    assert knowledge.changed_projects(conn) == []
    doc = leaf_doc(repo)
    at(doc, 60)
    assert knowledge.changed_projects(conn) == [pid["alpha"]]
    at(doc, -3600)
    new = repo / ".docs/novo.md"
    new.write_text("# Novo\n")
    at(new, 60)
    assert knowledge.changed_projects(conn) == [pid["alpha"]]
    new.unlink()
    doc.unlink()
    assert knowledge.changed_projects(conn) == [pid["alpha"]]


def test_the_minute_cycle_reindexes_a_changed_doc_without_waiting_for_the_hour(conn, repo, now):
    from server import collect as cycle
    cycle.run_cycle(now, only=["knowledge"])
    doc = leaf_doc(repo)
    doc.write_text(doc.read_text().replace("title: ", "title: Novo ", 1))
    later = now + timedelta(seconds=90)
    os.utime(doc, (later.timestamp(), later.timestamp()))
    out = cycle.run_cycle(later + timedelta(seconds=1))
    assert out["changed_docs"] == 1
    title = conn.execute("SELECT title FROM knowledge_docs WHERE path = ?", (doc.relative_to(repo).as_posix(),)).fetchone()["title"]
    assert title.startswith("Novo ")


def test_search_discovers_automation_catalog_by_live_script(client, conn, repo, now, monkeypatch):
    from server import jobs_core
    from server.script_catalog import KNOWLEDGE_ID

    (repo / ".docs/velho.md").write_text(node(KNOWLEDGE_ID, "Catálogo da automação", "Consulta ao vivo",
                                            kind="reference", parent="demo", body="## Contexto\n\nInventário.\n"),
                                          encoding="utf-8")
    collect(conn, now)
    monkeypatch.setattr(jobs_core, "load_targets", lambda: {
        "script": {"atualizar-demo": "/srv/atualizar-demo.sh"},
    })
    response = client.get("/api/knowledge/search", params={"q": "atualizar-demo.sh"})
    assert [r["id"] for r in response.json()["results"]] == [KNOWLEDGE_ID]
    response = client.get("/api/knowledge/automation", params={"q": "atualizar-demo.sh"})
    assert response.json()["scripts"][0]["path"] == "/srv/atualizar-demo.sh"
