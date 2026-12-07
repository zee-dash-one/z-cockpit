"""Azuis do `zk find`: termos (E, depois OU), acentos, corpo, seções, limite, saída enxuta, --json e dicas de erro."""

from __future__ import annotations

import json

import pytest

from tests.zkkit import node, put, small_repo
from zk import cli, core


def run(capsys, *argv) -> tuple[int, str, str]:
    rc = cli.main(list(argv))
    out = capsys.readouterr()
    return rc, out.out, out.err


@pytest.fixture
def repo(tmp_path):
    r = small_repo(tmp_path / "demo")
    put(r, ".docs/seguranca/rotinas.md", node(
        "demo.seguranca.rotinas", "Rotinas do agendador", "Como as rotinas rodam e avisam.", kind="reference",
        parent="demo.seguranca", tags=["agenda"],
        body="## Batimento\n\nO batimento da rotina avisa quando ela fica sem sinal por 90 s.\n\n"
             "### Janela\n\nA janela do heartbeat é de 30 s.\n\n## Prazo\n\nO timeout padrão é 30 s.\n"))
    put(r, ".docs/seguranca/outro.md", node(
        "demo.seguranca.outro", "Outro assunto", "Nada a ver.", parent="demo.seguranca", tags=["outro"],
        body="## Solto\n\nSó fala de rotina, mais nada.\n"))
    return r


def find(capsys, repo, *args):
    return run(capsys, "--root", str(repo), "find", *args)


# ------------------------------------------------------------------ termos

def test_terms_all_must_match_and_point_to_section(repo, capsys):
    rc, out, _ = find(capsys, repo, "--q", "batimento rotina")
    assert rc == 0
    first = out.splitlines()[0]
    assert first.startswith("demo.seguranca.rotinas ")
    assert "demo.seguranca.rotinas#batimento" in out
    assert "parcial" not in out
    assert "demo.seguranca.outro" not in out          # só tem "rotina", não "batimento"


def test_or_fallback_when_no_node_has_all_terms(repo, capsys):
    rc, out, _ = find(capsys, repo, "--q", "batimento cookie")
    assert rc == 0
    assert "(correspondência parcial: nenhum nó tem todos os termos)" in out
    assert "demo.seguranca.rotinas" in out and "demo.seguranca.auth" in out


def test_and_hit_has_no_partial_line(repo, capsys):
    assert "parcial" not in find(capsys, repo, "--q", "cookie sessao")[1]


def test_case_and_accents_are_folded(repo, capsys):
    for q in ("BATIMENTO", "batimento", "Batimento", "rotina", "rotinã", "ROTINÃ", "TIMEOUT", "heartbeat"):
        rc, out, _ = find(capsys, repo, "--q", q)
        assert rc == 0, q
        assert "demo.seguranca.rotinas" in out, q


def test_one_char_terms_are_ignored(repo, capsys):
    rc, out, _ = find(capsys, repo, "--q", "x batimento")
    assert rc == 0 and "demo.seguranca.rotinas" in out
    assert find(capsys, repo, "--q", "x")[0] == 1


def test_body_text_is_searched_and_snippet_has_the_line(repo, capsys):
    rc, out, _ = find(capsys, repo, "--q", "sem sinal")
    assert rc == 0
    assert "demo.seguranca.rotinas#batimento" in out
    assert "sem sinal" in out


def test_title_outranks_body(repo, capsys):
    put(repo, ".docs/seguranca/corpo.md", node(
        "demo.seguranca.corpo", "Zzz", "Zzz.", parent="demo.seguranca", tags=["zzz"],
        body="## Parte\n\nfala de agendador uma vez.\n"))
    rc, out, _ = find(capsys, repo, "--q", "agendador")
    ids = [ln.split()[0] for ln in out.splitlines() if not ln.startswith(" ")]
    assert ids[0] == "demo.seguranca.rotinas"          # título tem "agendador"


def test_tie_goes_to_fewer_tokens(tmp_path):
    r = small_repo(tmp_path / "d")
    put(r, ".docs/seguranca/a.md", node("demo.seguranca.a", "Aaa", "aaa", parent="demo.seguranca", tags=["a1"],
                                        body="## S\n\nfrase com palavraunica aqui.\n" + "enchimento " * 200 + "\n"))
    put(r, ".docs/seguranca/b.md", node("demo.seguranca.b", "Bbb", "bbb", parent="demo.seguranca", tags=["b1"],
                                        body="## S\n\nfrase com palavraunica aqui.\n"))
    res = core.search(core.scan(r), q="palavraunica")
    assert [x["doc"].id for x in res] == ["demo.seguranca.b", "demo.seguranca.a"]


def test_sections_flag_still_accepted(repo, capsys):
    rc, out, _ = find(capsys, repo, "--q", "renovacao", "--sections")
    assert rc == 0 and "demo.seguranca.auth#renovação" in out


def test_tag_only_search_still_works(repo, capsys):
    rc, out, _ = find(capsys, repo, "--tag", "cofre")
    assert rc == 0 and out.split()[0] == "demo.seguranca.segredos"


# ------------------------------------------------------------------ limites e saída enxuta

def many(tmp_path, n=20):
    r = small_repo(tmp_path / "m")
    for i in range(n):
        put(r, f".docs/seguranca/n{i:02d}.md", node(
            f"demo.seguranca.n{i:02d}", f"Nó {i:02d}", "Resumo.", parent="demo.seguranca", tags=["lote"],
            body="## A\n\nlinha com termoraro.\n\n## B\n\ntermoraro de novo.\n\n## C\n\ntermoraro outra vez.\n\n"
                 "## D\n\ntermoraro quarta vez.\n"))
    return r


def test_default_limit_8_and_more_line(tmp_path, capsys):
    r = many(tmp_path)
    rc, out, _ = find(capsys, r, "--q", "termoraro")
    assert rc == 0
    heads = [ln for ln in out.splitlines() if ln and not ln.startswith(" ") and not ln.startswith("+")]
    assert len(heads) == 8
    assert "+12 outros (use --limit ou termos mais específicos)" in out


def test_at_most_3_sections_per_node(tmp_path, capsys):
    r = many(tmp_path, 2)
    out = find(capsys, r, "--q", "termoraro")[1]
    per = [ln for ln in out.splitlines() if ln.startswith("  ")]
    assert len(per) <= 6 and len(per) >= 3


def test_limit_flag_and_cap_50(tmp_path, capsys):
    r = many(tmp_path, 60)
    out = find(capsys, r, "--q", "termoraro", "--limit", "3")[1]
    assert "+57 outros" in out
    out = find(capsys, r, "--q", "termoraro", "--limit", "500")[1]
    heads = [ln for ln in out.splitlines() if ln and not ln.startswith((" ", "+"))]
    assert len(heads) == 50 and "+10 outros" in out


def test_typical_output_is_small(repo, capsys):
    for q in ("batimento rotina", "timeout", "sem sinal", "heartbeat"):
        out = find(capsys, repo, "--q", q)[1]
        assert 0 < len(out) < 1500, (q, len(out))


def test_snippet_is_single_line_and_at_most_100(tmp_path, capsys):
    r = small_repo(tmp_path / "s")
    put(r, ".docs/seguranca/g.md", node("demo.seguranca.g", "G", "g", parent="demo.seguranca", tags=["g"],
                                        body="## Grande\n\n" + "palavra " * 60 + "alvoraro " + "fim " * 60 + "\n"))
    res = core.search(core.scan(r), q="alvoraro")
    snip = res[0]["hits"][0]["snippet"]
    assert len(snip) <= 100 and "\n" not in snip and "alvoraro" in snip


# ------------------------------------------------------------------ json e biblioteca

def test_json_keeps_fields_and_adds_score_and_snippet(repo, capsys):
    rc, out, _ = find(capsys, repo, "--q", "batimento", "--json")
    data = json.loads(out)
    assert rc == 0 and data[0]["id"] == "demo.seguranca.rotinas"
    for k in ("id", "path", "title", "summary", "kind", "status", "tags", "bytes", "tokens", "sections"):
        assert k in data[0]
    assert data[0]["score"] > 0
    s = data[0]["sections"][0]
    assert {"anchor", "title", "tokens", "score", "snippet"} <= set(s)
    assert s["anchor"] == "batimento" and "batimento" in s["snippet"].lower()


def test_json_empty_is_exit_1(repo, capsys):
    rc, out, _ = find(capsys, repo, "--q", "naoexiste", "--json")
    assert rc == 1 and json.loads(out) == []


def test_search_result_shape_is_compatible(repo):
    res = core.search(core.scan(repo), q="batimento")
    assert res and {"doc", "score", "sections"} <= set(res[0])
    assert all(isinstance(s, core.Section) for s in res[0]["sections"])


def test_parse_query_limits():
    terms, warns = core.parse_query("a " + " ".join(f"termo{i}" for i in range(20)))
    assert len(terms) == 12 and warns
    terms, warns = core.parse_query("palavra " * 100)
    assert warns and terms == ["palavra"]


# ------------------------------------------------------------------ mensagens úteis

def test_nothing_found_suggests_tree_and_alternatives(repo, capsys):
    rc, out, _ = find(capsys, repo, "--q", "inexistente")
    assert rc == 1
    assert "nada encontrado" in out and "zk tree --depth 2" in out and "termos alternativos" in out


def test_show_unknown_id_suggests_three_close_ids(repo, capsys):
    rc, out, _ = run(capsys, "--root", str(repo), "show", "demo.seguranca.autenticacao")
    assert rc == 1 and "não encontrado" in out
    assert "demo.seguranca.auth" in out
    assert out.splitlines()[1].count("demo.") == 3
