"""Azuis do zk: front matter, seções, validação, índice e CLI (build/validate/tree/find/show)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.zkkit import node, put, small_repo
from zk import cli, core

COCKPIT = Path(__file__).resolve().parents[2]


def run(capsys, *argv) -> tuple[int, str, str]:
    rc = cli.main(list(argv))
    out = capsys.readouterr()
    return rc, out.out, out.err


@pytest.fixture
def repo(tmp_path):
    return small_repo(tmp_path / "demo")


# ------------------------------------------------------------------ biblioteca

def test_parse_front_matter_strings_and_flow_list():
    meta, body, line = core.parse_front_matter(
        "---\nid: demo.x\ntitle: \"Título: com dois-pontos\"\ntags: [a, b-c]\nupdated: 2026-12-06\n---\n# T\n")
    assert meta == {"id": "demo.x", "title": "Título: com dois-pontos", "tags": ["a", "b-c"], "updated": "2026-12-06"}
    assert body == "# T\n" and line == 7


def test_no_front_matter_is_legacy():
    assert core.parse_front_matter("# Só título\n") == (None, "# Só título\n", 1)


@pytest.mark.parametrize("title,anchor", [
    ("Implementação da fase 2 (05/12/2026)", "implementação-da-fase-2-05122026"),
    ("`GET /api/knowledge`", "get-apiknowledge"),
    ("Regras do espelho", "regras-do-espelho"),
    ("a_b  c", "a_b--c"),
    ("**Negrito** e [link](x.md)", "negrito-e-link"),
])
def test_slug_follows_github(title, anchor):
    assert core.slugify(title) == anchor


def test_sections_ignore_fences_dedup_and_slice():
    body = "# T\n\n## Uso\n\na\n\n### Sub\n\nb\n\n```\n## falso\n```\n\n## Uso\n\nc\n"
    secs = core.parse_sections(body)
    assert [(s.level, s.anchor) for s in secs] == [(1, "t"), (2, "uso"), (3, "sub"), (2, "uso-1")]
    first = secs[1]
    assert body[first.start:first.end].startswith("## Uso\n\na") and "falso" in body[first.start:first.end]
    assert "c\n" not in body[first.start:first.end]
    assert secs[1].summary == "a" and secs[3].summary == "c"


def test_token_estimate_is_conservative():
    assert core.estimate_tokens(0) == 0 and core.estimate_tokens(7) == 2 and core.estimate_tokens(3500) == 1000


def test_valid_corpus_has_no_issues(repo):
    corpus = core.scan(repo)
    issues = corpus.validate(check_index=False)
    assert [i for i in issues if i.path != ".docs/velho.md"] == []
    assert {i.code for i in issues} == {"fm.missing"}              # legado: só aviso
    assert all(i.level == "warning" for i in issues)
    assert corpus.root_id == "demo"
    assert corpus.children("demo.seguranca") == ["demo.seguranca.auth", "demo.seguranca.segredos"]


def test_build_index_fields_and_determinism(repo):
    a = core.dump_index(core.build_index(core.scan(repo)))
    b = core.dump_index(core.build_index(core.scan(repo)))
    assert a == b
    idx = json.loads(a)
    assert idx["format"] == "zk-index/1" and idx["root"] == "demo"
    ids = [d["id"] for d in idx["docs"]]
    assert ids == sorted(ids) and ".docs/velho.md" not in [d["path"] for d in idx["docs"]]   # legado fora
    auth = next(d for d in idx["docs"] if d["id"] == "demo.seguranca.auth")
    assert auth["path"] == ".docs/seguranca/auth.md" and auth["parent"] == "demo.seguranca"
    assert auth["bytes"] == len((repo / ".docs/seguranca/auth.md").read_bytes()) and auth["tokens"] > 0
    assert [s["anchor"] for s in auth["sections"]] == ["contexto", "sessão", "renovação", "token-de-agente"]
    assert auth["sections"][1]["summary"].startswith("Cookie HttpOnly") and auth["sections"][1]["tokens"] > 0
    assert idx["tags"]["seguranca"] == ["demo.seguranca", "demo.seguranca.auth", "demo.seguranca.segredos"]
    # um campo por linha, linhas curtas: grep nunca devolve o nó inteiro
    lines = [ln for ln in a.splitlines() if '"id": "demo.seguranca.auth"' in ln]
    assert lines == ['   "id": "demo.seguranca.auth",'] and max(len(ln) for ln in a.splitlines()) <= 240


# ------------------------------------------------------------------ CLI

def test_cli_build_check_and_stale(repo, capsys):
    rc, out, _ = run(capsys, "--root", str(repo), "build")
    assert rc == 0 and (repo / ".docs/_index.json").is_file()
    assert run(capsys, "--root", str(repo), "build", "--check")[0] == 0
    assert run(capsys, "--root", str(repo), "validate")[0] == 0
    f = repo / ".docs/seguranca/auth.md"
    f.write_text(f.read_text(encoding="utf-8") + "\nmais\n", encoding="utf-8")
    assert run(capsys, "--root", str(repo), "build", "--check")[0] == 1
    rc, out, _ = run(capsys, "--root", str(repo), "validate")
    assert rc == 1 and "index.stale" in out
    assert run(capsys, "--root", str(repo), "validate", "--no-index")[0] == 0


def test_cli_root_after_subcommand(repo, capsys):
    assert run(capsys, "validate", "--no-index", "--root", str(repo))[0] == 0


def test_cli_tree(repo, capsys):
    rc, out, _ = run(capsys, "--root", str(repo), "tree")
    assert rc == 0
    lines = out.splitlines()
    assert lines[0].startswith("demo ")
    assert any(ln.lstrip("│├└─ ").startswith("demo.seguranca.auth ") for ln in lines)
    assert "tk" in out and "velho.md" not in out
    rc, out, _ = run(capsys, "--root", str(repo), "tree", "--depth", "1")
    assert "demo.seguranca " in out and "demo.seguranca.auth" not in out
    rc, out, _ = run(capsys, "--root", str(repo), "tree", "--legacy")
    assert ".docs/velho.md" in out


def test_cli_find(repo, capsys):
    rc, out, _ = run(capsys, "--root", str(repo), "find", "--tag", "cofre")
    assert rc == 0 and out.split()[0] == "demo.seguranca.segredos"
    rc, out, _ = run(capsys, "--root", str(repo), "find", "--q", "SEGURANCA")      # sem acento, maiúscula
    assert rc == 0 and "demo.seguranca " in out
    rc, out, _ = run(capsys, "--root", str(repo), "find", "--q", "renovacao", "--sections")
    assert "demo.seguranca.auth#renovação" in out
    rc, out, _ = run(capsys, "--root", str(repo), "find", "--tag", "seguranca", "--kind", "runbook", "--json")
    data = json.loads(out)
    assert [d["id"] for d in data] == ["demo.seguranca.segredos"] and data[0]["tokens"] > 0
    assert run(capsys, "--root", str(repo), "find", "--q", "nada-disso")[0] == 1


def test_cli_show_doc_section_toc_and_legacy(repo, capsys):
    rc, out, _ = run(capsys, "--root", str(repo), "show", "demo.seguranca.auth")
    assert rc == 0 and out.startswith("# Autenticação") and "id: demo" not in out
    rc, out, _ = run(capsys, "--root", str(repo), "show", "demo.seguranca.auth", "--section", "sessão")
    assert out.startswith("## Sessão") and "Renovação" in out and "Token de agente" not in out
    rc, out, _ = run(capsys, "--root", str(repo), "show", "demo.seguranca.auth#token-de-agente")
    assert out.startswith("## Token de agente")
    rc, out, _ = run(capsys, "--root", str(repo), "show", "demo.seguranca.auth", "--toc")
    assert "sessão" in out and "renovação" in out and "~" in out and "Cookie" in out
    rc, out, _ = run(capsys, "--root", str(repo), "show", ".docs/velho.md")
    assert rc == 0 and "Documento velho" in out
    rc, out, _ = run(capsys, "--root", str(repo), "show", "velho.md", "--section", "uma-seção")
    assert out.startswith("## Uma seção")
    rc, out, _ = run(capsys, "--root", str(repo), "show", "demo.seguranca.auth", "--meta")
    meta = json.loads(out)
    assert meta["id"] == "demo.seguranca.auth" and meta["bytes"] > 0 and meta["tokens"] > 0


def test_cli_finds_root_from_cwd(repo, capsys, monkeypatch):
    monkeypatch.chdir(repo / ".docs" / "seguranca")
    assert run(capsys, "show", "demo")[0] == 0


def test_runs_by_path_and_as_module_on_another_repo(repo):
    env = {**os.environ, "PYTHONPATH": str(COCKPIT)}
    by_path = subprocess.run([sys.executable, "-I", str(COCKPIT / "zk"), "--root", str(repo), "find", "--tag", "auth"],
                             capture_output=True, text=True, timeout=60)
    assert by_path.returncode == 0, by_path.stderr
    assert by_path.stdout.split()[0] == "demo.seguranca.auth"
    as_mod = subprocess.run([sys.executable, "-m", "zk", "validate", "--no-index"], cwd=repo, env=env,
                            capture_output=True, text=True, timeout=60)
    assert as_mod.returncode == 0, as_mod.stdout + as_mod.stderr


def test_strict_turns_warnings_into_failure(repo, capsys):
    assert run(capsys, "--root", str(repo), "validate", "--no-index", "--strict")[0] == 1


def test_validate_json(repo, capsys):
    rc, out, _ = run(capsys, "--root", str(repo), "validate", "--no-index", "--json")
    data = json.loads(out)
    assert rc == 0 and data["errors"] == 0 and data["warnings"] == 1
    assert data["issues"][0]["code"] == "fm.missing" and data["issues"][0]["path"] == ".docs/velho.md"


def test_index_lists_children_in_parent_link_order(tmp_path):
    root = tmp_path / "r"
    small_repo(root)
    put(root, ".docs/seguranca/INDEX.md", node(
        "demo.seguranca", "Segurança", "Índice.", kind="index", parent="demo", tags=["mapa"],
        body="## Filhos\n\n- [Segredos](segredos.md)\n- [Autenticação](auth.md)\n"))
    corpus = core.scan(root)
    assert corpus.children("demo.seguranca") == ["demo.seguranca.segredos", "demo.seguranca.auth"]


# ------------------------------------------------------------------ o próprio cockpit

def test_cockpit_docs_have_no_errors():
    corpus = core.scan(COCKPIT)
    errors = [i for i in corpus.validate(check_index=False) if i.level == "error"]
    assert errors == [], "\n".join(f"{i.path}: {i.code} {i.msg}" for i in errors)
    assert corpus.root_id == "cockpit"
    for must in ("cockpit.conhecimento", "cockpit.conhecimento.escrita", "cockpit.conhecimento.consumo",
                 "cockpit.cofre", "cockpit.agendamento"):
        assert must in corpus.by_id


def test_the_first_section_may_be_named_in_portuguese_or_in_english(tmp_path):
    from zk import core
    head = '---\nid: demo\ntitle: "D"\nsummary: "S"\nkind: index\nstatus: stable\nupdated: 2026-12-28\n---\n\n# D\n\n'
    docs = tmp_path / ".docs"
    docs.mkdir()
    for title, wrong in (("Contexto", False), ("Context", False), ("Contextual notes", True), ("Overview", True)):
        (docs / "INDEX.md").write_text(f"{head}## {title}\n\nx\n", encoding="utf-8")
        codes = {i.code for i in core.scan(tmp_path).validate()}
        assert ("doc.context" in codes) is wrong, title
