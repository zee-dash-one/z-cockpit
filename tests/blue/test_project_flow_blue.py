"""Fluxo de projeto pela tela: criar, sequência padrão, preparar a pasta, executar com o OpenCode e fechar a tarefa."""

from __future__ import annotations

import json

import pytest

from server import runner

HIL = {"X-Actor": "hil"}


def _script(path, body: str):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    base = tmp_path / "repos"
    (base / "alpha").mkdir(parents=True)
    args = tmp_path / "args.txt"
    monkeypatch.setenv("COCKPIT_REPOS_BASE", str(base))
    monkeypatch.setenv("COCKPIT_AGENT_FALLBACK", str(_script(tmp_path / "fallback.sh", "echo ok\n")))
    oc = _script(tmp_path / "opencode", f'pwd -P > {tmp_path}/pwd.txt\nprintf "%s\\n" "$@" > {args}\n'
                                        'test -f AGENTS.md || exit 3\necho feito\n')
    monkeypatch.setenv("COCKPIT_OPENCODE", str(oc))
    return {"base": base, "args": args, "tmp": tmp_path, "opencode": oc}


def create(client, **body):
    data = {"slug": "bots-discord", "name": "Bots do Discord"}
    data.update(body)
    return client.post("/api/projects", json=data, headers=HIL)


def tasks_of(client, slug):
    return sorted(client.get(f"/api/tasks?project={slug}").json()["tasks"], key=lambda t: t["code"])


def test_create_project_registers_it_with_the_standard_sequence(client, env):
    r = create(client, category="bot")
    assert r.status_code == 201, r.text
    p = r.json()["project"]
    assert (p["slug"], p["name"], p["category"], p["is_active"]) == ("bots-discord", "Bots do Discord", "bot", 0)
    assert r.json()["repo"]["ready"] is False
    assert "Próximo passo" in p["next_action"]
    from server.db import connect  # noqa: PLC0415

    c = connect()
    row = c.execute("SELECT local_path, is_git FROM project_access WHERE project_id = ?", (p["id"],)).fetchone()
    assert row["local_path"].endswith("/bots-discord") and row["is_git"] == 1
    ts = tasks_of(client, "bots-discord")
    assert [(t["code"], t["status"]) for t in ts] == [("01", "aberta"), ("02", "aberta"), ("03", "aberta")]
    assert [t["depends_on"] for t in ts] == [[], ["01"], ["02"]]
    assert "Brainstorming" in ts[0]["title"] and "PRD" in ts[1]["title"]
    assert "brainstorming.md" in client.get(f"/api/tasks/{ts[0]['id']}").json()["body"]


def test_create_twice_or_with_a_bad_slug_is_refused(client, env):
    assert create(client).status_code == 201
    assert create(client).status_code == 409
    assert create(client, slug="../fora").status_code == 422
    assert create(client, slug="Maiúscula").status_code == 422


def test_existing_folder_with_todo_gets_a_conversion_task(client, env):
    (env["base"] / "velho" / ".todo").mkdir(parents=True)
    assert "velho" in client.get("/api/projects/folders").json()["folders"]
    r = create(client, slug="velho", name="velho")
    assert r.status_code == 201
    after = client.get("/api/projects/folders").json()
    assert "velho" not in after["folders"] and "velho" in after["registered"]
    assert after["base"] == str(env["base"])
    t03 = tasks_of(client, "velho")[2]
    assert ".todo" in client.get(f"/api/tasks/{t03['id']}").json()["body"]


def test_create_and_activate_swapping_out_another(client, env):
    r = create(client, activate=True, replaces="beta")
    assert r.status_code == 201, r.text
    by = {p["slug"]: p for p in client.get("/api/projects").json()["projects"]}
    assert by["bots-discord"]["is_active"] == 1 and by["bots-discord"]["parking_lot"] == 0
    assert by["beta"]["is_active"] == 0 and by["beta"]["parking_lot"] == 1


def test_deactivating_puts_the_project_in_the_parking_lot(client, env):
    r = client.patch("/api/projects/alpha", json={"is_active": False}, headers=HIL)
    assert r.status_code == 200
    assert (r.json()["project"]["is_active"], r.json()["project"]["parking_lot"]) == (0, 1)


def test_agent_cannot_create_projects(client, conn, env):
    from tests.authkit import ALL, add_agent, bearer  # noqa: PLC0415

    token = add_agent(conn, "opencode", [("projetos", None, ALL)])
    assert create(client, slug="x1").status_code == 201
    r = client.post("/api/projects", json={"slug": "x2", "name": "x2"}, headers=bearer(token))
    assert r.status_code == 403


def test_first_run_prepares_the_folder_runs_opencode_and_closes_the_task(client, conn, env):
    assert create(client).status_code == 201
    t01 = tasks_of(client, "bots-discord")[0]
    r = client.post(f"/api/tasks/{t01['id']}/dispatch", json={"agent": "opencode", "tier": "light"}, headers=HIL)
    assert r.status_code == 201, r.text
    job = r.json()["job"]
    assert "<<<TAREFA\n" in job["payload"]["prompt"] and "api/agent/context?project=bots-discord" in job["payload"]["prompt"]
    assert client.post(f"/api/jobs/{job['id']}/approve", headers=HIL).status_code == 200
    assert runner.run_once(kinds=["run_agent"]) == [{"id": job["id"], "state": "done", "exit_code": 0}]
    folder = env["base"] / "bots-discord"
    for rel in ("AGENTS.md", ".gitignore", ".docs/INDEX.md", "zk", ".git"):
        assert (folder / rel).exists(), rel
    assert (env["tmp"] / "pwd.txt").read_text().strip() == str(folder.resolve())
    args = env["args"].read_text().splitlines()
    assert args[:6] == ["run", "--standalone", "--auto", "--archived", "-m", "opencode/deepseek-v4.1-flash-free"]
    assert client.get(f"/api/tasks/{t01['id']}").json()["status"] == "feita"
    assert client.get("/api/projects").json()["projects"][0] is not None


def test_scaffold_never_overwrites(client, env):
    folder = env["base"] / "alpha"
    (folder / "AGENTS.md").write_text("meu")
    from server.scaffold import ensure_project  # noqa: PLC0415

    made = ensure_project("alpha")
    assert "AGENTS.md" not in made and (folder / "AGENTS.md").read_text() == "meu"
    assert ensure_project("alpha") == []


def test_failed_run_puts_the_task_back_as_open(client, conn, env):
    env["opencode"].write_text("#!/bin/sh\nexit 2\n")
    assert create(client).status_code == 201
    t01 = tasks_of(client, "bots-discord")[0]
    job = client.post(f"/api/tasks/{t01['id']}/dispatch", json={"agent": "opencode", "tier": "light"},
                      headers=HIL).json()["job"]
    client.post(f"/api/jobs/{job['id']}/approve", headers=HIL)
    assert runner.run_once(kinds=["run_agent"])[0]["state"] == "failed"
    assert client.get(f"/api/tasks/{t01['id']}").json()["status"] == "aberta"
    row = conn.execute("SELECT payload_json FROM jobs WHERE id = ?", (job["id"],)).fetchone()
    assert json.loads(row["payload_json"])["agent"] == "opencode"


def test_abandoned_run_puts_the_task_back_as_open(client, conn, env):
    assert create(client).status_code == 201
    t01 = tasks_of(client, "bots-discord")[0]
    job = client.post(f"/api/tasks/{t01['id']}/dispatch", json={"agent": "opencode", "tier": "light"},
                      headers=HIL).json()["job"]
    client.post(f"/api/jobs/{job['id']}/approve", headers=HIL)
    conn.execute("UPDATE jobs SET state = 'running', started_at = '2000-01-01T00:00:00Z' WHERE id = ?", (job["id"],))
    conn.execute("UPDATE tasks SET status = 'em_andamento' WHERE id = ?", (t01["id"],))
    conn.commit()
    assert runner.reap_abandoned(conn) == 1
    assert client.get(f"/api/tasks/{t01['id']}").json()["status"] == "aberta"


def test_docs_written_by_an_agent_are_indexed_when_the_run_ends(client, conn, env):
    env["opencode"].write_text("#!/bin/sh\nmkdir -p .docs && printf '# Nota do agente\\n' > .docs/nota.md\n")
    assert create(client).status_code == 201
    t01 = tasks_of(client, "bots-discord")[0]
    job = client.post(f"/api/tasks/{t01['id']}/dispatch", json={"agent": "opencode", "tier": "light"},
                      headers=HIL).json()["job"]
    client.post(f"/api/jobs/{job['id']}/approve", headers=HIL)
    runner.run_once(kinds=["run_agent"])
    assert conn.execute("SELECT 1 FROM knowledge_docs WHERE path = '.docs/nota.md'").fetchone() is not None
