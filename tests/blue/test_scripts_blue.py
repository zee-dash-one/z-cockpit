import subprocess

import pytest

from fastapi import HTTPException

from server import api_scripts
from server.api_scripts import catalog, source
from server.script_catalog import discover_candidates, enrich_candidates, inventory, load_discovery_manifest


def test_discover_candidates_uses_tracked_script_paths_and_reports_metadata_gaps(tmp_path):
    repo = tmp_path / "alpha"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for relative in ("scripts/worker.py", "bin/run.sh", "src/application.py", "dist/deploy.sh", ".env"):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("SECRET=never-read\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)

    entries = discover_candidates([("alpha", "Alpha")], tmp_path)

    assert {entry["path"] for entry in entries} == {"alpha/bin/run.sh", "alpha/scripts/worker.py"}
    assert all("gatilho" in " ".join(entry["gaps"]).lower() for entry in entries)
    assert all("chamadas" in " ".join(entry["gaps"]).lower() for entry in entries)
    assert all("finalidade" in " ".join(entry["gaps"]).lower() for entry in entries)
    assert all("próximas etapas" in " ".join(entry["gaps"]).lower() for entry in entries)


def test_enrich_candidates_detects_script_and_llm_references(tmp_path):
    repo = tmp_path / "alpha"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "scripts").mkdir()
    (repo / "scripts/start.sh").write_text("python worker.py\n# OpenRouter", encoding="utf-8")
    (repo / "scripts/worker.py").write_text("print('work')\n", encoding="utf-8")
    (repo / "package.json").write_text('{"scripts":{"start":"bash scripts/start.sh"}}', encoding="utf-8")
    (repo / "Taskfile.yml").write_text("tasks:\n  run:\n    cmds: [bash scripts/start.sh]\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "-qm", "test"], check=True)
    entries = discover_candidates([("alpha", "Alpha")], tmp_path)

    enriched = enrich_candidates(entries, tmp_path)
    start = next(entry for entry in enriched if entry["name"] == "start.sh")
    worker = next(entry for entry in enriched if entry["name"] == "worker.py")
    assert "worker.py" in start["calls"]
    assert "LLM/framework: OpenRouter" in start["calls"]
    assert "start.sh" in worker["called_by"]
    assert "package.json" in start["triggers"]
    assert "Taskfile.yml" in start["triggers"]


def test_inventory_loads_snapshot_candidates_without_repository_access(tmp_path, monkeypatch, conn):
    import server.script_catalog as script_catalog

    manifest = tmp_path / "candidates.json"
    manifest.write_text('[{"name":"run.sh","path":"alpha/bin/run.sh","project":"alpha",'
                        '"project_label":"Alpha","language":"Shell","description":"Candidato",'
                        '"called_by":[],"calls":[],"targets":[],"after":[],"editable":false,'
                        '"gaps":["Gatilho a documentar"]}]', encoding="utf-8")
    monkeypatch.setattr(script_catalog, "DISCOVERY_MANIFEST", manifest)

    result = inventory(conn, "alpha")

    assert [entry["path"] for entry in result["scripts"]] == ["alpha/bin/run.sh"]
    assert load_discovery_manifest(manifest)[0]["project_label"] == "Alpha"


def test_coleta_includes_trigger_and_llm_chain(tmp_path, monkeypatch, conn):
    monkeypatch.setattr(api_scripts, "ROOT", tmp_path)
    path = tmp_path / api_scripts.FOLDER / "rodar_coleta.sh"
    path.parent.mkdir(parents=True)
    path.write_text("python3 coletor.py\n")
    from server import jobs_core

    monkeypatch.setattr(jobs_core, "load_targets", lambda: {
        "script": {"coleta-noticias": "/opt/z-cockpit/bin/coleta-noticias.sh"},
    })
    rows = {row["name"]: row for row in catalog(conn)["scripts"]}
    assert rows["rotina_semanal.sh"]["called_by"] == ["coleta-noticias.sh"]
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


def test_live_script_metadata_in_routines_and_knowledge(client, conn, monkeypatch):
    from server import jobs_core
    from tests.routinekit import make_routine

    monkeypatch.setattr(jobs_core, "load_targets", lambda: {
        "script": {
            "coleta-noticias": "/opt/z-cockpit/bin/coleta-noticias.sh",
            "novo": "/srv/novo.sh",
        }
    })
    rid = make_routine(conn, name="coleta-noticias", action="script_zcron", params={"script": "coleta-noticias"})
    make_routine(conn, name="sem-script")
    make_routine(conn, name="sem-alvo", action="script_zcron", params={"script": "novo"})
    conn.execute("UPDATE routines SET action_params_json = ? WHERE name = 'sem-alvo'", ('{"script":"removido"}',))
    conn.commit()

    result = client.get(f"/api/routines/{rid}").json()
    assert [s["name"] for s in result["scripts"]][:3] == ["coleta-noticias.sh", "rotina_semanal.sh", "rodar_coleta.sh"]
    assert result["scripts"][0]["path"] == "/opt/z-cockpit/bin/coleta-noticias.sh"

    for term in ("coleta-noticias", "rodar_coleta.sh", "Reserva em Dia"):
        data = client.get("/api/knowledge/automation", params={"q": term}).json()
        assert any(r["name"] == "coleta-noticias" for r in data["routines"])
        assert any(s["name"] == "rodar_coleta.sh" for s in data["scripts"])
    data = client.get("/api/knowledge/automation").json()
    assert {r["name"] for r in data["routines"]} == {"coleta-noticias", "sem-script", "sem-alvo"}
    assert next(r for r in data["routines"] if r["name"] == "sem-alvo")["gaps"]
    assert next(s for s in data["scripts"] if s["name"] == "novo.sh")["gaps"]
