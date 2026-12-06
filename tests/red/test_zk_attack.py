"""Vermelhos do zk: ids duplicados, ciclos, travessia de caminho, YAML perigoso, arquivos enormes e symlinks."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from tests.zkkit import fm, node, put, small_repo
from zk import cli, core

ZK_DIR = Path(core.__file__).resolve().parent


def codes(root, *, level=None, check_index=False):
    issues = core.scan(root).validate(check_index=check_index)
    return {(i.code, i.path) for i in issues if level is None or i.level == level}


def errs(root):
    return {c for c, _ in codes(root, level="error")}


def run(capsys, *argv):
    rc = cli.main(list(argv))
    out = capsys.readouterr()
    return rc, out.out + out.err


@pytest.fixture
def repo(tmp_path):
    return small_repo(tmp_path / "demo")


# ------------------------------------------------------------------ ids e pais

def test_duplicate_id_is_error_and_index_keeps_first(repo):
    put(repo, ".docs/seguranca/copia.md", node("demo.seguranca.auth", "Cópia", "Mesmo id.", parent="demo.seguranca"))
    assert ("id.duplicate", ".docs/seguranca/copia.md") in codes(repo, level="error")
    idx = core.build_index(core.scan(repo))
    paths = [d["path"] for d in idx["docs"] if d["id"] == "demo.seguranca.auth"]
    assert paths == [".docs/seguranca/auth.md"]


def test_parent_cycle_detected_without_hanging(repo):
    put(repo, ".docs/a.md", node("demo.a", "A", "a", parent="demo.b"))
    put(repo, ".docs/b.md", node("demo.b", "B", "b", parent="demo.a"))
    put(repo, ".docs/c.md", node("demo.c", "C", "c", parent="demo.c"))
    t = time.monotonic()
    found = codes(repo, level="error")
    assert time.monotonic() - t < 5
    assert ("parent.cycle", ".docs/a.md") in found and ("parent.cycle", ".docs/b.md") in found
    assert ("parent.cycle", ".docs/c.md") in found
    out = cli.main(["--root", str(repo), "tree"])           # árvore termina
    assert out in (0, 1)


@pytest.mark.parametrize("parent", ["../../etc/passwd", "demo/../x", "/etc/passwd", "demo.seguranca/..", "DEMO"])
def test_parent_traversal_rejected_by_id_rule(repo, parent):
    put(repo, ".docs/x.md", node("demo.x", "X", "x", parent=parent))
    assert ("fm.field", ".docs/x.md") in codes(repo, level="error")


def test_unknown_parent_and_namespace(repo):
    put(repo, ".docs/x.md", node("demo.x", "X", "x", parent="demo.nao-existe"))
    put(repo, ".docs/y.md", node("outro.y", "Y", "y", parent="demo"))
    found = codes(repo, level="error")
    assert ("parent.missing", ".docs/x.md") in found and ("id.namespace", ".docs/y.md") in found


def test_parent_cannot_be_a_legacy_path(repo):
    put(repo, ".docs/x.md", node("demo.x", "X", "x", parent="velho"))
    assert ("parent.missing", ".docs/x.md") in codes(repo, level="error")


def test_root_rules(tmp_path):
    root = tmp_path / "r"
    put(root, ".docs/x.md", node("demo.x", "X", "x", parent="demo"))
    assert "root.missing" in errs(root)
    put(root, ".docs/INDEX.md", node("demo", "Raiz", "r", kind="guide", parent="demo.x"))
    found = errs(root)
    assert "root.parent" in found and "root.kind" in found


# ------------------------------------------------------------------ links e seções

def test_link_outside_repo_is_error(repo):
    put(repo, ".docs/x.md", node("demo.x", "X", "x", parent="demo",
                                 body="## A\n\n[passwd](../../../../../../etc/passwd) e [abs](/etc/passwd)\n"))
    found = [c for c in codes(repo, level="error") if c[1] == ".docs/x.md"]
    assert found.count(("link.outside", ".docs/x.md")) == 1        # conjunto: um código por doc basta
    issues = [i for i in core.scan(repo).validate(check_index=False) if i.code == "link.outside"]
    assert len(issues) == 2


def test_broken_link_and_anchor(repo):
    put(repo, ".docs/x.md", node("demo.x", "X", "x", parent="demo",
                                 body="## A\n\n[nada](nao-existe.md) [âncora](seguranca/auth.md#nao-ha) [aqui](#sumiu)\n"))
    issues = [i for i in core.scan(repo).validate(check_index=False) if i.path == ".docs/x.md"]
    got = sorted(i.code for i in issues if i.level == "error")
    assert got == ["link.anchor", "link.anchor", "link.broken"]


def test_links_in_code_are_ignored(repo):
    put(repo, ".docs/x.md", node("demo.x", "X", "x", parent="demo",
                                 body="## A\n\n`[x](../../etc/passwd)`\n\n```\n[y](../../etc/shadow)\n```\n"))
    assert not [c for c in codes(repo) if c[1] == ".docs/x.md" and c[0].startswith("link.")]


def test_show_section_traversal_reads_nothing(repo, capsys):
    rc, out = run(capsys, "--root", str(repo), "show", "demo.seguranca.auth", "--section", "../../../../etc/passwd")
    assert rc == 1 and "root:" not in out
    rc, out = run(capsys, "--root", str(repo), "show", "../../../../etc/passwd")
    assert rc == 1 and "root:" not in out
    rc, out = run(capsys, "--root", str(repo), "show", "/etc/passwd")
    assert rc == 1 and "root:" not in out


# ------------------------------------------------------------------ front matter malicioso

MARK = "ZK-PWNED"


@pytest.mark.parametrize("bad", [
    "id: !!python/object/apply:os.system ['touch {mark}']",
    "title: &a ancora",
    "title: *a",
    "summary: |\n  bloco",
    "summary: >\n  dobrado",
    "tags: {{a: 1}}",
    "tags:\n  - a",
    "title:\n  aninhado: sim",
    "title: !tag valor",
    "tags: [a, [b]]",
    "title: valor: com dois-pontos sem aspas",
    "title: 'aspas sem fim",
    "%YAML 1.1",
    "<<: *base",
])
def test_dangerous_yaml_is_rejected_never_evaluated(tmp_path, bad, monkeypatch):
    root = tmp_path / "r"
    small_repo(root)
    monkeypatch.chdir(tmp_path)
    text = "---\n" + bad.format(mark=MARK) + "\nid: demo.x\n---\n# X\n"
    put(root, ".docs/x.md", text)
    found = codes(root, level="error")
    assert any(p == ".docs/x.md" and c.startswith("fm.") for c, p in found), found
    assert not (tmp_path / MARK).exists() and not Path(MARK).exists()


def test_zk_never_uses_a_generic_yaml_loader():
    for py in ZK_DIR.glob("*.py"):
        src = py.read_text(encoding="utf-8")
        assert "import yaml" not in src and "yaml.load" not in src and "eval(" not in src and "pickle" not in src


def test_unknown_and_duplicate_keys(repo):
    put(repo, ".docs/x.md", "---\nid: demo.x\nid: demo.y\n---\n# X\n")
    put(repo, ".docs/y.md", "---\nid: demo.y\nexec: rm -rf /\n---\n# Y\n")
    found = codes(repo, level="error")
    assert ("fm.duplicate_key", ".docs/x.md") in found and ("fm.unknown_key", ".docs/y.md") in found


def test_giant_or_unclosed_front_matter(repo):
    put(repo, ".docs/big.md", "---\nid: demo.big\nsummary: \"" + "x" * 6000 + "\"\n---\n# B\n")
    put(repo, ".docs/lines.md", "---\n" + "\n" * 80 + "id: demo.lines\n---\n# L\n")
    put(repo, ".docs/open.md", "---\nid: demo.open\n# nunca fecha\n" + "texto\n" * 50)
    found = codes(repo, level="error")
    assert ("fm.too_big", ".docs/big.md") in found and ("fm.too_big", ".docs/lines.md") in found
    assert ("fm.syntax", ".docs/open.md") in found


@pytest.mark.parametrize("field,value", [
    ("id", "Demo.Maiusculo"), ("id", "demo.ação"), ("id", "demo." + "x" * 90), ("id", "demo..x"),
    ("summary", "\"" + "s" * 201 + "\""), ("title", "\"" + "t" * 121 + "\""),
    ("kind", "wiki"), ("status", "pronto"), ("updated", "2026-13-40"), ("updated", "06/12/2026"),
    ("tags", "[" + ", ".join(f"t{i}" for i in range(9)) + "]"), ("tags", "[Tag]"), ("tags", "[a b]"),
    ("tags", "segurança"),
])
def test_invalid_field_values(repo, field, value):
    meta = {"id": "demo.x", "title": "X", "summary": "s", "kind": "guide", "tags": "[a]", "parent": "demo",
            "status": "stable", "updated": "2026-12-06"}
    meta[field] = value
    put(repo, ".docs/x.md", fm(**meta) + "# X\n\n## Contexto\n\nc\n")
    assert ("fm.field", ".docs/x.md") in codes(repo, level="error")


def test_missing_required_fields(repo):
    put(repo, ".docs/x.md", "---\nid: demo.x\n---\n# X\n\n## Contexto\n\nc\n")
    assert ("fm.field", ".docs/x.md") in codes(repo, level="error")


# ------------------------------------------------------------------ estrutura do nó

def test_node_without_context_or_over_budget(repo):
    put(repo, ".docs/semctx.md", fm(id="demo.semctx", title="S", summary="s", kind="guide", tags="[a]",
                                    parent="demo", status="stable", updated="2026-12-06") + "# S\n\n## Outro\n\nx\n")
    put(repo, ".docs/grande.md", node("demo.grande", "G", "g", parent="demo", body="## A\n\n" + "palavra " * 2000))
    put(repo, ".docs/idx.md", node("demo.idx", "I", "i", kind="index", parent="demo", body="## A\n\n" + "y " * 2500))
    found = codes(repo, level="error")
    assert ("doc.context", ".docs/semctx.md") in found
    assert ("budget.doc", ".docs/grande.md") in found and ("budget.doc", ".docs/idx.md") in found


def test_legacy_over_budget_is_only_a_warning(repo):
    put(repo, ".docs/enorme.md", "# Enorme\n\n" + "linha\n" * 5000)
    found = codes(repo)
    assert ("budget.doc", ".docs/enorme.md") in found
    assert not [c for c in codes(repo, level="error") if c[1] == ".docs/enorme.md"]


# ------------------------------------------------------------------ arquivos

def test_huge_file_skipped(repo, capsys):
    put(repo, ".docs/huge.md", "# H\n" + "A" * (core.MAX_DOC_BYTES + 10))
    corpus = core.scan(repo)
    assert ".docs/huge.md" not in corpus.by_path
    assert ("file.too_big", ".docs/huge.md") in {(i.code, i.path) for i in corpus.validate(check_index=False)}
    rc, out = run(capsys, "--root", str(repo), "show", ".docs/huge.md")
    assert rc == 1 and "AAAA" not in out


def test_pathological_lines_do_not_hang(repo):
    put(repo, ".docs/p.md", node("demo.p", "P", "p", parent="demo",
                                 body="## A\n\n" + "[" * 60000 + "\n" + "](" * 30000 + "\n" + "#" * 50000 + "\n"))
    t = time.monotonic()
    core.scan(repo).validate(check_index=False)
    assert time.monotonic() - t < 5


def test_symlinks_outside_are_refused(repo, tmp_path, capsys):
    outside = tmp_path / "fora"
    put(outside, "segredo.md", "# SEGREDO-DE-FORA\n")
    os.symlink(outside / "segredo.md", repo / ".docs" / "link.md")
    os.symlink("/etc/passwd", repo / ".docs" / "passwd.md")
    os.symlink(outside, repo / ".docs" / "pasta")
    os.symlink(repo / ".docs", repo / ".docs" / "laco")          # laço de diretório
    corpus = core.scan(repo)
    assert ".docs/link.md" not in corpus.by_path and ".docs/passwd.md" not in corpus.by_path
    assert not any(p.startswith(".docs/pasta") or p.startswith(".docs/laco") for p in corpus.by_path)
    found = {(i.code, i.path) for i in corpus.validate(check_index=False)}
    assert ("file.symlink_outside", ".docs/link.md") in found and ("file.symlink_outside", ".docs/passwd.md") in found
    dump = core.dump_index(core.build_index(corpus))
    assert "SEGREDO-DE-FORA" not in dump and "root:" not in dump
    rc, out = run(capsys, "--root", str(repo), "show", ".docs/link.md")
    assert rc == 1 and "SEGREDO" not in out


def test_symlink_inside_repo_is_followed(repo):
    put(repo, "real/a.md", "# real\n")
    os.symlink(repo / "real" / "a.md", repo / ".docs" / "dentro.md")
    assert ".docs/dentro.md" in core.scan(repo).by_path


def test_symlinked_docs_dir_outside(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    os.symlink("/etc", root / ".docs")
    corpus = core.scan(root)
    assert corpus.by_path == {}


def test_file_and_depth_limits(repo, monkeypatch):
    monkeypatch.setattr(core, "MAX_FILES", 6)
    for i in range(10):
        put(repo, f".docs/extra/e{i}.md", f"# e{i}\n")
    put(repo, ".docs/a/b/c/d/e/fundo.md", "# fundo\n")
    corpus = core.scan(repo)
    assert len(corpus.by_path) == 6
    found = {i.code for i in corpus.validate(check_index=False)}
    assert "walk.limit" in found


def test_depth_limit(repo):
    put(repo, ".docs/a/b/c/d/e/fundo.md", "# fundo\n")
    corpus = core.scan(repo)
    assert not any(p.endswith("fundo.md") for p in corpus.by_path)
    assert "walk.depth" in {i.code for i in corpus.validate(check_index=False)}


def test_bad_encoding_and_names(repo):
    (repo / ".docs" / "latin.md").write_bytes(b"# Ol\xe1\n")
    put(repo, ".docs/ruim\x1b[2J.md", "# x\n")
    put(repo, ".docs/nl\nnome.md", "# x\n")
    corpus = core.scan(repo)
    assert set(corpus.by_path) == {".docs/INDEX.md", ".docs/seguranca/INDEX.md", ".docs/seguranca/auth.md",
                                   ".docs/seguranca/segredos.md", ".docs/velho.md"}
    found = {i.code for i in corpus.validate(check_index=False)}
    assert {"file.encoding", "file.name"} <= found
    for i in corpus.validate(check_index=False):
        assert "\x1b" not in i.path and "\n" not in i.path


def test_hidden_and_underscore_entries_skipped(repo):
    put(repo, ".docs/_rascunho/x.md", "# x\n")
    put(repo, ".docs/.oculto.md", "# x\n")
    put(repo, ".docs/_index.md", "# x\n")
    assert not any("_rascunho" in p or "oculto" in p or "_index" in p for p in core.scan(repo).by_path)


def test_root_without_docs_dir(tmp_path, capsys):
    rc, out = run(capsys, "--root", str(tmp_path), "validate")
    assert rc == 2 and ".docs" in out


def test_build_does_not_follow_index_symlink(repo, tmp_path, capsys):
    target = tmp_path / "alvo.txt"
    target.write_text("intacto", encoding="utf-8")
    os.symlink(target, repo / ".docs" / "_index.json")
    rc, out = run(capsys, "--root", str(repo), "build")
    assert rc == 1 and target.read_text(encoding="utf-8") == "intacto"


def test_index_with_garbage_is_stale_not_crash(repo, capsys):
    (repo / ".docs" / "_index.json").write_text("{ não é json", encoding="utf-8")
    rc, out = run(capsys, "--root", str(repo), "validate")
    assert rc == 1 and "index.stale" in out
    assert json.loads(core.dump_index(core.build_index(core.scan(repo))))["format"] == "zk-index/1"
