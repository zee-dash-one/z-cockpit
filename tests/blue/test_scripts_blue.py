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
    for relative in ("scripts/worker.py", "bin/run.sh", "install.sh", "src/application.py", "dist/deploy.sh", ".env"):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("SECRET=never-read\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)

    entries = discover_candidates([("alpha", "Alpha")], tmp_path)

    assert {entry["path"] for entry in entries} == {"alpha/bin/run.sh", "alpha/install.sh", "alpha/scripts/worker.py"}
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


def test_inventory_search_finds_trigger_and_next_step(tmp_path, monkeypatch, conn):
    import server.script_catalog as script_catalog

    manifest = tmp_path / "candidates.json"
    manifest.write_text(
        '[{"name":"start.sh","path":"alpha/scripts/start.sh","project":"alpha",'
        '"project_label":"Alpha","language":"Shell","description":"Candidato",'
        '"called_by":[],"calls":["LLM/framework: OpenRouter"],"targets":[],'
        '"triggers":["package.json"],"after":["passo-unico-xyz"],"editable":false,"gaps":[]}]',
        encoding="utf-8",
    )
    monkeypatch.setattr(script_catalog, "DISCOVERY_MANIFEST", manifest)

    by_trigger = inventory(conn, "package.json")
    by_next = inventory(conn, "passo-unico-xyz")
    assert [entry["path"] for entry in by_trigger["scripts"]] == ["alpha/scripts/start.sh"]
    assert [entry["path"] for entry in by_next["scripts"]] == ["alpha/scripts/start.sh"]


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


def test_discovered_script_editor_reads_only_tracked_project_script_and_proposes_review(tmp_path, monkeypatch, conn):
    repo = tmp_path / "alpha"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    script = repo / "scripts" / "run.sh"
    script.parent.mkdir()
    script.write_text("echo old\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "scripts/run.sh"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "-qm", "add script"], check=True)
    monkeypatch.setattr(api_scripts, "project_root", lambda _conn, slug: repo if slug == "alpha" else None)
    monkeypatch.setattr(api_scripts, "projects_with_path", lambda _conn: [
        {"slug": "alpha", "local_path": str(repo), "is_git": True},
    ])
    monkeypatch.setattr(api_scripts, "inventory", lambda _conn: {"scripts": [
        {"name": "run.sh", "path": "alpha/scripts/run.sh", "project": "alpha", "editable": True, "gaps": []},
        {"name": "private.sh", "path": "z-server-01/scripts/private.sh", "project": "z-server-01", "editable": False, "gaps": []},
    ]})
    ref = "alpha/scripts/run.sh"
    rows = {script["project"]: script for script in api_scripts.catalog(conn)["scripts"]}
    assert rows["alpha"]["editable"] is True
    assert rows["z-server-01"]["editable"] is False
    assert "consulta apenas" in rows["z-server-01"]["gaps"][0]
    current = api_scripts.source_path(ref, conn)
    proposals = []
    monkeypatch.setattr(api_scripts, "create_task", lambda task, _principal, _conn: proposals.append(task) or {"code": "43"})

    result = api_scripts.propose_path(
        ref,
        api_scripts.Proposal(revision=current["revision"], content="echo new\n", reason="Ajustar saída"),
        None,
        conn,
    )

    assert result == {"code": "43"}
    assert proposals[0].project == "alpha" and proposals[0].status == "proposta"
    assert "+echo new" in proposals[0].body
    assert script.read_text(encoding="utf-8") == "echo old\n"
    with pytest.raises(HTTPException) as secret:
        api_scripts.propose_path(
            ref,
            api_scripts.Proposal(revision=current["revision"], content="TOKEN=secret-value-123456\n", reason="Teste"),
            None,
            conn,
        )
    assert secret.value.status_code == 409 and len(proposals) == 1


def test_discovered_script_editor_rejects_sensitive_source_and_path_traversal(tmp_path, monkeypatch, conn):
    repo = tmp_path / "alpha"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    script = repo / "scripts" / "run.sh"
    script.parent.mkdir()
    script.write_text("TOKEN=supersecret123456\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "scripts/run.sh"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "-qm", "add script"], check=True)
    monkeypatch.setattr(api_scripts, "project_root", lambda _conn, slug: repo if slug == "alpha" else None)
    monkeypatch.setattr(api_scripts, "inventory", lambda _conn: {"scripts": [{
        "name": "run.sh", "path": "alpha/scripts/run.sh", "project": "alpha", "editable": True,
    }]})

    with pytest.raises(HTTPException) as secret:
        api_scripts.source_path("alpha/scripts/run.sh", conn)
    assert secret.value.status_code == 409 and "supersecret" not in str(secret.value)
    with pytest.raises(HTTPException) as traversal:
        api_scripts.source_path("alpha/../alpha/scripts/run.sh", conn)
    assert traversal.value.status_code == 404


def test_discovered_script_http_editor_requires_local_owner_and_creates_review_task(tmp_path, monkeypatch, client, conn):
    from tests.authkit import add_user, session_headers

    repo = tmp_path / "alpha"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    script = repo / "scripts" / "run.sh"
    script.parent.mkdir()
    script.write_text("echo old\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "scripts/run.sh"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "-qm", "add script"], check=True)
    monkeypatch.setenv("COCKPIT_AUTH_MODE", "local")
    monkeypatch.setenv("COCKPIT_READONLY", "0")
    monkeypatch.setattr(api_scripts, "project_root", lambda _conn, slug: repo if slug == "alpha" else None)
    monkeypatch.setattr(api_scripts, "inventory", lambda _conn: {"scripts": [{
        "name": "run.sh", "path": "alpha/scripts/run.sh", "project": "alpha", "editable": True,
    }]})
    add_user(conn)
    headers = session_headers(client)
    ref = "alpha/scripts/run.sh"

    assert client.get("/api/scripts/source", params={"path": ref}).status_code == 401
    invalid = client.post(
        "/api/scripts/propose",
        params={"path": ref},
        json={"revision": "0" * 64, "content": ["SECRET"], "reason": "Teste"},
        headers=headers,
    )
    assert invalid.status_code == 422 and "SECRET" not in invalid.text
    current = client.get("/api/scripts/source", params={"path": ref}, headers=headers)
    assert current.status_code == 200 and current.json()["content"] == "echo old\n"
    tasks = []
    monkeypatch.setattr(api_scripts, "create_task", lambda task, _principal, _conn: tasks.append(task) or {"code": "44"})
    proposed = client.post(
        "/api/scripts/propose",
        params={"path": ref},
        json={"revision": current.json()["revision"], "content": "echo reviewed\n", "reason": "Ajustar saída"},
        headers=headers,
    )
    assert proposed.status_code == 201 and proposed.json() == {"code": "44"}
    assert tasks[0].project == "alpha" and tasks[0].status == "proposta"
    assert script.read_text(encoding="utf-8") == "echo old\n"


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


def test_huggin_radar_catalog_explains_daily_checks_and_sequence(conn):
    result = inventory(conn, 'huggin-radar check-daily')
    script = next(s for s in result['scripts'] if s['name'] == 'check-daily.sh')
    assert 'sonda' in script['description'].lower()
    assert any('pipeline.checks_daily' in call for call in script['calls'])
    assert any('pipeline.publish' in step for step in script['after'])


def test_inventory_keeps_different_script_paths_with_same_name(monkeypatch, conn):
    import server.script_catalog as script_catalog
    from server import jobs_core

    monkeypatch.setattr(jobs_core, 'load_targets', lambda: {})
    monkeypatch.setattr(script_catalog, 'load_discovery_manifest', lambda: [
        script_catalog._entry('coletor.py', 'custo-zero/other/coletor.py', 'custo-zero', 'Outro coletor'),
        script_catalog._entry('coletor.py', 'custo-zero/automacao/pipeline-noticias/esteira/coletor.py', 'custo-zero', 'Mesmo coletor'),
    ])
    scripts = inventory(conn, 'coletor.py')['scripts']
    paths = {s['path'] for s in scripts}
    assert 'custo-zero/other/coletor.py' in paths
    assert 'custo-zero/automacao/pipeline-noticias/esteira/coletor.py' not in paths
    assert 'automacao/pipeline-noticias/esteira/coletor.py' in paths


def test_enrich_distinguishes_same_name_scripts_and_marks_ambiguous_references(tmp_path):
    repo = tmp_path / 'alpha'
    repo.mkdir()
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    for path, text in {
        'scripts/a/run.py': 'print(1)', 'scripts/b/run.py': 'print(2)',
        'scripts/start.sh': 'python scripts/a/run.py\n',
        'scripts/other.sh': 'python run.py\n',
        'package.json': '{"scripts":{"one":"python scripts/a/run.py"}}',
    }.items():
        f = repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    subprocess.run(['git', '-C', str(repo), 'add', '.'], check=True)
    subprocess.run(['git', '-C', str(repo), '-c', 'user.name=Test', '-c',
                    'user.email=test@example.invalid', 'commit', '-qm', 'test'], check=True)
    entries = enrich_candidates(discover_candidates([('alpha', 'Alpha')], tmp_path), tmp_path)
    by_path = {x['path']: x for x in entries}
    a = by_path['alpha/scripts/a/run.py']
    b = by_path['alpha/scripts/b/run.py']
    assert 'package.json' in a['triggers']
    assert 'package.json' not in b['triggers']
    assert 'scripts/a/run.py' in by_path['alpha/scripts/start.sh']['calls']
    assert 'scripts/b/run.py' not in by_path['alpha/scripts/start.sh']['calls']
    other = by_path['alpha/scripts/other.sh']
    assert 'run.py' not in other['calls']
    assert any('ambígua' in g and 'run.py' in g for g in other['gaps'])
