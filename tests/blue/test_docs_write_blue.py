"""Azuis da gestão de docs (fase 2): validar, propor, aprovar e gravar (job `docs_write`) com commit git.

Fluxo: `POST /api/knowledge/changes` (só o hil, sessão local) grava a mudança e um job `docs_write` `requested`;
`POST /api/knowledge/changes/{id}/approve` aprova; `server.docs_writer` grava em `.docs/`, refaz o `_index.json` e faz
um commit só com esses caminhos. Repositórios sempre temporários.
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from tests.authkit import ALL, add_agent, bearer, local_mode  # noqa: F401
from tests.docskit import (AUTHOR_EMAIL, AUTHOR_NAME, approve, changed_in, create_op, delete_op, docs_env,  # noqa: F401
                           git, head, hil, leaf, propose, read, run_writer, sha, update_op)
from tests.zkkit import node
from zk import core as zk

NEW = leaf("demo.guia.passos", "Passos", "demo.guia",
           body="## Primeiro passo\n\nRode `zk validate` antes do commit.\n\n### Exemplo\n\n```sh\nzk validate\n```\n")


def flow(client, hil, ops, reason="ajuste de teste"):
    r = propose(client, hil, ops, reason=reason)
    assert r.status_code == 201, r.text
    ch = r.json()
    assert ch["state"] == "proposed" and ch["job"]["state"] == "requested"
    r = approve(client, hil, ch["id"])
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "approved" and r.json()["job"]["state"] == "approved"
    out = run_writer()
    assert [o["state"] for o in out] == ["done"], out
    got = client.get(f"/api/knowledge/changes/{ch['id']}").json()
    assert got["state"] == "applied", got
    return got


# ------------------------------------------------------------------ validar (sem gravar)

def test_validate_reports_ok_and_after_hash_without_writing(client, conn, docs_env):
    repo = docs_env["repo"]
    before = head(repo)
    r = client.post("/api/knowledge/validate", json={"project": "alpha", "ops": [create_op(".docs/guia/passos.md", NEW)]},
                    headers={"X-Actor": "hil"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is True and out["errors"] == []
    op = out["ops"][0]
    assert op["op"] == "create" and op["path"] == ".docs/guia/passos.md" and op["id"] == "demo.guia.passos"
    assert op["after_sha256"] == sha(NEW) and op["bytes"] == len(NEW.encode()) and op["tokens"] > 0
    assert not (repo / ".docs/guia/passos.md").exists() and head(repo) == before
    assert conn.execute("SELECT COUNT(*) FROM knowledge_changes").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_validate_reports_problems_by_line_and_code(client, conn, docs_env):
    bad = "---\nid: demo.guia.x\ntitle: a: b\n---\n\n# X\n\n## Detalhe\n\nsem contexto\n"
    r = client.post("/api/knowledge/validate", json={"project": "alpha", "ops": [create_op(".docs/guia/x.md", bad)]},
                    headers={"X-Actor": "hil"})
    assert r.status_code == 200
    out = r.json()
    assert out["ok"] is False
    syntax = [e for e in out["errors"] if e["code"] == "fm.syntax"]
    assert syntax and syntax[0]["line"] == 3 and syntax[0]["path"] == ".docs/guia/x.md" and syntax[0]["op"] == 0
    assert all({"level", "code", "path", "msg"} <= set(e) for e in out["errors"])


def test_validate_flags_missing_context_and_broken_link(client, conn, docs_env):
    text = node("demo.guia.y", "Y", "Y: quando ler.", parent="demo.guia", kind="guide", context="ok",
                body="## Veja\n\n[nada](nao-existe.md)\n")
    text = text.replace("## Contexto\n\nok\n\n", "")
    r = client.post("/api/knowledge/validate", json={"project": "alpha", "ops": [create_op(".docs/guia/y.md", text)]},
                    headers={"X-Actor": "hil"})
    codes = {e["code"] for e in r.json()["errors"]}
    assert {"doc.context", "link.broken"} <= codes


def test_validate_is_open_to_agents_with_token(client, conn, docs_env, local_mode):
    token = add_agent(conn, "codex", [("servidor", None, ALL)])
    r = client.post("/api/knowledge/validate", json={"project": "alpha", "ops": [create_op(".docs/guia/passos.md", NEW)]},
                    headers=bearer(token))
    assert r.status_code == 200 and r.json()["ok"] is True


def test_validate_warns_on_secret_looking_content(client, conn, docs_env):
    text = NEW.replace("Rode `zk validate` antes do commit.", "password=hunter2hunter2")
    r = client.post("/api/knowledge/validate", json={"project": "alpha", "ops": [create_op(".docs/guia/passos.md", text)]},
                    headers={"X-Actor": "hil"})
    out = r.json()
    assert any(w["code"] == "content.secret_suspect" for w in out["warnings"])


# ------------------------------------------------------------------ criar, alterar, excluir, mover

def test_create_flow_commits_doc_and_index_together(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    parent_text = read(repo, ".docs/guia.md") + "\n## Filhos\n\n- [Passos](guia/passos.md)\n"
    ch = flow(client, hil, [create_op(".docs/guia/passos.md", NEW), update_op(repo, ".docs/guia.md", parent_text)],
              reason="novo guia de passos")
    assert read(repo, ".docs/guia/passos.md") == NEW
    assert changed_in(repo) == {".docs/guia/passos.md", ".docs/guia.md", ".docs/_index.json"}
    assert ch["commit"] == head(repo)
    msg = git(repo, "log", "-1", "--format=%an <%ae>%n%cn <%ce>%n%B")
    assert f"{AUTHOR_NAME} <{AUTHOR_EMAIL}>" in msg.splitlines()[0] and f"{AUTHOR_NAME} <{AUTHOR_EMAIL}>" in msg.splitlines()[1]
    assert "docs(demo.guia.passos): create via cockpit" in msg and "novo guia de passos" in msg
    assert f"#{ch['id']}" in msg
    # o índice commitado está em dia com o que foi commitado (zk validate do repositório limpo)
    assert git(repo, "status", "--porcelain") == ""
    issues = [i for i in zk.scan(repo).validate() if i.level == "error"]
    assert issues == []
    idx = json.loads(read(repo, ".docs/_index.json"))
    assert "demo.guia.passos" in {d["id"] for d in idx["docs"]}
    assert {"demo.guia.passos"} <= set(next(d for d in idx["docs"] if d["id"] == "demo.guia")["children"])


def test_update_flow(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    text = read(repo, ".docs/seguranca/auth.md").replace("Texto do detalhe.", "Sessão de 12 h, cookie HttpOnly.")
    flow(client, hil, [update_op(repo, ".docs/seguranca/auth.md", text)])
    assert "12 h" in read(repo, ".docs/seguranca/auth.md")
    assert changed_in(repo) == {".docs/seguranca/auth.md", ".docs/_index.json"}


def test_update_without_index_change_commits_only_the_doc(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    text = read(repo, ".docs/seguranca/auth.md").replace("Texto do detalhe.", "Texto do detalhe.\n\nlinha dois")
    flow(client, hil, [update_op(repo, ".docs/seguranca/auth.md", text)])
    # trocar só a caixa de uma linha que não é resumo de seção não muda tokens nem metadados: o índice fica igual
    text = read(repo, ".docs/seguranca/auth.md").replace("linha dois", "linha DOIS")
    flow(client, hil, [update_op(repo, ".docs/seguranca/auth.md", text)])
    assert changed_in(repo) == {".docs/seguranca/auth.md"}


def test_delete_leaf_with_parent_link_update_is_recoverable_by_git(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    area = read(repo, ".docs/seguranca.md").replace("- [Segredos](seguranca/segredos.md)\n", "")
    old = read(repo, ".docs/seguranca/segredos.md")
    before = head(repo)
    flow(client, hil, [delete_op(repo, ".docs/seguranca/segredos.md"), update_op(repo, ".docs/seguranca.md", area)])
    assert not (repo / ".docs/seguranca/segredos.md").exists()
    assert changed_in(repo) == {".docs/seguranca/segredos.md", ".docs/seguranca.md", ".docs/_index.json"}
    assert git(repo, "show", f"{before}:.docs/seguranca/segredos.md") == old
    git(repo, "-c", "commit.gpgsign=false", "revert", "--no-edit", "HEAD")
    assert read(repo, ".docs/seguranca/segredos.md") == old


def test_delete_node_with_children_moves_them_to_given_parent(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    root = read(repo, ".docs/INDEX.md").replace(
        "- [Segurança](seguranca.md): quem pode o quê.\n",
        "- [Autenticação](seguranca/auth.md)\n- [Segredos](seguranca/segredos.md)\n")
    ch = flow(client, hil, [delete_op(repo, ".docs/seguranca.md", reparent_children_to="demo"),
                            update_op(repo, ".docs/INDEX.md", root)])
    assert not (repo / ".docs/seguranca.md").exists()
    for rel in (".docs/seguranca/auth.md", ".docs/seguranca/segredos.md"):
        assert "\nparent: demo\n" in read(repo, rel)
    auto = [o for o in ch["ops"] if o["auto"]]
    assert {o["path"] for o in auto} == {".docs/seguranca/auth.md", ".docs/seguranca/segredos.md"}
    assert all(o["op"] == "update" for o in auto)
    assert [i for i in zk.scan(repo).validate() if i.level == "error"] == []


def test_move_with_link_fix_in_same_change(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    area = read(repo, ".docs/seguranca.md").replace("seguranca/auth.md", "seguranca/login.md")
    ops = [{"op": "move", "path": ".docs/seguranca/auth.md", "new_path": ".docs/seguranca/login.md",
            "base_sha256": sha((repo / ".docs/seguranca/auth.md").read_bytes())},
           update_op(repo, ".docs/seguranca.md", area)]
    flow(client, hil, ops)
    assert not (repo / ".docs/seguranca/auth.md").exists()
    assert "id: demo.seguranca.auth" in read(repo, ".docs/seguranca/login.md")
    assert changed_in(repo) >= {".docs/seguranca/auth.md", ".docs/seguranca/login.md", ".docs/seguranca.md"}


def test_unrelated_staged_file_stays_staged_and_out_of_commit(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    (repo / "server/app.py").write_text("print('mudou')\n")
    git(repo, "add", "server/app.py")
    (repo / "README.md").write_text("# Demo alterado\n")           # alterado e não preparado
    text = read(repo, ".docs/guia.md").replace("Texto do detalhe.", "Texto novo do guia.")
    flow(client, hil, [update_op(repo, ".docs/guia.md", text)])
    assert "server/app.py" not in changed_in(repo) and "README.md" not in changed_in(repo)
    status = git(repo, "status", "--porcelain").splitlines()
    assert "M  server/app.py" in status and " M README.md" in status
    assert not any(".docs/" in ln for ln in status)


def test_audit_events_and_knowledge_collect_request(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    text = read(repo, ".docs/guia.md").replace("Texto do detalhe.", "Outro texto.")
    ch = flow(client, hil, [update_op(repo, ".docs/guia.md", text)])
    kinds = [r["kind"] for r in conn.execute("SELECT kind FROM pipeline_events WHERE kind LIKE 'knowledge.change.%' "
                                             "ORDER BY id")]
    assert kinds == ["knowledge.change.proposed", "knowledge.change.approved", "knowledge.change.applied"]
    det = json.loads(conn.execute("SELECT detail_json FROM pipeline_events WHERE kind = 'knowledge.change.applied'")
                     .fetchone()[0])
    assert det["mudanca"] == ch["id"] and det["commit"] == ch["commit"] and det["projeto"] == "alpha"
    assert conn.execute("SELECT COUNT(*) FROM collect_requests WHERE collector = 'knowledge' AND state = 'requested'"
                        ).fetchone()[0] == 1
    job = conn.execute("SELECT * FROM jobs WHERE id = ?", (ch["job_id"],)).fetchone()
    assert job["kind"] == "docs_write" and job["state"] == "done" and job["approved_by"] == "hil"
    assert job["requested_by"] == "hil"


def test_reads_never_return_content_and_content_is_purged(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    canary = "CANARIO-CONTEUDO-7c1f"
    text = read(repo, ".docs/guia.md").replace("Texto do detalhe.", canary)
    r = propose(client, hil, [update_op(repo, ".docs/guia.md", text)])
    cid = r.json()["id"]
    assert canary not in r.text
    assert canary not in client.get("/api/knowledge/changes").text
    assert canary not in client.get(f"/api/knowledge/changes/{cid}").text
    r = client.get(f"/api/knowledge/changes/{cid}/content", headers=hil)
    assert r.status_code == 200 and canary in r.json()["ops"][0]["content"]
    approve(client, hil, cid)
    run_writer()
    row = conn.execute("SELECT content_json, state FROM knowledge_changes WHERE id = ?", (cid,)).fetchone()
    assert row["state"] == "applied" and row["content_json"] is None
    assert client.get(f"/api/knowledge/changes/{cid}/content", headers=hil).status_code == 410


def test_reject_purges_and_rejects_job(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    before = head(repo)
    text = read(repo, ".docs/guia.md").replace("Texto do detalhe.", "x")
    cid = propose(client, hil, [update_op(repo, ".docs/guia.md", text)]).json()["id"]
    r = client.post(f"/api/knowledge/changes/{cid}/reject", headers=hil)
    assert r.status_code == 200 and r.json()["state"] == "rejected" and r.json()["job"]["state"] == "rejected"
    assert run_writer() == [] and head(repo) == before
    assert conn.execute("SELECT content_json FROM knowledge_changes WHERE id = ?", (cid,)).fetchone()[0] is None
    assert approve(client, hil, cid).status_code == 409


def test_list_filters_by_project_and_state(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    text = read(repo, ".docs/guia.md").replace("Texto do detalhe.", "y")
    propose(client, hil, [update_op(repo, ".docs/guia.md", text)])
    out = client.get("/api/knowledge/changes", params={"project": "alpha", "state": "proposed"}).json()
    assert len(out["changes"]) == 1 and out["changes"][0]["ops"][0]["path"] == ".docs/guia.md"
    assert client.get("/api/knowledge/changes", params={"state": "applied"}).json()["changes"] == []


def test_expired_job_expires_the_change(client, conn, docs_env, hil, monkeypatch):
    from datetime import timedelta

    from server import jobs_core as jc

    repo = docs_env["repo"]
    text = read(repo, ".docs/guia.md").replace("Texto do detalhe.", "z")
    cid = propose(client, hil, [update_op(repo, ".docs/guia.md", text)]).json()["id"]
    later = jc.utcnow() + timedelta(hours=25)
    monkeypatch.setattr(jc, "utcnow", lambda: later)
    got = client.get(f"/api/knowledge/changes/{cid}").json()
    assert got["state"] == "expired" and got["job"]["state"] == "expired"
    assert conn.execute("SELECT content_json FROM knowledge_changes WHERE id = ?", (cid,)).fetchone()[0] is None


# ------------------------------------------------------------------ allowlist de jobs e migração

def test_docs_write_is_the_fifth_kind():
    from server import jobs_core as jc

    assert jc.KINDS == ("run_agent", "deploy", "restart_service", "backup", "docs_write", "script")
    assert "docs_write" not in jc.RUNNER_KINDS


def test_old_jobs_table_is_rebuilt_to_accept_docs_write(tmp_path):
    """Banco com a tabela `jobs` antiga (CHECK de 4 tipos): a migração recria a tabela, preserva ids e triggers."""
    from server import db

    path = str(tmp_path / "old.db")
    db.migrate(path)
    c = db.connect(path)
    sql = c.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'jobs'").fetchone()[0]
    assert "'docs_write'" in sql
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("DROP TABLE jobs")
    c.execute(sql.replace(", 'docs_write', 'script'", ""))  # a tabela como era antes (só os 4 primeiros tipos)
    c.execute("INSERT INTO jobs (id, kind, summary, payload_json, state, requested_by) VALUES "
              "(7, 'backup', 'b', '{\"target\": \"x\"}', 'done', 'hil'), "
              "(9, 'backup', 'c', '{\"target\": \"y\"}', 'requested', 'hil')")
    c.execute("INSERT INTO agent_runs (job_id, agent, task, status, started_at) VALUES (9, 'codex', 't', 'ok', 'x')")
    c.commit()
    with pytest.raises(sqlite3.DatabaseError):
        c.execute("INSERT INTO jobs (kind, summary, payload_json, requested_by) VALUES ('docs_write', 's', '{}', 'hil')")
    c.close()
    db.migrate(path)
    db.migrate(path)                                   # idempotente
    c = db.connect(path)
    assert [r["id"] for r in c.execute("SELECT id FROM jobs ORDER BY id")] == [7, 9]
    c.execute("INSERT INTO jobs (kind, summary, payload_json, requested_by) VALUES ('docs_write', 's', '{}', 'hil')")
    with pytest.raises(sqlite3.DatabaseError):
        c.execute("UPDATE jobs SET payload_json = '{}' WHERE id = 9")
    with pytest.raises(sqlite3.DatabaseError):
        c.execute("UPDATE jobs SET state = 'requested' WHERE id = 7")
    with pytest.raises(sqlite3.DatabaseError):
        c.execute("INSERT INTO jobs (kind, summary, payload_json, requested_by) VALUES ('shell', 's', '{}', 'hil')")
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    assert c.execute("SELECT job_id FROM agent_runs").fetchone()[0] == 9
    names = {r[0] for r in c.execute("SELECT name FROM sqlite_master")}
    assert {"knowledge_changes", "trg_jobs_terminal_state", "trg_jobs_payload_immutable", "idx_jobs_state"} <= names
    c.close()


def test_the_index_is_current_as_soon_as_the_change_is_written(client, conn, docs_env, hil):
    repo = docs_env["repo"]
    text = read(repo, ".docs/seguranca/auth.md").replace("Texto do detalhe.", "Sessão de 12 h.")
    flow(client, hil, [update_op(repo, ".docs/seguranca/auth.md", text)])
    row = conn.execute("SELECT sha256 FROM knowledge_docs WHERE path = ?", (".docs/seguranca/auth.md",)).fetchone()
    assert row is not None and row["sha256"] == sha(text)
