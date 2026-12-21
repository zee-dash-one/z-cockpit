"""Sincronia com o GitHub, com repositórios temporários e uma origem vazia (nada toca o GitHub)."""

from __future__ import annotations

import json
import subprocess

import pytest

from server import git_sync
from tests.authkit import add_agent, add_user, bearer, local_mode, session_headers  # noqa: F401


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def world(tmp_path, monkeypatch):
    base = tmp_path / "z-one"
    base.mkdir()
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    for folder in (base / "proj", tmp_path / "other"):
        subprocess.run(["git", "clone", "-q", str(origin), str(folder)], check=True, capture_output=True)
    (base / "proj" / "a.txt").write_text("um\n")
    git(base / "proj", "add", "-A")
    git(base / "proj", "commit", "-qm", "init")
    git(base / "proj", "push", "-q", "-u", "origin", "main")
    git(tmp_path / "other", "pull", "-q", "origin", "main")
    monkeypatch.setenv("COCKPIT_REPOS_BASE", str(base))
    monkeypatch.setenv("COCKPIT_GIT_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("COCKPIT_SKILLS_STATE", str(tmp_path / "skills"))
    monkeypatch.setenv("COCKPIT_GH", "/bin/false")
    return base / "proj", tmp_path / "other", origin


def push_from(other, name, text):
    (other / name).write_text(text)
    git(other, "add", "-A")
    git(other, "commit", "-qm", "remoto")
    git(other, "push", "-q", "origin", "HEAD:main")


def sync(repo, **kw):
    return git_sync.sync_repo(repo, busy=kw.get("busy", set()))


def test_saves_brings_and_sends(world):
    repo, other, origin = world
    assert sync(repo)["message"] == "já estava em dia"
    push_from(other, "b.txt", "remoto\n")
    (repo / "c.txt").write_text("local\n")
    r = sync(repo)
    assert (r["status"], r["committed"], r["sent"], r["received"]) == ("ok", 1, 1, 1), r
    assert git(origin, "rev-parse", "main") == git(repo, "rev-parse", "HEAD") and not git(repo, "status", "--porcelain")


def test_conflict_pushes_a_branch_and_leaves_the_checkout_committed(world):
    repo, other, origin = world
    push_from(other, "a.txt", "remoto\n")
    (repo / "a.txt").write_text("local\n")
    r = sync(repo)
    assert r["status"] == "conflict" and r["conflict"]["files"] == ["a.txt"] and not r["conflict"]["opened"], r
    assert (repo / "a.txt").read_text() == "local\n" and git(repo, "branch", "--show-current") == "main"
    assert git(origin, "rev-parse", r["conflict"]["branch"]) == git(repo, "rev-parse", "HEAD")
    assert sync(repo)["conflict"]["branch"] == r["conflict"]["branch"]          # clicar de novo não duplica
    # resolvido na branch do PR com merge e juntado na main: o servidor só avança
    git(other, "fetch", "-q", "origin")
    subprocess.run(["git", "-C", str(other), "-c", "user.name=t", "-c", "user.email=t@t", "merge", "-q", "origin/" + r["conflict"]["branch"]], capture_output=True)
    push_from(other, "a.txt", "juntos\n")
    done = sync(repo)
    assert done["status"] == "ok" and (repo / "a.txt").read_text() == "juntos\n", done


def test_binary_diff_does_not_crash_the_sync(world):
    repo, _, origin = world
    (repo / "tool.bin").write_bytes(b"PK\x03\x04\xca\xe3not-utf8\n")
    r = sync(repo)
    assert r["status"] == "ok" and r["committed"] == 1 and r["sent"] == 1, r
    assert git(origin, "rev-parse", "main") == git(repo, "rev-parse", "HEAD")


def test_secrets_busy_agent_and_foreign_states_are_left_alone(world):
    repo, _, origin = world
    head = git(origin, "rev-parse", "main")
    for name, text in ((".env", "A=1\n"), ("nota.txt", "ghp_" + "a" * 30 + "\n")):
        (repo / name).write_text(text)
        r = sync(repo)
        assert r["status"] == "skipped" and git(repo, "rev-parse", "HEAD") == head, r
        assert git(repo, "status", "--porcelain").startswith("??") and (repo / name).read_text() == text
        (repo / name).unlink()
    (repo / "x").write_text("x")
    assert "agente" in sync(repo, busy={"proj"})["message"]
    git(repo, "checkout", "-q", "-b", "solta")
    assert "não tem origem" in sync(repo)["message"]
    assert git(origin, "rev-parse", "main") == head


def test_only_the_hil_session_can_sync_and_the_result_comes_back(client, conn, local_mode, world):
    add_user(conn)
    agent = bearer(add_agent(conn, "codex"))
    assert client.post("/api/git/sync", json={}, headers=agent).status_code == 403
    owner = session_headers(client)
    rid = client.post("/api/git/sync", json={"repo": "proj"}, headers=owner).json()["id"]
    assert client.post("/api/git/sync", json={}, headers=owner).status_code == 409
    assert git_sync.run() == 1
    got = client.get(f"/api/git/sync/{rid}", headers=owner).json()
    assert got["state"] == "done" and got["results"][0]["repo"] == "proj"
    row = client.get("/api/git", headers=agent).json()["repos"][0]
    assert row["repo"] == "proj" and row["last"]["status"] == "ok"
