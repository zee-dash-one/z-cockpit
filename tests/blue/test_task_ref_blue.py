"""Azuis: toda tarefa tem `ref` (projeto#código) e `url`; o prompt do agente manda citar com isso."""

from __future__ import annotations

from server import api_tasks
from server.taskref import APP_URL, task_ref, task_url


def test_ref_and_url_in_task_and_context(client):
    t = client.post("/api/tasks", json={"scope": "projeto", "project": "alpha", "title": "Tarefa de teste"}).json()
    assert t["ref"] == f"alpha#{t['code']}"
    assert t["url"] == f"{APP_URL}#/tarefas?q=alpha%23{t['code']}"
    s = client.post("/api/tasks", json={"scope": "servidor", "title": "Tarefa do servidor"}).json()
    assert s["ref"] == f"servidor#{s['code']}"
    ctx = client.get("/api/agent/context?project=alpha").json()
    mine = next(x for x in ctx["tasks"]["project"] if x["id"] == t["id"])
    assert mine["ref"] == t["ref"] and mine["url"] == t["url"]
    assert next(x for x in ctx["tasks"]["servidor"] if x["id"] == s["id"])["ref"] == s["ref"]
    assert any("ref" in r and "id" in r for r in ctx["rules"])


def test_ref_helpers():
    assert task_ref("projeto", "devotio", "05") == "devotio#05"
    assert task_ref("servidor", None, "S-02.01") == "servidor#S-02.01"
    assert task_url("devotio#05").endswith("#/tarefas?q=devotio%2305")


def test_dispatch_prompts_tell_the_agent_how_to_cite():
    for default in (api_tasks.DEFAULT_DISPATCH, api_tasks.DEFAULT_MALICE):
        assert "{cite}" in default and "{body}" in default
    cite = api_tasks.DEFAULT_CITE.format(app=APP_URL)
    assert "código completo" in cite and APP_URL in cite and "nunca só o número" in cite
    text = api_tasks.DEFAULT_DISPATCH.format(ref="devotio#05", title="x", repo="/r", slug="devotio", body="b", followup="", cite=cite)
    assert "devotio#05" in text and "nunca só o número" in text


def test_job_carries_the_task_ref_and_prds_carry_the_doc_url(client):
    from server.taskref import ref_from_summary, doc_url
    t = client.post("/api/tasks", json={"scope": "projeto", "project": "alpha", "title": "Tarefa de teste", "assigned_to": "claude"}).json()
    r = client.post(f"/api/tasks/{t['id']}/dispatch", json={"agent": "claude", "tier": "light"})
    assert r.status_code in (200, 201, 202), r.text
    job = r.json().get("job") or r.json()
    assert job["task_ref"] == t["ref"] and job["task_url"] == t["url"]
    got = next(j for j in client.get("/api/jobs").json()["jobs"] if j["id"] == job["id"])
    assert got["task_ref"] == t["ref"]
    assert got["task_status"] == client.get(f"/api/tasks/{t['id']}").json()["status"]
    assert ref_from_summary("Tarefa devotio#05 → codex") == "devotio#05" and ref_from_summary("outra coisa") is None
    assert doc_url("cockpit.api.tarefas").endswith("#/conhecimento/cockpit.api.tarefas")
    assert doc_url("cockpit.api.tarefas", project="z-cockpit").endswith("#/conhecimento/cockpit.api.tarefas")
    assert doc_url("dark-channel-pipeline.prd", project="dark-channel-pipeline").endswith(
        "#/conhecimento/dark-channel-pipeline.prd?projeto=dark-channel-pipeline"
    )


def test_prd_list_url_includes_project_context(conn, client):
    pid = conn.execute("SELECT id FROM projects WHERE slug = 'alpha'").fetchone()["id"]
    conn.execute(
        "INSERT INTO knowledge_docs (project_id, kind, path, title, mtime, size, seen_at, doc_id, doc_kind, "
        "summary, tags_json, parent_id, status, updated, tokens) "
        "VALUES (?, 'doc', '.docs/prd.md', 'PRD Alpha', '2026-12-16', 100, '2026-12-16', 'alpha.prd', 'plan', "
        "'Resumo', '[\"prd\"]', NULL, 'stable', '2026-12-16', 50)",
        (pid,),
    )
    conn.commit()
    res = client.get("/api/projects/alpha/prds")
    assert res.status_code == 200
    prds = res.json()["prds"]
    assert len(prds) == 1
    assert prds[0]["url"].endswith("#/conhecimento/alpha.prd?projeto=alpha")
