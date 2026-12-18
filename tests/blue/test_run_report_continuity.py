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
