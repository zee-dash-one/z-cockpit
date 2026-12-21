import pytest

from fastapi import HTTPException

from server import api_scripts
from server.api_scripts import catalog, source


def test_coleta_includes_trigger_and_llm_chain(tmp_path, monkeypatch):
    monkeypatch.setattr(api_scripts, "ROOT", tmp_path)
    path = tmp_path / api_scripts.FOLDER / "rodar_coleta.sh"
    path.parent.mkdir(parents=True)
    path.write_text("python3 coletor.py\n")
    rows = {row["name"]: row for row in catalog()["scripts"]}
    assert "coleta-noticias" in rows["rotina_semanal.sh"]["called_by"][0]
    assert "triagem_malice.py" in rows["rodar_coleta.sh"]["calls"]
    assert "MALICE" in rows["triagem_malice.py"]["calls"][0]
    assert "python3 coletor.py" in source("rodar_coleta.sh")["content"]


def test_unlisted_files_are_inaccessible():
    for path in (".env", "../coletor.py", "painel.py"):
        with pytest.raises(HTTPException) as exc:
            source(path)
        assert exc.value.status_code == 404


def test_proposal_keeps_running_script_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(api_scripts, "ROOT", tmp_path)
    file = tmp_path / api_scripts.FOLDER / "rodar_coleta.sh"
    file.parent.mkdir(parents=True)
    file.write_text("echo anterior\n")
    revision = source(file.name)["revision"]
    tasks = []

    def record(task, principal, conn):
        tasks.append(task)
        return {"code": "42"}

    monkeypatch.setattr(api_scripts, "create_task", record)
    proposal = api_scripts.Proposal(revision=revision, content="echo novo\n", reason="Ajustar saída")
    assert api_scripts.propose(file.name, proposal, None, None) == {"code": "42"}
    assert tasks[0].status == "proposta"
    assert "+echo novo" in tasks[0].body
    assert file.read_text() == "echo anterior\n"
    file.write_text("echo outra alteração\n")
    with pytest.raises(HTTPException) as exc:
        api_scripts.propose(file.name, proposal, None, None)
    assert exc.value.status_code == 409
    assert len(tasks) == 1
