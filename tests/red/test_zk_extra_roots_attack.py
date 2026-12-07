"""Vermelhos das raízes extras do zk (`.docs/zk.json`): configuração fecha em caso de dúvida (erro e nenhuma raiz
extra), as defesas de caminhada valem igual (symlink, profundidade, limite total de arquivos) e a gestão continua
gravando só em `.docs/` (raiz extra é somente leitura: nem criar, nem mover para lá, nem realocar filho de lá).
"""

from __future__ import annotations

import json
import os

import pytest

from tests.authkit import local_mode  # noqa: F401
from tests.docskit import (create_op, delete_op, docs_env, git, head, hil, propose, read, run_writer,  # noqa: F401
                           sha, update_op)
from tests.zkkit import node, put, small_repo
from zk import core

CFG = '{"extra_roots": ["docs"]}\n'


def cfg_codes(root):
    return [i for i in core.scan(root).validate(check_index=False) if i.code.startswith("config.")]


@pytest.fixture
def repo(tmp_path):
    root = small_repo(tmp_path / "demo")
    put(root, "docs/x.md", node("demo.x", "X", "x", parent="demo"))
    return root


# ------------------------------------------------------------------ configuração

@pytest.mark.parametrize("raw", [
    "não é json",
    "[]",
    '"docs"',
    '{"extra_roots": "docs"}',
    '{"extra_roots": []}',
    '{"extra_roots": ["docs"], "outra": 1}',
    '{"extra_roots": ["docs"], "extra_roots": ["docs"]}',
    '{"extra_roots": ["a", "b", "c", "d", "e"]}',
    '{"extra_roots": ["docs", "docs"]}',
    '{"extra_roots": [1]}',
    '{"extra_roots": ["../fora"]}',
    '{"extra_roots": [".."]}',
    '{"extra_roots": ["docs/sub"]}',
    '{"extra_roots": ["/etc"]}',
    '{"extra_roots": [".git"]}',
    '{"extra_roots": [".docs"]}',
    '{"extra_roots": ["_rascunho"]}',
    '{"extra_roots": ["d\\u0000ocs"]}',
    '{"extra_roots": ["nao-existe"]}',
    '{"extra_roots": ["README.md"]}',
    '{"extra_roots": [NaN]}',
])
def test_bad_config_is_an_error_and_adds_no_root(repo, raw):
    put(repo, "README.md", "# r\n")
    put(repo, ".docs/zk.json", raw)
    c = core.scan(repo)
    assert c.extra_roots == []
    assert "docs/x.md" not in c.by_path
    issues = cfg_codes(repo)
    assert issues and all(i.level == "error" and i.path == ".docs/zk.json" for i in issues)


def test_config_bom_non_utf8_and_too_big(repo):
    for data in (b"\xef\xbb\xbf" + CFG.encode(), b'{"extra_roots": ["\xff"]}',
                 b'{"extra_roots": ["docs"]' + b" " * 5000 + b"}"):
        (repo / ".docs/zk.json").write_bytes(data)
        assert core.scan(repo).extra_roots == [] and cfg_codes(repo)


def test_config_symlink_is_refused(repo, tmp_path):
    out = tmp_path / "cfg.json"
    out.write_text(CFG)
    os.symlink(out, repo / ".docs/zk.json")
    assert core.scan(repo).extra_roots == [] and cfg_codes(repo)


def test_config_as_directory_is_refused(repo):
    (repo / ".docs/zk.json").mkdir()
    assert core.scan(repo).extra_roots == [] and cfg_codes(repo)


@pytest.mark.parametrize("where", ["outside", "inside"])
def test_extra_root_that_is_a_symlink_is_refused(tmp_path, where):
    root = small_repo(tmp_path / "demo")
    target = tmp_path / "fora" if where == "outside" else root / "real"
    put(target, "y.md", node("demo.y", "Y", "y", parent="demo"))
    os.symlink(target, root / "docs")
    put(root, ".docs/zk.json", CFG)
    c = core.scan(root)
    assert c.extra_roots == [] and not any(p.startswith("docs/") for p in c.by_path) and cfg_codes(root)


# ------------------------------------------------------------------ caminhada

def test_symlink_file_in_extra_root_to_outside_is_not_read(repo, tmp_path):
    put(repo, ".docs/zk.json", CFG)
    secret = tmp_path / "segredo.md"
    secret.write_text("# segredo\n\nNAO-LER\n")
    os.symlink(secret, repo / "docs/vaza.md")
    c = core.scan(repo)
    assert "docs/vaza.md" not in c.by_path
    assert any(i.code == "file.symlink_outside" and i.path == "docs/vaza.md" for i in c.validate(check_index=False))
    assert "NAO-LER" not in json.dumps(core.build_index(c))


def test_symlink_dir_inside_extra_root_is_not_followed(repo, tmp_path):
    put(repo, ".docs/zk.json", CFG)
    put(tmp_path / "fora", "z.md", "# z\n")
    os.symlink(tmp_path / "fora", repo / "docs/link")
    c = core.scan(repo)
    assert not any(p.startswith("docs/link/") for p in c.by_path)


def test_depth_limit_in_extra_root(repo):
    put(repo, ".docs/zk.json", CFG)
    put(repo, "docs/a/b/c/d/e/fundo.md", "# fundo\n")
    c = core.scan(repo)
    assert "docs/a/b/c/d/e/fundo.md" not in c.by_path
    assert any(i.code == "walk.depth" for i in c.validate(check_index=False))


def test_file_limit_is_the_total_of_all_roots(repo, monkeypatch):
    put(repo, ".docs/zk.json", CFG)
    for n in range(6):
        put(repo, f"docs/f{n}.md", "# f\n")
    monkeypatch.setattr(core, "MAX_FILES", 8)
    files, issues, _ = core.walk_all(repo)
    assert len(files) == 8 and any(i.code == "walk.limit" for i in issues)


def test_bad_names_in_extra_root_are_skipped(repo):
    put(repo, ".docs/zk.json", CFG)
    put(repo, "docs/com espaço.md", "# x\n")
    c = core.scan(repo)
    assert "docs/com espaço.md" not in c.by_path
    assert any(i.code == "file.name" for i in c.validate(check_index=False))


def test_show_never_opens_paths_outside_the_corpus(repo, capsys):
    from zk import cli
    put(repo, ".docs/zk.json", CFG)
    put(repo, "segredo.md", "# s\n\nNAO-LER\n")
    for ref in ("segredo.md", "docs/../segredo.md", "../segredo.md", "/etc/passwd"):
        rc = cli.main(["--root", str(repo), "show", ref])
        out = capsys.readouterr()
        assert rc == 1 and "NAO-LER" not in out.out + out.err


# ------------------------------------------------------------------ gestão: a raiz extra é somente leitura

def add_extra_and_commit(repo):
    put(repo, ".docs/zk.json", CFG)
    put(repo, "docs/extra.md", node("demo.extra", "Extra", "Nó da raiz extra.", parent="demo.guia"))
    core.write_index(core.scan(repo))
    git(repo, "add", "-A")
    git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "raiz extra")


NEW = node("demo.novo", "Novo", "Novo nó.", kind="reference", parent="demo")


def test_propose_cannot_write_extra_root_or_config(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    add_extra_and_commit(repo)
    text = read(repo, "docs/extra.md").replace("Texto do detalhe.", "Outro.")
    attempts = [
        [create_op("docs/novo.md", NEW)],
        [update_op(repo, "docs/extra.md", text)],
        [delete_op(repo, "docs/extra.md")],
        [{"op": "move", "path": ".docs/seguranca/auth.md", "new_path": "docs/auth.md",
          "base_sha256": sha((repo / ".docs/seguranca/auth.md").read_bytes())}],
        [{"op": "move", "path": "docs/extra.md", "new_path": ".docs/extra.md",
          "base_sha256": sha((repo / "docs/extra.md").read_bytes())}],
        [create_op(".docs/zk.json", '{"extra_roots": ["server"]}')],
        [update_op(repo, ".docs/zk.json", '{"extra_roots": ["server"]}')],
    ]
    for ops in attempts:
        assert propose(client, hil, ops).status_code == 422, ops[0]
    assert conn.execute("SELECT COUNT(*) FROM knowledge_changes").fetchone()[0] == 0


def test_reparenting_a_child_that_lives_in_extra_root_is_refused(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    add_extra_and_commit(repo)
    before = read(repo, "docs/extra.md")
    r = propose(client, hil, [delete_op(repo, ".docs/guia.md", reparent_children_to="demo")])
    assert r.status_code == 422
    assert any(d.get("code") == "delete.read_only" and d.get("path") == "docs/extra.md" for d in r.json()["detail"])
    assert read(repo, "docs/extra.md") == before


def _approved_update(client, hil, repo):
    text = read(repo, ".docs/seguranca/auth.md").replace("Texto do detalhe.", "Texto novo.")
    r = propose(client, hil, [update_op(repo, ".docs/seguranca/auth.md", text)])
    assert r.status_code == 201, r.text
    from tests.docskit import approve
    assert approve(client, hil, r.json()["id"]).status_code == 200
    return r.json()["id"]


@pytest.mark.parametrize("dirt", ["modified", "untracked", "staged"])
def test_writer_refuses_dirty_extra_root(client, conn, docs_env, hil, dirt):
    repo = docs_env["repo"]
    add_extra_and_commit(repo)
    cid = _approved_update(client, hil, repo)
    if dirt == "modified":
        (repo / "docs/extra.md").write_text(read(repo, "docs/extra.md") + "x\n")
    elif dirt == "untracked":
        put(repo, "docs/novo-de-outro-agente.md", "# rascunho\n")
    else:
        (repo / "docs/extra.md").write_text(read(repo, "docs/extra.md") + "x\n")
        git(repo, "add", "docs/extra.md")
    before = head(repo)
    assert [o["state"] for o in run_writer()] == ["failed"]
    row = conn.execute("SELECT result_code FROM knowledge_changes WHERE id = ?", (cid,)).fetchone()
    assert row["result_code"] == "sujo" and head(repo) == before


def test_writer_refuses_untracked_config(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    cid = _approved_update(client, hil, repo)
    put(repo, ".docs/zk.json", CFG)                         # plantado depois da aprovação, sem commit
    put(repo, "docs/extra.md", node("demo.extra", "Extra", "x", parent="demo"))
    before = head(repo)
    assert [o["state"] for o in run_writer()] == ["failed"]
    row = conn.execute("SELECT result_code FROM knowledge_changes WHERE id = ?", (cid,)).fetchone()
    assert row["result_code"] == "sujo" and head(repo) == before


def test_docs_dir_symlink_never_reads_config_from_outside(tmp_path):
    root = tmp_path / "demo"
    root.mkdir()
    fora = tmp_path / "fora"
    put(fora, "INDEX.md", node("demo", "D", "d", kind="index", tags=["mapa"]))
    put(fora, "zk.json", '{"extra_roots": ["SEGREDO-DE-FORA-123"]}')
    put(root, "docs/x.md", node("demo.x", "X", "x", parent="demo"))
    os.symlink(fora, root / ".docs")
    roots, issues = core.load_config(root)
    assert roots == [] and issues == []
    files, issues2, extra = core.walk_all(root)
    assert extra == [] and not any(rel.startswith("docs/") for rel, _ in files)
    c = core.scan(root)
    assert not any(p.startswith("docs/") for p in c.by_path)
    assert "SEGREDO-DE-FORA" not in json.dumps([i.as_dict() for i in c.validate(check_index=False)])
