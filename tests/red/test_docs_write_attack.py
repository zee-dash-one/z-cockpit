"""Vermelhos da gestão de docs (fase 2): quem pode, corpo estrito, caminhos, conflito, repositório sujo, adulteração,
hooks e filtros do git, rollback e o quinto tipo de job (`docs_write`) fora de todos os outros caminhos.

Regra: só o `hil` com sessão local própria propõe, aprova e rejeita; nada é gravado fora de `.docs/`; o executor
revalida tudo na hora de gravar e falha fechado. Repositórios sempre temporários.
"""

from __future__ import annotations

import json
import os

import pytest

from server import jobs_core as jc
from server.collectors import iso
from tests.authkit import (ALL, ORIGIN, PASSWORD, add_agent, add_user, bearer, cookie_header,  # noqa: F401
                           local_mode, session_headers)
from tests.docskit import (approve, changed_in, create_op, delete_op, docs_env, git, head, hil, leaf,  # noqa: F401
                           propose, read, run_writer, sha, update_op)

NEW = leaf("demo.guia.passos", "Passos", "demo.guia")


def good_ops(repo):
    text = read(repo, ".docs/guia.md").replace("Texto do detalhe.", "Texto novo.")
    return [update_op(repo, ".docs/guia.md", text)]


def n_changes(conn):
    return conn.execute("SELECT COUNT(*) FROM knowledge_changes").fetchone()[0]


def proposed_and_approved(client, conn, hil, ops):
    r = propose(client, hil, ops)
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    assert approve(client, hil, cid).status_code == 200
    return cid


def change(conn, cid):
    return conn.execute("SELECT * FROM knowledge_changes WHERE id = ?", (cid,)).fetchone()


# ------------------------------------------------------------------ quem pode

def test_stub_hil_is_not_a_local_session(client, conn, docs_env):
    r = propose(client, {"X-Actor": "hil"}, good_ops(docs_env["repo"]))
    assert r.status_code == 403 and n_changes(conn) == 0


def test_no_session_is_401(client, conn, docs_env, local_mode):
    assert propose(client, ORIGIN, good_ops(docs_env["repo"])).status_code == 401
    assert client.post("/api/knowledge/validate", json={"project": "alpha", "ops": good_ops(docs_env["repo"])},
                       headers=ORIGIN).status_code == 401
    assert client.post("/api/knowledge/changes/1/approve", headers=ORIGIN).status_code == 401
    assert n_changes(conn) == 0


def test_other_human_is_403(client, conn, docs_env, local_mode):
    add_user(conn, "maria")
    assert propose(client, session_headers(client, "maria"), good_ops(docs_env["repo"])).status_code == 403
    assert n_changes(conn) == 0


def test_agent_token_is_403_even_with_all_grants(client, conn, docs_env, local_mode):
    token = add_agent(conn, "claude", [("servidor", None, ALL), ("projetos", None, ALL)])
    assert propose(client, bearer(token), good_ops(docs_env["repo"])).status_code == 403
    assert n_changes(conn) == 0


def test_loaned_session_is_403(client, conn, docs_env, local_mode, tmp_path):
    from server.auth import cli as auth_cli

    add_user(conn)
    out = tmp_path / "loan"
    auth_cli.grant_session(conn, "hil", PASSWORD, 5, str(out))
    h = {**cookie_header(out.read_text().strip()), **ORIGIN}
    assert propose(client, h, good_ops(docs_env["repo"])).status_code == 403
    assert n_changes(conn) == 0


def test_csrf_other_origin_refused(client, conn, docs_env, hil):
    h = {**hil, "Origin": "http://evil.example"}
    assert propose(client, h, good_ops(docs_env["repo"])).status_code == 403
    assert n_changes(conn) == 0


def test_only_local_hil_approves_or_rejects(client, conn, docs_env, hil):
    cid = propose(client, hil, good_ops(docs_env["repo"])).json()["id"]
    add_user(conn, "maria")
    maria = session_headers(client, "maria")
    token = add_agent(conn, "codex", [("servidor", None, ALL)])
    for h in (maria, bearer(token)):
        assert client.post(f"/api/knowledge/changes/{cid}/approve", headers=h).status_code == 403
        assert client.post(f"/api/knowledge/changes/{cid}/reject", headers=h).status_code == 403
    assert change(conn, cid)["state"] == "proposed"
    assert client.get(f"/api/knowledge/changes/{cid}/content", headers=maria).status_code == 403


def test_generic_job_routes_cannot_approve_docs_write(client, conn, docs_env, hil):
    cid = propose(client, hil, good_ops(docs_env["repo"])).json()["id"]
    job_id = change(conn, cid)["job_id"]
    assert client.post(f"/api/jobs/{job_id}/approve", headers=hil).status_code == 409
    assert client.post(f"/api/jobs/{job_id}/reject", headers=hil).status_code == 409
    assert conn.execute("SELECT state FROM jobs WHERE id = ?", (job_id,)).fetchone()[0] == "requested"


# ------------------------------------------------------------------ corpo estrito

@pytest.mark.parametrize("path", [
    "../x.md", ".docs/../README.md", "/etc/passwd", ".docs/x.txt", "README.md", ".docs/_index.json", ".docs/_rascunho.md",
    ".docs/.oculto.md", ".docs/a/b/c/d/e/f.md", ".docs\\x.md", ".docs/x y.md", ".docs//x.md", ".docs/x\x00.md",
    ".docs/", ".docs/ç.md", "server/app.md", ".docs/a/../b.md", ".docs/./b.md", "." + "/" * 3, ".docs/" + "a" * 300 + ".md",
])
def test_paths_outside_the_rule_are_422(client, conn, docs_env, hil, path):
    r = propose(client, hil, [create_op(path, NEW)])
    assert r.status_code == 422, (path, r.text)
    assert any(d["field"].startswith("ops[0]") for d in r.json()["detail"])
    assert n_changes(conn) == 0


def _ops(repo):
    return good_ops(repo)


@pytest.mark.parametrize("mutate", [
    lambda b: b.update(extra=1),
    lambda b: b.pop("reason"),
    lambda b: b.update(reason=""),
    lambda b: b.update(reason="x" * 201),
    lambda b: b.update(reason="linha\nnova"),
    lambda b: b.update(reason=5),
    lambda b: b.update(project="../alpha"),
    lambda b: b.update(ops=[]),
    lambda b: b.update(ops="nada"),
    lambda b: b.update(ops=[b["ops"][0]] * 11),
    lambda b: b["ops"][0].update(op="chmod"),
    lambda b: b["ops"][0].update(approved_by="hil"),
    lambda b: b["ops"][0].update(base_sha256="xyz"),
    lambda b: b["ops"][0].update(base_sha256="A" * 64),
    lambda b: b["ops"][0].pop("base_sha256"),
    lambda b: b["ops"][0].pop("content"),
    lambda b: b["ops"][0].update(content=7),
    lambda b: b["ops"][0].update(content="x" * 16_385),
    lambda b: b["ops"][0].update(new_path=".docs/z.md"),
    lambda b: b["ops"][0].update(reparent_children_to="demo"),
    lambda b: b.update(ops=[b["ops"][0], dict(b["ops"][0])]),          # mesmo caminho duas vezes
])
def test_strict_body_422_in_portuguese(client, conn, docs_env, hil, mutate):
    body = {"project": "alpha", "reason": "motivo", "ops": _ops(docs_env["repo"])}
    mutate(body)
    r = client.post("/api/knowledge/changes", json=body, headers=hil)
    assert r.status_code == 422, (body.get("ops"), r.text)
    detail = r.json()["detail"]
    assert isinstance(detail, list) and detail and all("field" in d and "message" in d for d in detail)
    msgs = " ".join(d["message"] for d in detail)
    for english in ("Field required", "Input should", "Extra inputs", "Value error"):
        assert english not in msgs
    assert n_changes(conn) == 0


@pytest.mark.parametrize("body", [[], "x", None, 5])
def test_body_must_be_object(client, conn, docs_env, hil, body):
    assert client.post("/api/knowledge/changes", json=body, headers=hil).status_code == 422


def test_invalid_json_is_422_and_big_body_is_413(client, conn, docs_env, hil):
    h = {**hil, "content-type": "application/json"}
    assert client.post("/api/knowledge/changes", content=b"{nope", headers=h).status_code == 422
    big = json.dumps({"project": "alpha", "reason": "x", "ops": [create_op(".docs/a.md", "x" * 70_000)]})
    assert client.post("/api/knowledge/changes", content=big, headers=h).status_code == 413
    assert client.post("/api/knowledge/validate", content=big, headers=h).status_code == 413
    assert n_changes(conn) == 0


def test_unknown_project_404_and_not_writable_422(client, conn, docs_env, hil, monkeypatch):
    assert propose(client, hil, good_ops(docs_env["repo"]), project="naoexiste").status_code == 404
    r = propose(client, hil, good_ops(docs_env["repo"]), project="beta")          # sem caminho cadastrado
    assert r.status_code == 422
    monkeypatch.setenv("COCKPIT_DOCS_WRITE_REPOS", "beta")                       # alpha fora da lista
    r = propose(client, hil, good_ops(docs_env["repo"]))
    assert r.status_code == 422 and "graváve" in r.text
    monkeypatch.delenv("COCKPIT_DOCS_WRITE_REPOS")                               # sem lista: nada gravável
    assert propose(client, hil, good_ops(docs_env["repo"])).status_code == 422
    assert n_changes(conn) == 0


def test_project_path_outside_repos_base_is_refused(client, conn, docs_env, hil, pid, tmp_path):
    from tests.docskit import build_repo
    from tests.conftest import add_access

    outside = build_repo(tmp_path / "fora" / "alpha")
    add_access(conn, pid["alpha"], outside)
    assert propose(client, hil, good_ops(outside)).status_code == 422


# ------------------------------------------------------------------ regras de conteúdo e de árvore

def test_root_index_cannot_be_deleted_or_moved(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    assert propose(client, hil, [delete_op(repo, ".docs/INDEX.md")]).status_code == 422
    mv = {"op": "move", "path": ".docs/INDEX.md", "new_path": ".docs/raiz.md",
          "base_sha256": sha((repo / ".docs/INDEX.md").read_bytes())}
    assert propose(client, hil, [mv]).status_code == 422


def test_delete_node_with_children_needs_destination(client, conn, docs_env, hil):
    r = propose(client, hil, [delete_op(docs_env["repo"], ".docs/seguranca.md")])
    assert r.status_code == 422
    assert any(d.get("code") == "delete.has_children" for d in r.json()["detail"])


def test_delete_to_missing_or_own_subtree_parent_refused(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    for dest in ("demo.naoexiste", "demo.seguranca.auth", "demo.seguranca"):
        r = propose(client, hil, [delete_op(repo, ".docs/seguranca.md", reparent_children_to=dest)])
        assert r.status_code == 422, dest


def test_delete_leaf_still_linked_is_refused_with_the_linking_doc(client, conn, docs_env, hil):
    r = propose(client, hil, [delete_op(docs_env["repo"], ".docs/seguranca/segredos.md")])
    assert r.status_code == 422
    broken = [d for d in r.json()["detail"] if d.get("code") == "link.broken"]
    assert broken and broken[0]["path"] == ".docs/seguranca.md" and broken[0]["line"]


def test_legacy_or_invalid_front_matter_is_refused(client, conn, docs_env, hil):
    for text in ("# Sem front matter\n\n## Contexto\n\nx\n", "---\nid: demo.x\n---\n", NEW.replace("kind: reference", "kind: blog"),
                 NEW.replace("id: demo.guia.passos", "id: outro.passos"), NEW.replace("parent: demo.guia", "parent: demo.nada"),
                 NEW.replace("id: demo.guia.passos", "id: demo.guia")):             # id duplicado
        r = propose(client, hil, [create_op(".docs/guia/passos.md", text)])
        assert r.status_code == 422, text[:60]
    assert n_changes(conn) == 0


def test_over_budget_is_refused(client, conn, docs_env, hil):
    big = NEW + ("palavra " * 2000) + "\n"
    r = propose(client, hil, [create_op(".docs/guia/passos.md", big)])
    assert r.status_code == 422 and any(d.get("code") == "budget.doc" for d in r.json()["detail"])


def test_create_existing_or_update_missing_refused(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    assert propose(client, hil, [create_op(".docs/guia.md", NEW)]).status_code == 422
    op = {"op": "update", "path": ".docs/nao.md", "content": NEW, "base_sha256": "0" * 64}
    assert propose(client, hil, [op]).status_code == 422
    same = update_op(repo, ".docs/guia.md", read(repo, ".docs/guia.md"))
    r = propose(client, hil, [same])
    assert r.status_code == 422 and any(d.get("code") == "content.unchanged" for d in r.json()["detail"])


def test_stale_base_hash_is_409_conflict(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    op = good_ops(repo)[0]
    op["base_sha256"] = "0" * 64
    r = propose(client, hil, [op])
    assert r.status_code == 409 and any(d.get("code") == "conflict.base" for d in r.json()["detail"])
    assert n_changes(conn) == 0


def test_symlink_in_path_is_refused(client, conn, docs_env, hil, tmp_path):
    repo = docs_env["repo"]
    outside = tmp_path / "outside"
    outside.mkdir()
    os.symlink(outside, repo / ".docs" / "evil")
    r = propose(client, hil, [create_op(".docs/evil/x.md", NEW)])
    assert r.status_code == 422 and any(d.get("code") == "path.symlink" for d in r.json()["detail"])
    os.symlink(repo / ".docs/guia.md", repo / ".docs/atalho.md")
    r = propose(client, hil, [update_op(repo, ".docs/atalho.md", NEW)])
    assert r.status_code == 422
    assert list(outside.iterdir()) == []


def test_pending_limit_per_project(client, conn, docs_env, hil, monkeypatch):
    from server import knowledge_ops as ko

    monkeypatch.setattr(ko, "MAX_PENDING", 2)
    repo = docs_env["repo"]
    for i in range(2):
        text = read(repo, ".docs/guia.md").replace("Texto do detalhe.", f"v{i}")
        assert propose(client, hil, [update_op(repo, ".docs/guia.md", text)]).status_code == 201
    text = read(repo, ".docs/guia.md").replace("Texto do detalhe.", "v9")
    assert propose(client, hil, [update_op(repo, ".docs/guia.md", text)]).status_code == 429


# ------------------------------------------------------------------ o quinto tipo fora dos outros caminhos

def test_producer_cannot_create_docs_write(client, conn, docs_env, tmp_path, monkeypatch):
    tok = tmp_path / "producer.token"
    tok.write_text("p" * 32)
    monkeypatch.setenv("COCKPIT_PRODUCER_TOKEN_FILE", str(tok))
    r = client.post("/api/jobs", json={"kind": "docs_write", "payload": {"change_id": 1, "plan_sha256": "0" * 64}},
                    headers=bearer("p" * 32))
    assert r.status_code == 422
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_validate_payload_refuses_docs_write_outside_the_knowledge_route(conn):
    with pytest.raises(jc.PayloadError):
        jc.validate_payload("docs_write", {"change_id": 1, "plan_sha256": "0" * 64}, conn)


def test_generic_runner_never_claims_docs_write(client, conn, docs_env, hil):
    from server import runner

    cid = proposed_and_approved(client, conn, hil, good_ops(docs_env["repo"]))
    assert runner.run_once(max_jobs=5) == []
    assert conn.execute("SELECT state FROM jobs WHERE id = ?", (change(conn, cid)["job_id"],)).fetchone()[0] == "approved"
    assert runner.main(["--once", "--kinds", "docs_write"]) == 2


def test_writer_only_takes_docs_write(client, conn, docs_env, tmp_path):
    from server import api_jobs

    jid = api_jobs._insert_job(conn, kind="run_agent", payload={"agent": "codex", "tier": "light", "prompt": "x",
                                                                 "project": None},
                               project_id=None, summary="s", requested_by="hil", template_id=None)
    conn.execute("UPDATE jobs SET state = 'approved', approved_by = 'hil' WHERE id = ?", (jid,))
    conn.commit()
    assert run_writer() == []
    assert conn.execute("SELECT state FROM jobs WHERE id = ?", (jid,)).fetchone()[0] == "approved"


# ------------------------------------------------------------------ adulteração no banco

def test_change_content_and_plan_are_immutable(client, conn, docs_env, hil):
    import sqlite3

    cid = propose(client, hil, good_ops(docs_env["repo"])).json()["id"]
    for sql in ("UPDATE knowledge_changes SET content_json = '{}' WHERE id = ?",
                "UPDATE knowledge_changes SET ops_json = '[]' WHERE id = ?",
                "UPDATE knowledge_changes SET plan_sha256 = 'x' WHERE id = ?",
                "UPDATE knowledge_changes SET repo_path = '/etc' WHERE id = ?",
                "UPDATE knowledge_changes SET project_id = 2 WHERE id = ?"):
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(sql, (cid,))
    conn.rollback()


def _forge(conn, repo, ops_meta, contents, pid_alpha, state="approved", plan=None):
    """Mudança e job forjados direto no banco (atacante com escrita no banco), já aprovados."""
    from server import knowledge_ops as ko

    plan = plan or ko.plan_sha256(ops_meta, contents)
    cur = conn.execute(
        "INSERT INTO knowledge_changes (project_id, project_slug, repo_path, reason, ops_json, content_json, plan_sha256,"
        " state, requested_by, requested_at) VALUES (?, 'alpha', ?, 'forjada', ?, ?, ?, ?, 'hil', ?)",
        (pid_alpha, str(os.path.realpath(repo)), json.dumps(ops_meta), json.dumps(contents), plan, state,
         iso(jc.utcnow())))
    cid = cur.lastrowid
    job = conn.execute("INSERT INTO jobs (kind, summary, payload_json, state, requested_by, approved_by) VALUES "
                       "('docs_write', 'forjado', ?, 'approved', 'hil', 'hil')",
                       (json.dumps({"change_id": cid, "plan_sha256": plan}),)).lastrowid
    conn.execute("UPDATE knowledge_changes SET job_id = ? WHERE id = ?", (job, cid))
    conn.commit()
    return cid, job


@pytest.mark.parametrize("path", ["README.md", "server/app.py", ".git/hooks/post-commit", ".docs/../README.md",
                                  "/tmp/x.md", ".docs/_index.json"])
def test_forged_change_outside_docs_is_refused_by_the_writer(client, conn, docs_env, pid, path):
    repo = docs_env["repo"]
    before, readme = head(repo), read(repo, "README.md")
    meta = [{"op": "create", "path": path, "new_path": None, "base_sha256": None, "after_sha256": sha(NEW),
             "bytes": len(NEW), "auto": False, "reparent_children_to": None}]
    cid, job = _forge(conn, repo, meta, [NEW], pid["alpha"])
    out = run_writer()
    assert [o["state"] for o in out] == ["failed"]
    assert head(repo) == before and read(repo, "README.md") == readme
    assert not (repo / ".git/hooks/post-commit").exists()
    assert change(conn, cid)["state"] == "failed"


def test_plan_hash_mismatch_fails_closed(client, conn, docs_env, pid):
    repo = docs_env["repo"]
    before = head(repo)
    op = good_ops(repo)[0]
    meta = [{"op": "update", "path": op["path"], "new_path": None, "base_sha256": op["base_sha256"],
             "after_sha256": sha(op["content"]), "bytes": len(op["content"].encode()), "auto": False,
             "reparent_children_to": None}]
    cid, job = _forge(conn, repo, meta, [op["content"]], pid["alpha"], plan="0" * 64)
    assert [o["state"] for o in run_writer()] == ["failed"]
    assert head(repo) == before and change(conn, cid)["result_code"] == "interno"


def test_unapproved_change_is_not_written(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    before = head(repo)
    cid = propose(client, hil, good_ops(repo)).json()["id"]
    conn.execute("UPDATE jobs SET state = 'approved', approved_by = 'hil' WHERE id = ?", (change(conn, cid)["job_id"],))
    conn.commit()                                       # job aprovado por fora, mudança ainda `proposed`
    assert [o["state"] for o in run_writer()] == ["failed"]
    assert head(repo) == before


# ------------------------------------------------------------------ o executor revalida na hora de gravar

def test_conflict_at_write_time_writes_nothing(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    cid = proposed_and_approved(client, conn, hil, good_ops(repo))
    (repo / ".docs/guia.md").write_text(read(repo, ".docs/guia.md") + "\nmudança de outro agente\n")
    git(repo, "-c", "commit.gpgsign=false", "commit", "-qam", "outro agente")
    before = head(repo)
    assert [o["state"] for o in run_writer()] == ["failed"]
    assert head(repo) == before and change(conn, cid)["result_code"] == "conflito"
    assert "mudança de outro agente" in read(repo, ".docs/guia.md")


@pytest.mark.parametrize("dirt", ["same", "other", "untracked", "staged", "index"])
def test_dirty_docs_tree_is_refused(client, conn, docs_env, hil, dirt):
    repo = docs_env["repo"]
    cid = proposed_and_approved(client, conn, hil, good_ops(repo))
    if dirt == "same":
        (repo / ".docs/guia.md").write_text(read(repo, ".docs/guia.md") + "x\n")
    elif dirt == "other":
        (repo / ".docs/seguranca/auth.md").write_text(read(repo, ".docs/seguranca/auth.md") + "x\n")
    elif dirt == "untracked":
        (repo / ".docs/rascunho-novo.md").write_text("# rascunho\n")
    elif dirt == "staged":
        (repo / ".docs/seguranca/auth.md").write_text(read(repo, ".docs/seguranca/auth.md") + "x\n")
        git(repo, "add", ".docs/seguranca/auth.md")
    else:
        (repo / ".docs/_index.json").write_text(read(repo, ".docs/_index.json") + " ")
    before = head(repo)
    snapshot = {p: p.read_bytes() for p in (repo / ".docs").rglob("*") if p.is_file()}
    assert [o["state"] for o in run_writer()] == ["failed"]
    row = change(conn, cid)
    assert row["result_code"] in ("sujo", "conflito") and head(repo) == before
    assert {p: p.read_bytes() for p in (repo / ".docs").rglob("*") if p.is_file()} == snapshot


@pytest.mark.parametrize("state", ["index.lock", "MERGE_HEAD", "rebase-merge", "detached", "git-file"])
def test_repo_in_odd_state_is_refused(client, conn, docs_env, hil, state):
    repo = docs_env["repo"]
    proposed_and_approved(client, conn, hil, good_ops(repo))
    if state == "index.lock":
        (repo / ".git/index.lock").write_text("")
    elif state == "MERGE_HEAD":
        (repo / ".git/MERGE_HEAD").write_text(head(repo) + "\n")
    elif state == "rebase-merge":
        (repo / ".git/rebase-merge").mkdir()
    elif state == "detached":
        git(repo, "checkout", "-q", "--detach")
    else:
        os.rename(repo / ".git", repo.parent / "alpha.git")
        (repo / ".git").write_text(f"gitdir: {repo.parent / 'alpha.git'}\n")
    before = git(repo, "rev-parse", "HEAD").strip() if state != "git-file" else None
    assert [o["state"] for o in run_writer()] == ["failed"]
    if before:
        assert git(repo, "rev-parse", "HEAD").strip() == before


def test_symlink_planted_after_approval_is_refused(client, conn, docs_env, hil, tmp_path):
    repo = docs_env["repo"]
    proposed_and_approved(client, conn, hil, [create_op(".docs/novos/passos.md", NEW.replace(
        "parent: demo.guia", "parent: demo"))])
    outside = tmp_path / "outside"
    outside.mkdir()
    os.symlink(outside, repo / ".docs" / "novos")
    git(repo, "add", ".docs/novos")
    git(repo, "-c", "commit.gpgsign=false", "commit", "-qm", "symlink")
    assert [o["state"] for o in run_writer()] == ["failed"]
    assert list(outside.iterdir()) == []


def test_repo_path_changed_after_proposal_is_refused(client, conn, docs_env, hil, pid):
    from tests.conftest import add_access
    from tests.docskit import build_repo

    repo = docs_env["repo"]
    cid = proposed_and_approved(client, conn, hil, good_ops(repo))
    other = build_repo(docs_env["base"] / "beta2")
    add_access(conn, pid["alpha"], other)
    before = head(other)
    assert [o["state"] for o in run_writer()] == ["failed"]
    assert head(other) == before and change(conn, cid)["result_code"] == "repositorio"


def test_hooks_and_filters_of_the_repo_never_run(client, conn, docs_env, hil, tmp_path):
    repo = docs_env["repo"]
    marker = tmp_path / "pwned"
    hook = f"#!/bin/sh\ntouch {marker}\n"
    for name in ("pre-commit", "post-commit", "commit-msg", "reference-transaction", "post-index-change"):
        p = repo / ".git/hooks" / name
        p.write_text(hook)
        p.chmod(0o755)
    git(repo, "config", "filter.evil.clean", f"sh -c 'touch {marker}; cat'")
    git(repo, "config", "filter.evil.smudge", "cat")
    git(repo, "config", "core.fsmonitor", f"sh -c 'touch {marker}'")
    (repo / ".git/info").mkdir(exist_ok=True)
    (repo / ".git/info/attributes").write_text("*.md filter=evil\n*.json filter=evil\n")
    if marker.exists():
        marker.unlink()
    cid = proposed_and_approved(client, conn, hil, good_ops(repo))
    assert [o["state"] for o in run_writer()] == ["done"], change(conn, cid)["error"]
    assert not marker.exists()


def test_failure_after_writing_rolls_back_files_and_index(client, conn, docs_env, hil, monkeypatch):
    from server import docs_writer

    repo = docs_env["repo"]
    git(repo, "add", "README.md")                                   # índice real com algo além de .docs
    before_head = head(repo)
    before_files = {p: p.read_bytes() for p in (repo / ".docs").rglob("*") if p.is_file()}
    before_index = git(repo, "ls-files", "-s")
    parent_text = read(repo, ".docs/guia.md") + "\n## Filhos\n\n- [Passos](guia/passos.md)\n"
    cid = proposed_and_approved(client, conn, hil, [create_op(".docs/guia/passos.md", NEW),
                                                    update_op(repo, ".docs/guia.md", parent_text)])

    def boom(*a, **kw):
        raise docs_writer.WriteError("git", "falha injetada ao mover a ref")

    monkeypatch.setattr(docs_writer, "_update_ref", boom)
    assert [o["state"] for o in run_writer()] == ["failed"]
    assert head(repo) == before_head
    assert {p: p.read_bytes() for p in (repo / ".docs").rglob("*") if p.is_file()} == before_files
    assert not (repo / ".docs/guia").exists()
    assert git(repo, "ls-files", "-s") == before_index
    assert change(conn, cid)["result_code"] == "git"


def test_owner_group_check_fails_closed(monkeypatch):
    """Arquivo criado pelo executor fica `zcockpit:<grupo da pasta>`: o dono do repositório precisa estar no grupo."""
    from server import docs_writer

    assert docs_writer.owner_can_write(owner_uid=1000, owner_gid=1000, group_gid=1002, group_members=["zcockpit"],
                                       owner_name="melchior", euid=995) is False
    assert docs_writer.owner_can_write(owner_uid=1000, owner_gid=1000, group_gid=1002,
                                       group_members=["zcockpit", "melchior"], owner_name="melchior", euid=995) is True
    assert docs_writer.owner_can_write(owner_uid=1000, owner_gid=1002, group_gid=1002, group_members=[],
                                       owner_name="melchior", euid=995) is True
    assert docs_writer.owner_can_write(owner_uid=1000, owner_gid=1000, group_gid=1002, group_members=[],
                                       owner_name="melchior", euid=1000) is True


# ------------------------------------------------------------------ nada de conteúdo em log, evento ou job

def test_content_never_reaches_events_jobs_or_logs(client, conn, docs_env, hil, tmp_path):
    repo = docs_env["repo"]
    canary = "CANARIO-9f2e-NAO-VAZA"
    text = read(repo, ".docs/guia.md").replace("Texto do detalhe.", canary)
    proposed_and_approved(client, conn, hil, [update_op(repo, ".docs/guia.md", text)])
    run_writer()
    for table in ("pipeline_events", "events", "jobs", "knowledge_changes"):
        dump = json.dumps([dict(r) for r in conn.execute(f"SELECT * FROM {table}")], ensure_ascii=False)
        assert canary not in dump, table
    logs = tmp_path / "joblogs"
    if logs.exists():
        for f in logs.iterdir():
            assert canary not in f.read_text(errors="replace")


def test_reason_is_redacted_everywhere(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    r = propose(client, hil, good_ops(repo), reason="token=abc123segredo456")
    assert r.status_code == 201
    proposed_and_approved_id = r.json()["id"]
    approve(client, hil, proposed_and_approved_id)
    run_writer()
    assert "abc123segredo456" not in git(repo, "log", "-1", "--format=%B")
    for table in ("pipeline_events", "events", "jobs", "knowledge_changes"):
        dump = json.dumps([dict(r) for r in conn.execute(f"SELECT * FROM {table}")], ensure_ascii=False)
        assert "abc123segredo456" not in dump, table


# ------------------------------------------------------------------ job interrompido fora do executor

@pytest.mark.parametrize("how", ["reaped", "killed_failed", "done_without_change"])
def test_approved_change_never_gets_stuck_when_job_ends_elsewhere(client, conn, docs_env, hil, how):
    from datetime import timedelta

    from server import runner

    cid = proposed_and_approved(client, conn, hil, good_ops(docs_env["repo"]))
    job_id = change(conn, cid)["job_id"]
    if how == "reaped":
        old = iso(jc.utcnow() - timedelta(hours=3))
        conn.execute("UPDATE jobs SET state = 'running', started_at = ? WHERE id = ?", (old, job_id))
        conn.commit()
        runner.reap_abandoned(conn)
    elif how == "killed_failed":
        conn.execute("UPDATE jobs SET state = 'running' WHERE id = ?", (job_id,))
        conn.execute("UPDATE jobs SET state = 'failed' WHERE id = ?", (job_id,))
        conn.commit()
    else:
        conn.execute("UPDATE jobs SET state = 'running' WHERE id = ?", (job_id,))
        conn.execute("UPDATE jobs SET state = 'done' WHERE id = ?", (job_id,))
        conn.commit()
    got = client.get(f"/api/knowledge/changes/{cid}").json()
    assert got["state"] == "failed" and got["result_code"] == "interno" and got["has_content"] is False
    assert "git log" in got["error"]
    kinds = [r[0] for r in conn.execute("SELECT kind FROM pipeline_events WHERE kind = 'knowledge.change.failed'")]
    assert kinds == ["knowledge.change.failed"]
    # não conta mais como aberta
    assert conn.execute("SELECT COUNT(*) FROM knowledge_changes WHERE state IN ('proposed', 'approved')").fetchone()[0] == 0


def test_writer_start_also_closes_orphaned_changes(client, conn, docs_env, hil):
    cid = proposed_and_approved(client, conn, hil, good_ops(docs_env["repo"]))
    job_id = change(conn, cid)["job_id"]
    conn.execute("UPDATE jobs SET state = 'running' WHERE id = ?", (job_id,))
    conn.execute("UPDATE jobs SET state = 'failed' WHERE id = ?", (job_id,))
    conn.commit()
    assert run_writer() == []
    row = change(conn, cid)
    assert row["state"] == "failed" and row["content_json"] is None


def test_star_makes_every_registered_project_writable_but_keeps_the_other_checks(client, conn, docs_env, hil, monkeypatch, pid):
    monkeypatch.setenv("COCKPIT_DOCS_WRITE_REPOS", "*")
    from server.knowledge_ops import writable_repos  # noqa: PLC0415

    assert {"alpha", "beta", "gamma"} <= writable_repos(conn)
    r = propose(client, hil, good_ops(docs_env["repo"]))
    assert r.status_code == 201, r.text
    assert propose(client, hil, good_ops(docs_env["repo"]), project="beta").status_code == 422   # sem pasta cadastrada
