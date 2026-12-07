"""Azuis do índice de linhas curtas: `grep -r` num `_index.json` imprime só a linha que casou, nunca o nó inteiro."""

from __future__ import annotations

import json

import pytest

from tests.zkkit import node, put, small_repo
from zk import cli, core

LINE_LIMIT = 240            # preferência 200; summary de 200 caracteres + chave chega a ~216, teto duro 240


def run(capsys, *argv):
    rc = cli.main(list(argv))
    out = capsys.readouterr()
    return rc, out.out + out.err


def hostile_repo(root):
    small_repo(root)
    secs = "".join(f"## Seção {i}\n\ntexto {i}\n\n" for i in range(40))
    secs += "## " + "T" * 500 + "\n\nlonga\n\n"
    secs += '## Aspas " barra \\ unicode ção ✓ 日本 \x01\x1f tab\t   fim\n\nhostil\n\n'
    put(root, ".docs/grande.md", node(
        "demo.grande", "Nó grande", "S" * 200, parent="demo", tags=[f"tag-{'x' * 20}-{i}" for i in range(8)],
        body=secs))
    return root


def expected(corpus):
    """Conteúdo lógico antigo: o índice de sempre, só com o título de seção truncado pela regra documentada."""
    idx = core.build_index(corpus)
    for d in idx["docs"]:
        for s in d["sections"]:
            if len(s["title"]) > core.INDEX_TITLE_MAX:
                s["title"] = s["title"][:core.INDEX_TITLE_MAX - 1] + "…"
            if len(s["anchor"]) > core.ANCHOR_MAX:
                s["anchor"] = s["anchor"][:core.ANCHOR_MAX - 1] + "…"
    return idx


@pytest.fixture
def repo(tmp_path):
    return hostile_repo(tmp_path / "demo")


def test_no_line_over_limit_and_valid_json(repo):
    text = core.dump_index(core.build_index(core.scan(repo)))
    assert max(len(ln) for ln in text.split("\n")) <= LINE_LIMIT
    assert json.loads(text)


def test_round_trip_same_logical_content(repo):
    corpus = core.scan(repo)
    got = json.loads(core.dump_index(core.build_index(corpus)))
    assert got == expected(corpus)
    assert list(got) == list(expected(corpus))                              # mesma ordem de chaves
    assert [d["id"] for d in got["docs"]] == sorted(d["id"] for d in got["docs"])
    big = next(d for d in got["docs"] if d["id"] == "demo.grande")
    assert len(big["sections"]) == 43 and big["summary"] == "S" * 200 and len(big["tags"]) == 8
    assert any(s["title"] == "T" * 79 + "…" for s in big["sections"])


def test_one_field_per_line_and_section_per_line(repo):
    text = core.dump_index(core.build_index(core.scan(repo)))
    lines = text.split("\n")
    assert sum(1 for ln in lines if ln.startswith('   "id": "demo.grande"')) == 1
    assert sum(1 for ln in lines if '"anchor": "secao-7"' in ln or '"anchor": "seção-7"' in ln) == 1
    sec = next(ln for ln in lines if '"title": "Seção 7"' in ln)
    assert json.loads(sec.strip().rstrip(","))["tokens"] > 0               # a seção cabe numa linha, válida sozinha
    assert next(ln for ln in lines if '"summary": "' + "S" * 200 in ln).startswith("   ")
    assert any(ln.startswith('   "tags": [') for ln in lines)               # tags numa linha só


def test_deterministic_byte_for_byte(repo):
    a = core.dump_index(core.build_index(core.scan(repo)))
    b = core.dump_index(core.build_index(core.scan(repo)))
    assert a == b and a.endswith("\n") and not a.endswith("\n\n")


def test_check_flags_old_format_and_build_fixes(repo, capsys):
    corpus = core.scan(repo)
    old = json.dumps({k: v for k, v in core.build_index(corpus).items() if k != "docs"}, ensure_ascii=False)
    (repo / ".docs/_index.json").write_text(old, encoding="utf-8")         # formato velho: nós em uma linha
    assert run(capsys, "--root", str(repo), "build", "--check")[0] == 1
    assert run(capsys, "--root", str(repo), "build")[0] == 0
    assert run(capsys, "--root", str(repo), "build", "--check")[0] == 0
    assert run(capsys, "--root", str(repo), "validate")[0] == 0


def test_real_repo_index_lines_short():
    from pathlib import Path
    p = Path(__file__).resolve().parents[2] / ".docs/_index.json"
    assert max(len(ln) for ln in p.read_text(encoding="utf-8").split("\n")) <= LINE_LIMIT
