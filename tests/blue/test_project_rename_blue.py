"""Renomear projeto: identificador, pasta e referências mudam juntos, sem tocar no projeto de nome parecido."""

from __future__ import annotations

import pytest

from server.project_rename import RenameError, rename_project


@pytest.fixture
def setup(conn, pid, tmp_path, monkeypatch):
    base = tmp_path / "repos"
    (base / "novo").mkdir(parents=True)
    monkeypatch.setenv("COCKPIT_REPOS_BASE", str(base))
    conn.execute("INSERT INTO projects (slug, name) VALUES ('alpha-bots', 'Alpha bots')")
    conn.execute("INSERT INTO project_access (project_id, local_path, git_remote, is_git) VALUES (?, ?, 'git@x:alpha.git', 1)",
                 (pid["alpha"], str(base / "alpha")))
    for ref in ("alpha#01", "alpha-bots#01"):
        conn.execute("INSERT INTO task_events (task_ref, actor, action) VALUES (?, 'hil', 'create')", (ref,))
    conn.execute("INSERT INTO databases (project_id, label, path) VALUES (?, 'a', ?)", (pid["alpha"], f"{base}/alpha/x.db"))
    conn.execute("INSERT INTO databases (project_id, label, path) VALUES (?, 'b', ?)", (pid["alpha"], f"{base}/alpha-bots/x.db"))
    conn.commit()
    return base


def test_rename_moves_the_project_and_its_references(conn, pid, setup):
    out = rename_project(conn, "alpha", "novo", name="Novo", remote="git@x:novo.git", apply=True)
    assert (out["task_refs"], out["databases"], out["applied"]) == (1, 1, True)
    row = conn.execute("SELECT p.slug, p.name, a.local_path, a.git_remote FROM projects p JOIN project_access a "
                       "ON a.project_id = p.id WHERE p.id = ?", (pid["alpha"],)).fetchone()
    assert tuple(row) == ("novo", "Novo", str(setup / "novo"), "git@x:novo.git")
    assert [r[0] for r in conn.execute("SELECT task_ref FROM task_events ORDER BY id")] == ["novo#01", "alpha-bots#01"]
    assert [r[0] for r in conn.execute("SELECT path FROM databases ORDER BY label")] == [
        f"{setup}/novo/x.db", f"{setup}/alpha-bots/x.db"]


def test_dry_run_changes_nothing(conn, pid, setup):
    assert rename_project(conn, "alpha", "novo")["applied"] is False
    assert conn.execute("SELECT slug FROM projects WHERE id = ?", (pid["alpha"],)).fetchone()[0] == "alpha"


@pytest.mark.parametrize("old,new", [("nada", "novo"), ("alpha", "sem-pasta"), ("alpha", "../fora"), ("beta", "alpha-bots")])
def test_rename_refuses_bad_targets(conn, setup, old, new):
    if new == "alpha-bots":
        (setup / "alpha-bots").mkdir()
    with pytest.raises(RenameError):
        rename_project(conn, old, new, apply=True)
    assert conn.execute("SELECT 1 FROM projects WHERE slug = 'alpha'").fetchone()
