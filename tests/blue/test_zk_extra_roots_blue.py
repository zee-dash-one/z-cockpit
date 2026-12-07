"""Azuis das raízes extras do zk (`.docs/zk.json` com `{"extra_roots": ["docs"]}`): leitura, índice, CLI, coletor,
rota de leitura e executor de gestão (que continua gravando só em `.docs/`).

Sem o arquivo de configuração nada muda (nem um byte do `_index.json`)."""

from __future__ import annotations

import json

import pytest

from server.collectors import knowledge
from tests.conftest import add_access
from tests.docskit import approve, docs_env, git, head, hil, propose, read, run_writer, update_op  # noqa: F401
from tests.authkit import local_mode  # noqa: F401
from tests.zkkit import node, put, small_repo
from zk import cli, core

CFG = '{"extra_roots": ["docs"]}\n'


def with_extra(root):
    """small_repo + `docs/` declarada: uma área (índice) e uma folha em docs/, um legado e links cruzados."""
    put(root, ".docs/zk.json", CFG)
    idx = (root / ".docs/INDEX.md").read_text(encoding="utf-8")
    put(root, ".docs/INDEX.md", idx + "\n## Raiz extra\n\n- [Ponte](../docs/ponte.md): quando ler.\n")
    put(root, "docs/ponte.md", node("demo.ponte", "Ponte", "Índice da ponte: quando ler.", kind="index",
                                    parent="demo", tags=["ponte"],
                                    body="## Filhos\n\n- [Fluxo](ponte/fluxo.md)\n- [Auth](../.docs/seguranca/auth.md#sessão)\n"))
    put(root, "docs/ponte/fluxo.md", node("demo.ponte.fluxo", "Fluxo da ponte", "Como a ponte flui.",
                                          kind="reference", parent="demo.ponte", tags=["ponte"],
                                          body="## Passos\n\nUm, dois.\n"))
    put(root, "docs/velho-extra.md", "# Legado da raiz extra\n\n## Seção\n\nx\n")
    put(root, "docs/notas.txt", "não é markdown\n")
    return root


@pytest.fixture
def plain(tmp_path):
    return small_repo(tmp_path / "plain")


@pytest.fixture
def extra(tmp_path):
    return with_extra(small_repo(tmp_path / "extra"))


def run(capsys, *argv):
    rc = cli.main(list(argv))
    out = capsys.readouterr()
    return rc, out.out, out.err


# ------------------------------------------------------------------ zk

def test_without_config_nothing_changes(plain):
    c = core.scan(plain)
    assert c.extra_roots == []
    idx = core.build_index(c)
    assert "extra_roots" not in idx and idx["docs_dir"] == ".docs"
    assert [i for i in c.validate(check_index=False) if i.code.startswith("config.")] == []


def test_extra_root_nodes_are_indexed_with_cross_links(extra):
    c = core.scan(extra)
    assert c.extra_roots == ["docs"]
    ids = {d.id for d in c.nodes()}
    assert {"demo.ponte", "demo.ponte.fluxo"} <= ids
    assert c.children("demo.ponte") == ["demo.ponte.fluxo"]
    assert "demo.ponte" in c.children("demo")
    errors = [i for i in c.validate(check_index=False) if i.level == "error"]
    assert errors == [], errors
    legacy = {d.path for d in c.legacy()}
    assert "docs/velho-extra.md" in legacy and not any(p.endswith(".txt") for p in c.by_path)
    idx = core.build_index(c)
    assert idx["extra_roots"] == ["docs"] and idx["docs_dir"] == ".docs"
    assert {d["path"] for d in idx["docs"]} >= {"docs/ponte.md", "docs/ponte/fluxo.md"}


def test_walk_keeps_its_meaning_only_docs_dir(extra):
    files, _ = core.walk(extra)
    assert files and all(rel.startswith(".docs/") for rel, _ in files)
    allf, _, roots = core.walk_all(extra)
    assert roots == ["docs"] and {r for r, _ in allf} >= {"docs/ponte.md", "docs/ponte/fluxo.md", ".docs/INDEX.md"}


def test_namespace_and_parent_rules_apply_in_extra_root(extra):
    put(extra, "docs/fora.md", node("outro.fora", "Fora", "fora do espaço", parent="demo"))
    codes = {(i.code, i.path) for i in core.scan(extra).validate(check_index=False)}
    assert ("id.namespace", "docs/fora.md") in codes


def test_cli_build_validate_show_find(extra, capsys):
    rc, _, _ = run(capsys, "--root", str(extra), "build")
    assert rc == 0
    rc, out, _ = run(capsys, "--root", str(extra), "validate")
    assert rc == 0, out
    rc, out, _ = run(capsys, "--root", str(extra), "show", "demo.ponte.fluxo#passos")
    assert rc == 0 and "Um, dois." in out
    rc, out, _ = run(capsys, "--root", str(extra), "show", "docs/ponte/fluxo.md", "--toc")
    assert rc == 0 and "passos" in out
    rc, out, _ = run(capsys, "--root", str(extra), "find", "--tag", "ponte")
    assert rc == 0 and "demo.ponte.fluxo" in out
    rc, out, _ = run(capsys, "--root", str(extra), "tree")
    assert rc == 0 and "demo.ponte" in out


def test_overlay_keeps_extra_roots(extra):
    c = core.scan(extra)
    after = core.overlay(c, {".docs/guia-novo.md": node("demo.novo", "Novo", "novo", parent="demo.ponte").encode()})
    assert after.extra_roots == ["docs"] and "demo.novo" in after.children("demo.ponte")


# ------------------------------------------------------------------ coletor e rotas

@pytest.fixture
def repo(conn, pid, tmp_path):
    root = with_extra(small_repo(tmp_path / "alpha"))
    add_access(conn, pid["alpha"], root)
    return root


def collect(conn, now):
    res = knowledge.run(conn, now=now, sources={})
    assert res.ok, res.error
    return res


def row(conn, path):
    return conn.execute("SELECT * FROM knowledge_docs WHERE path = ?", (path,)).fetchone()


def test_collector_indexes_extra_root_and_drops_it_when_config_goes(conn, repo, now):
    collect(conn, now)
    r = row(conn, "docs/ponte/fluxo.md")
    assert r["kind"] == "doc" and r["doc_id"] == "demo.ponte.fluxo" and r["parent_id"] == "demo.ponte"
    assert row(conn, "docs/velho-extra.md")["doc_id"] is None
    assert row(conn, "docs/notas.txt") is None
    (repo / ".docs/zk.json").unlink()
    collect(conn, now)
    assert row(conn, "docs/ponte/fluxo.md") is None and row(conn, ".docs/INDEX.md") is not None


def test_collector_keeps_adr_and_runbook_folders_in_their_own_kind(conn, repo, now):
    put(repo, "docs/adr/0001-x.md", "# ADR 1\n")
    put(repo, "docs/runbooks/rb.md", "# Runbook\n")
    collect(conn, now)
    collect(conn, now)                              # duas coletas: o kind não alterna
    assert row(conn, "docs/adr/0001-x.md")["kind"] == "adr"
    assert row(conn, "docs/runbooks/rb.md")["kind"] == "runbook"


def test_doc_route_marks_extra_root_read_only(client, conn, repo, now):
    collect(conn, now)
    d = client.get("/api/knowledge/doc/demo.ponte.fluxo", params={"project": "alpha"}).json()
    assert d["path"] == "docs/ponte/fluxo.md" and d["writable"] is False and "Um, dois." in d["content"]
    m = client.get("/api/knowledge/doc/demo.seguranca.auth", params={"project": "alpha"}).json()
    assert m["writable"] is True
    t = client.get("/api/knowledge/tree", params={"project": "alpha", "depth": 3}).json()
    assert "demo.ponte" in json.dumps(t)


# ------------------------------------------------------------------ executor (grava só em .docs/)

def add_extra_and_commit(repo):
    put(repo, ".docs/zk.json", CFG)
    put(repo, "docs/extra.md", node("demo.extra", "Extra", "Nó da raiz extra.", parent="demo.guia"))
    guia = read(repo, ".docs/guia.md").replace("Texto do detalhe.", "Texto do detalhe. Ver [extra](../docs/extra.md).")
    put(repo, ".docs/guia.md", guia)
    core.write_index(core.scan(repo))
    git(repo, "add", "-A")
    git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "raiz extra")


def test_writer_updates_docs_and_index_includes_extra_root(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    add_extra_and_commit(repo)
    text = read(repo, ".docs/seguranca/auth.md").replace("Texto do detalhe.", "Texto novo.")
    r = propose(client, hil, [update_op(repo, ".docs/seguranca/auth.md", text)])
    assert r.status_code == 201, r.text
    assert approve(client, hil, r.json()["id"]).status_code == 200
    before = head(repo)
    assert [o["state"] for o in run_writer()] == ["done"]
    assert head(repo) != before
    idx = json.loads(read(repo, ".docs/_index.json"))
    assert idx["extra_roots"] == ["docs"] and "demo.extra" in {d["id"] for d in idx["docs"]}
    assert git(repo, "status", "--porcelain").strip() == ""
