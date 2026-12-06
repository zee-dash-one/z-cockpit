"""Vermelhos do conhecimento em níveis: rotas só de leitura, travessia, índice adulterado, ids duplicados, segredo."""

from __future__ import annotations

import json
import os

import pytest

from server.collectors import knowledge
from tests.conftest import add_access
from tests.zkkit import node, put, small_repo
from zk import core


@pytest.fixture
def repo(conn, pid, tmp_path):
    root = small_repo(tmp_path / "alpha")
    add_access(conn, pid["alpha"], root)
    knowledge.run(conn, now=_now(), sources={})
    return root


def _now():
    from tests.conftest import NOW
    return NOW


def recollect(conn):
    res = knowledge.run(conn, now=_now(), sources={})
    assert res.ok
    return res


DOC = "/api/knowledge/doc/demo.seguranca.auth"


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
@pytest.mark.parametrize("url", ["/api/knowledge", "/api/knowledge/tree", "/api/knowledge/search", "/api/knowledge/doc",
                                 DOC])
def test_no_write_routes(client, repo, method, url):
    r = getattr(client, method)(url, params={"project": "alpha"})
    assert r.status_code in (404, 405)


@pytest.mark.parametrize("path", ["../../../../etc/passwd", ".docs/../../../etc/passwd", "/etc/passwd",
                                  ".docs/seguranca/../../README.md", "README.md", ".docs/x\x00.md"])
def test_doc_path_param_only_matches_indexed_rows(client, repo, path):
    r = client.get("/api/knowledge/doc", params={"project": "alpha", "path": path})
    assert r.status_code in (404, 422)
    assert "root:" not in r.text


@pytest.mark.parametrize("bad", ["../../etc/passwd", "/etc/passwd", ".docs/../../../etc/passwd"])
def test_tampered_index_path_is_refused(client, conn, repo, bad):
    conn.execute("UPDATE knowledge_docs SET path = ? WHERE doc_id = 'demo.seguranca.auth'", (bad,))
    conn.commit()
    r = client.get(DOC, params={"project": "alpha"})
    assert r.status_code in (404, 409) and "root:" not in r.text


def test_symlink_swapped_after_indexing_is_refused(client, repo):
    f = repo / ".docs/seguranca/auth.md"
    f.unlink()
    os.symlink("/etc/passwd", f)
    r = client.get(DOC, params={"project": "alpha"})
    assert r.status_code in (404, 409) and "root:" not in r.text


def test_file_replaced_with_other_id_gives_conflict(client, repo):
    put(repo, ".docs/seguranca/auth.md", node("demo.seguranca.outro", "Outro", "o", parent="demo.seguranca"))
    r = client.get(DOC, params={"project": "alpha"})
    assert r.status_code == 409 and "desatualizado" in r.json()["detail"]


def test_huge_doc_metadata_only_and_not_served(client, conn, repo):
    put(repo, ".docs/grande.md", "# Grande\n\n" + "x" * (core.MAX_DOC_BYTES + 100))
    recollect(conn)
    r = conn.execute("SELECT * FROM knowledge_docs WHERE path = '.docs/grande.md'").fetchone()
    assert r["title"] == "Grande" and r["doc_id"] is None
    assert conn.execute("SELECT COUNT(*) FROM knowledge_sections WHERE doc_row_id = ?", (r["id"],)).fetchone()[0] == 0
    assert "file.too_big" in r["issues_json"]
    resp = client.get("/api/knowledge/doc", params={"project": "alpha", "path": ".docs/grande.md"})
    assert resp.status_code == 409 and "xxxx" not in resp.text


@pytest.mark.parametrize("doc_id", ["Demo.X", "..%2F..%2Fetc", "demo..x", "a" * 81])
def test_doc_id_rule_on_route(client, repo, doc_id):
    r = client.get(f"/api/knowledge/doc/{doc_id}", params={"project": "alpha"})
    assert r.status_code in (404, 422)


def test_doc_requires_project(client, repo):
    assert client.get(DOC).status_code == 422


@pytest.mark.parametrize("section,code", [("x\x1b[2J", 422), ("s" * 121, 422), ("../../etc/passwd", 404),
                                          ("nao-existe", 404)])
def test_section_param(client, repo, section, code):
    r = client.get(DOC, params={"project": "alpha", "section": section})
    assert r.status_code == code and "root:" not in r.text


@pytest.mark.parametrize("params", [{"q": "a\x00b"}, {"q": "x" * 101}, {"tag": "Maiúscula"}, {"tag": "a b"},
                                    {"kind": "wiki"}, {"status": "pronto"}, {"limit": 0}, {"limit": 1000},
                                    {"tag": [f"t{i}" for i in range(9)]}, {"project": "../x"}])
def test_search_input_rules(client, repo, params):
    assert client.get("/api/knowledge/search", params=params).status_code == 422


@pytest.mark.parametrize("params", [{"depth": -1}, {"depth": 99}, {"project": "Nao Existe"}])
def test_tree_input_rules(client, repo, params):
    assert client.get("/api/knowledge/tree", params=params).status_code == 422


def test_unknown_project_404(client, repo):
    assert client.get("/api/knowledge/tree", params={"project": "nada"}).status_code == 404
    assert client.get(DOC, params={"project": "nada"}).status_code == 404


def test_duplicate_ids_in_repo_do_not_break_collector(conn, repo):
    put(repo, ".docs/seguranca/copia.md", node("demo.seguranca.auth", "Cópia", "c", parent="demo.seguranca"))
    res = recollect(conn)
    rows = conn.execute("SELECT path FROM knowledge_docs WHERE doc_id = 'demo.seguranca.auth'").fetchall()
    assert [r["path"] for r in rows] == [".docs/seguranca/auth.md"]
    copia = conn.execute("SELECT * FROM knowledge_docs WHERE path = '.docs/seguranca/copia.md'").fetchone()
    assert copia["doc_id"] is None and "id.duplicate" in copia["issues_json"]
    assert any("erro" in w for w in res.warnings)


def test_tampered_parent_cycle_in_db_terminates(client, conn, repo):
    conn.execute("UPDATE knowledge_docs SET parent_id = 'demo.seguranca.auth' WHERE doc_id = 'demo.seguranca'")
    conn.commit()
    r = client.get("/api/knowledge/tree", params={"project": "alpha"})
    assert r.status_code == 200
    p = r.json()["projects"][0]
    orphan_ids = {o["id"] for o in p["orphans"]}
    assert "demo.seguranca" in orphan_ids or "demo.seguranca.auth" in orphan_ids


def test_secrets_in_titles_and_summary_are_redacted_and_body_not_stored(conn, repo):
    put(repo, ".docs/s.md", node("demo.s", "S", "chave token=abcSEGREDO123 aqui", parent="demo",
                                 body="## Senha password=zzSEGREDOzz\n\ncorpo com SEGREDO-NO-CORPO\n"))
    recollect(conn)
    dump = " ".join(str(tuple(r)) for r in conn.execute("SELECT * FROM knowledge_docs"))
    dump += " ".join(str(tuple(r)) for r in conn.execute("SELECT * FROM knowledge_sections"))
    low = dump.lower()
    assert "abcsegredo123" not in low and "zzsegredozz" not in low and "segredo-no-corpo" not in low
    cols = {r[1] for r in conn.execute("PRAGMA table_info(knowledge_docs)")}
    assert not cols & {"body", "content", "text"}


def test_symlinked_doc_outside_not_indexed_nor_served(client, conn, repo, tmp_path):
    outside = tmp_path / "fora"
    put(outside, "s.md", "# FORA-SEGREDO\n")
    os.symlink(outside / "s.md", repo / ".docs" / "fora.md")
    recollect(conn)
    assert conn.execute("SELECT COUNT(*) FROM knowledge_docs WHERE path = '.docs/fora.md'").fetchone()[0] == 0
    r = client.get("/api/knowledge/doc", params={"project": "alpha", "path": ".docs/fora.md"})
    assert r.status_code == 404 and "FORA-SEGREDO" not in r.text


def test_project_without_local_path_gives_404_on_doc(client, conn, repo, pid):
    conn.execute("DELETE FROM project_access WHERE project_id = ?", (pid["alpha"],))
    conn.commit()
    r = client.get(DOC, params={"project": "alpha"})
    assert r.status_code == 404


def test_tags_json_tampered_does_not_crash(client, conn, repo):
    conn.execute("UPDATE knowledge_docs SET tags_json = '{não json' WHERE doc_id = 'demo.seguranca.auth'")
    conn.commit()
    assert client.get("/api/knowledge/search", params={"q": "auth"}).status_code == 200
    assert client.get("/api/knowledge/tree").status_code == 200
    assert client.get("/api/knowledge").status_code == 200
    assert json.loads(client.get("/api/knowledge/search", params={"q": "autenticacao"}).text)["results"][0]["tags"] == []


def _snapshot(conn):
    docs = {r["path"]: r["doc_id"] for r in conn.execute("SELECT path, doc_id FROM knowledge_docs WHERE kind = 'doc'")}
    secs = conn.execute("SELECT COUNT(*) FROM knowledge_sections").fetchone()[0]
    return docs, secs


def test_zk_crash_keeps_previous_doc_index(conn, repo, monkeypatch):
    before = _snapshot(conn)
    assert before[0][".docs/seguranca/auth.md"] == "demo.seguranca.auth" and before[1] > 0

    def boom(root):
        raise RuntimeError("zk quebrou")
    monkeypatch.setattr("server.collectors.knowledge.zk.scan", boom)
    res = knowledge.run(conn, now=_now(), sources={})
    assert res.ok and any("zk falhou" in w for w in res.warnings)
    assert _snapshot(conn) == before


def test_unreadable_docs_subdir_keeps_previous_doc_index(conn, repo):
    before = _snapshot(conn)
    d = repo / ".docs" / "seguranca"
    os.chmod(d, 0)
    try:
        res = knowledge.run(conn, now=_now(), sources={})
    finally:
        os.chmod(d, 0o755)
    assert res.ok and any("ilegível" in w for w in res.warnings)
    assert _snapshot(conn) == before
