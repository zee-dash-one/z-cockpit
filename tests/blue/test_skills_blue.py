"""Skills: acervo, inventário, pedidos pela API (só o hil) e o executor que grava no z-skills."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from server import skills_core as sk
from server import skills_sync
from tests.authkit import add_agent, add_user, bearer, local_mode, session_headers  # noqa: F401

SKILL = "---\nname: resumo\ndescription: Use quando pedirem um resumo curto de um texto.\n---\n\n# Resumo\n"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture
def world(tmp_path, monkeypatch):
    repo = tmp_path / "z-one" / "z-skills"
    (repo / "operacao" / "resumo").mkdir(parents=True)
    (repo / "operacao" / "resumo" / "SKILL.md").write_text(SKILL)
    (repo / "README.md").write_text("# z\n\n### `operacao`\n")
    (repo / "CATALOGO.md").write_text("# c\n")
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    home = tmp_path / "home"
    (home / ".claude" / "skills" / "minha").mkdir(parents=True)
    (home / ".claude" / "skills" / "minha" / "SKILL.md").write_text(SKILL.replace("resumo\n", "minha\n", 1))
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setenv("COCKPIT_SKILLS_REPO", str(repo))
    monkeypatch.setenv("COCKPIT_SKILLS_STATE", str(state))
    monkeypatch.setenv("COCKPIT_SKILLS_HOME", str(home))
    monkeypatch.setenv("COCKPIT_SKILLS_NO_DOCKER", "1")
    return repo, home, state


def ask(state, **req):
    (state / "inbox").mkdir(exist_ok=True)
    (state / "inbox" / ("a" * 32 + ".json")).write_text(json.dumps(req))
    skills_sync.run()
    return json.loads((state / "done" / ("a" * 32 + ".json")).read_text())


def skill(name):
    return next(s for s in sk.catalog()["skills"] if s["name"] == name)


def test_catalog_shows_repo_skills_and_ours_outside_it(world):
    skills_sync.run()
    assert skill("resumo")["source"] == "z-skills" and skill("resumo")["installed"] == []
    assert skill("minha")["source"] == "fora"


def test_save_commits_and_refuses_stale_or_invalid_text(world):
    repo, _, state = world
    old = skill("resumo")["sha"]
    new = SKILL + "\nmais um passo\n"
    assert ask(state, op="save", path="operacao/resumo/SKILL.md", text=new, base_sha=old)["state"] == "done"
    assert "update resumo" in git(repo, "log", "--oneline", "-1") and not git(repo, "status", "--porcelain")
    stale = ask(state, op="save", path="operacao/resumo/SKILL.md", text=new, base_sha=old)
    assert stale["state"] == "failed" and "mudou" in stale["message"]
    for text in ("sem cabeçalho", SKILL + "ghp_" + "a" * 30):
        bad = ask(state, op="save", path="operacao/resumo/SKILL.md", text=text, base_sha=skill("resumo")["sha"])
        assert bad["state"] == "failed"
    assert not git(repo, "status", "--porcelain")


def test_paths_outside_the_repo_are_refused(world):
    _, _, state = world
    for path in ("../../etc/passwd", "operacao/../../x/SKILL.md", "/etc/SKILL.md", "operacao/resumo/outro.md"):
        assert ask(state, op="save", path=path, text=SKILL, base_sha="0" * 64)["state"] == "failed"


def test_create_install_and_import(world):
    repo, home, state = world
    made = ask(state, op="create", category="operacao", name="nova", description="Use quando for preciso testar.")
    assert made["state"] == "done", made
    assert "nova" in (repo / "README.md").read_text() and "nova" in (repo / "CATALOGO.md").read_text()
    assert ask(state, op="install", path="operacao/nova/SKILL.md", agent="codex")["state"] == "done"
    assert skill("nova")["installed"] == [{"agent": "codex", "state": "em_dia", "local": True}]
    (home / ".codex" / "skills" / "nova" / "SKILL.md").write_text(SKILL.replace("resumo", "nova"))
    skills_sync.write_inventory()
    assert skill("nova")["installed"][0]["state"] == "diferente"
    assert ask(state, op="install", path="operacao/nova/SKILL.md", agent="malice")["state"] == "failed"
    assert ask(state, op="import", agent="claude", name="minha", category="operacao")["state"] == "done"
    assert skill("minha")["source"] == "z-skills" and skill("minha")["installed"][0]["state"] == "em_dia"
    assert not git(repo, "status", "--porcelain")


def test_only_the_hil_session_can_ask_for_changes(client, conn, local_mode, world):
    _, _, state = world
    add_user(conn)
    agent = bearer(add_agent(conn, "codex"))
    body = {"op": "create", "category": "operacao", "name": "x", "description": "Use para testar a permissão."}
    assert client.get("/api/skills", headers=agent).status_code == 200
    assert client.post("/api/skills/requests", json=body, headers=agent).status_code == 403
    r = client.post("/api/skills/requests", json=body, headers=session_headers(client))
    assert r.status_code == 202, r.text
    assert client.get(f"/api/skills/requests/{r.json()['id']}", headers=agent).json()["state"] == "pending"
    assert client.get("/api/skills/item", params={"id": "../../x"}, headers=agent).status_code == 404


def test_broken_inventory_never_leaves_the_request_in_the_inbox(world, monkeypatch):
    _, _, state = world

    def boom():
        raise OSError("disco")

    monkeypatch.setattr(skills_sync, "scan", boom)
    result = ask(state, op="save", path="operacao/resumo/SKILL.md", text=SKILL, base_sha="0" * 64)
    assert result["state"] == "failed" and not list((state / "inbox").iterdir())


def test_other_peoples_uncommitted_work_is_left_alone(world):
    repo, _, state = world
    (repo / "CATALOGO.md").write_text("# mexendo\n")
    new = SKILL + "\nmais\n"
    assert ask(state, op="save", path="operacao/resumo/SKILL.md", text=new, base_sha=skill("resumo")["sha"])["state"] == "done"
    assert (repo / "CATALOGO.md").read_text() == "# mexendo\n" and "CATALOGO.md" in git(repo, "status", "--porcelain")


def test_flows_are_listed_by_theme_edited_and_created(world):
    repo, _, state = world
    flow = "---\ntitulo: Gerar imagens\nquando: pedirem uma imagem\n---\n1. Entenda. (skills: resumo, nao-existe)\n2. Gere.\n"
    (repo / "fluxos").mkdir()
    (repo / "fluxos" / "gerar-imagens.md").write_text(flow)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "fluxo")
    row = skill("gerar-imagens")
    assert (row["kind"], row["theme"], row["steps"], row["missing"], row["problems"]) == ("fluxo", "imagens", 2, ["nao-existe"], [])
    assert skill("resumo")["theme"] == "operacao"
    assert ask(state, op="save", path="fluxos/gerar-imagens.md", text=flow + "3. Entregue.\n", base_sha=row["sha"])["state"] == "done"
    one_step = "---\ntitulo: a\nquando: b\n---\n1. só.\n"
    assert ask(state, op="save", path="fluxos/gerar-imagens.md", text=one_step, base_sha=skill("gerar-imagens")["sha"])["state"] == "failed"
    assert ask(state, op="install", path="fluxos/gerar-imagens.md", agent="claude")["state"] == "failed"
    made = ask(state, op="create", category="fluxos", name="resumir-noticia", description="pedirem um resumo de noticia")
    assert made["state"] == "done", made
    assert skill("resumir-noticia")["theme"] == "noticias" and "resumir-noticia" in (repo / "CATALOGO.md").read_text()
