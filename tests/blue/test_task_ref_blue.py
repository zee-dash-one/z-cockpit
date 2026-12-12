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
    assert "código completo" in api_tasks.CITE and APP_URL in api_tasks.CITE and "nunca só o número" in api_tasks.CITE
    assert "{cite}" in api_tasks.DISPATCH_PROMPT and "{cite}" in api_tasks.MALICE_PROMPT
    # o texto do prompt continua montando (sem chave solta)
    text = api_tasks.DISPATCH_PROMPT.format(ref="devotio#05", title="x", repo="/r", slug="devotio", body="b", followup="", cite=api_tasks.CITE)
    assert "devotio#05" in text and "nunca só o número" in text
