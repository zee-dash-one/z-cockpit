from server import run_report as rr

FULL = """trabalhando...
RELATORIO
FEITO:
- Botão Executar na lista
- Testes passando
NÃO FEITO:
- Tela de Config (sem tempo)
PRECISA DE VOCÊ:
- Aprovar o deploy
FIM
"""


def test_structured_report_is_split_into_three_lists():
    r = rr.extract(FULL)
    assert r["structured"] is True
    assert r["feito"] == ["Botão Executar na lista", "Testes passando"]
    assert r["nao_feito"] == ["Tela de Config (sem tempo)"]
    assert r["precisa"] == ["Aprovar o deploy"]


def test_last_report_wins_and_unaccented_headings_work():
    r = rr.extract("RELATORIO\nFEITO:\n- velho\nFIM\nmais coisa\nRELATORIO\nFEITO:\n- novo\nNAO FEITO:\n- nada\nPRECISA DE VOCE:\n- nada\nFIM")
    assert r["feito"] == ["novo"]


def test_empty_sections_are_dropped_not_shown_as_nada():
    r = rr.extract("RELATORIO\nFEITO:\n- a\nNAO FEITO:\n- nada\nPRECISA DE VOCE:\n- nenhum\nFIM")
    assert r["nao_feito"] == [] and r["precisa"] == []


def test_without_the_format_the_tail_is_kept_and_marked_unstructured():
    r = rr.extract("linha 1\n" + "x" * 3000 + "\nRESULTADO: OK\n")
    assert r["structured"] is False and r["text"].endswith("RESULTADO: OK") and len(r["text"]) <= 1500


def test_secrets_are_redacted_and_size_is_capped():
    r = rr.extract("RELATORIO\nFEITO:\n- usei Bearer abcdefghijklmnopqrstuvwxyz0123456789ABCDEF\nFIM")
    assert "abcdefghijklmnopqrstuvwxyz0123456789" not in r["feito"][0]
    assert len(rr.extract("RELATORIO\nFEITO:\n" + "- a\n" * 5000 + "FIM")["feito"]) <= rr.MAX_ITEMS


def test_attention_when_something_is_left_or_nothing_was_committed():
    ok = {"structured": True, "feito": ["a"], "nao_feito": [], "precisa": [], "git": {"commits": ["abc1 x"], "dirty": 0}}
    assert rr.needs_attention(ok) is False
    assert rr.needs_attention({**ok, "nao_feito": ["b"]}) is True
    assert rr.needs_attention({**ok, "precisa": ["b"]}) is True
    assert rr.needs_attention({**ok, "git": {"commits": [], "dirty": 0}}) is True
    assert rr.needs_attention({**ok, "git": {"commits": ["a"], "dirty": 2}}) is True
    assert rr.needs_attention({**ok, "structured": False}) is True
    assert rr.needs_attention({**ok, "git": None}) is False


def test_git_facts_uses_fixed_arguments_and_survives_failure():
    calls = []
    full = "a" * 40

    def fake(args, **kw):
        calls.append(args)
        if "status" in args:
            out = " M a.py\n?? b.py\n"
        elif "--name-only" in args:
            out = "web/app/x.js\nserver/y.py\nweb/app/x.js\n"
        elif "--format=%H" in args:
            out = full + "\n"
        else:
            out = "abc1 primeiro\ndef2 segundo\n"
        return type("R", (), {"returncode": 0, "stdout": out})()

    g = rr.git_facts("/repo", "2026-12-09T18:00:00Z", run=fake)
    assert g == {"commits": ["abc1 primeiro", "def2 segundo"], "dirty": 2, "head": full,
                 "files": ["server/y.py", "web/app/x.js"]}
    assert all(a[0] == "git" and a[1] == "-C" for a in calls)

    def empty(args, **kw):
        calls.append(args)
        if "status" in args:
            return type("R", (), {"returncode": 0, "stdout": ""})()
        if "log" in args:
            return type("R", (), {"returncode": 0, "stdout": ""})()
        raise AssertionError(args)

    assert rr.git_facts("/repo", "2026-12-09T18:00:00Z", run=empty) == {"commits": [], "dirty": 0, "head": None, "files": []}

    def broken(args, **kw):
        raise OSError("sem git")

    assert rr.git_facts("/repo", "2026-12-09T18:00:00Z", run=broken) is None
