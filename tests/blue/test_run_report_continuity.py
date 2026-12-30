import pytest

from server import run_report


def test_followup_does_not_block_completed_task():
    report = run_report.extract(
        "RELATORIO\nFEITO:\n- Auditoria concluída\nNAO FEITO:\n- nada\n"
        "PRECISA DE VOCE:\n- nada\nENCAMINHAMENTO:\n- Validar ativação em z-cockpit#31.03\nFIM"
    )
    assert report["encaminhamento"] == ["Validar ativação em z-cockpit#31.03"]
    assert not run_report.unfinished(report)
    assert "Validar ativação" in run_report.brief(report)


def test_followup_does_not_clear_a_blocker():
    report = run_report.extract(
        "RELATORIO\nNAO FEITO:\n- Fonte ainda não verificada\n"
        "ENCAMINHAMENTO:\n- Consultar a conta de referência\nFIM"
    )
    assert run_report.unfinished(report)


def long_report():
    return {"structured": True, "feito": [f"Etapa {i} concluída com todos os detalhes " + "d" * 200 for i in range(20)],
            "nao_feito": ["credencial"] * 30, "precisa": ["Aprovar a chave nova " + "k" * 250], "encaminhamento": ["Seguir para a 05"],
            "git": {"commits": ["abc1234 feat: x"], "dirty": 2}}


def test_a_report_that_fits_goes_whole_without_a_notice():
    text = run_report.brief(long_report(), 20000, job_id=7)
    assert text.count("- credencial") == 30 and "d" * 200 in text
    assert run_report.SUMMARY_MARK not in text


@pytest.mark.parametrize("limit", [3000, 1500, 900, 600, 400])
def test_a_long_report_is_summarized_to_fit_and_says_so(limit):
    text = run_report.brief(long_report(), limit, job_id=7)
    assert len(text) <= limit
    assert text.startswith(run_report.SUMMARY_MARK) and "job #7" in text.splitlines()[0]
    # O que decide a próxima execução fica; o que cede primeiro é o que já foi feito.
    assert "Aprovar a chave nova" in text and "- credencial (30 vezes)" in text
    assert "GIT: 2 arquivo(s) sem commit" in text


def test_the_summary_keeps_the_label_of_a_link_and_drops_the_address():
    report = {**long_report(), "precisa": ["Ver [z-cockpit#05](https://cockpit.example.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2305) hoje"]}
    assert "- Ver z-cockpit#05 hoje" in run_report.brief(report, 900, job_id=7)
    assert "https://cockpit.example.ts.net" in run_report.brief(report, 20000, job_id=7)


def test_when_nothing_fits_the_notice_still_goes():
    text = run_report.brief(long_report(), 100, job_id=7)
    assert text.startswith(run_report.SUMMARY_MARK) and "job #7" in text


def test_the_summary_counts_what_it_left_out():
    text = run_report.brief(long_report(), 600, job_id=7)
    shown = text.count("- Etapa ")
    assert shown < 20 and f"(+{20 - shown} itens)" in text


def test_a_free_text_report_keeps_the_beginning_and_the_end():
    report = {"structured": False, "text": "INICIO " + "m" * 1400 + " CONCLUSAO"}
    text = run_report.brief(report, 500, job_id=9)
    assert len(text) <= 500 and text.startswith(run_report.SUMMARY_MARK) and "job #9" in text
    assert "INICIO" in text and text.endswith("CONCLUSAO") and "[…]" in text


@pytest.mark.parametrize("limit", [0, 1, 40, 90, 130])
def test_a_tiny_limit_never_overflows(limit):
    text = run_report.brief(long_report(), limit, job_id=7)
    assert len(text) <= limit and (text == "" or text.startswith(run_report.SUMMARY_MARK))
