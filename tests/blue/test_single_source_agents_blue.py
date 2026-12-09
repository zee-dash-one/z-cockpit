"""Regra da fonte única (.docs/fonte-unica.md): a lista de agentes e o que cada tipo permite moram em `server/executors.py`.
Nenhum outro módulo do servidor repete a lista à mão."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from server import executors as ex
from server import jobs_core as jc
from server import routines

SERVER = Path(__file__).resolve().parents[2] / "server"


def test_every_type_says_what_the_rest_of_the_system_needs():
    for slug, t in ex.TYPES.items():
        assert isinstance(t["on_request"], bool), slug
        assert isinstance(t["direct"], bool), slug
        assert t["provider"], slug


def test_job_agent_lists_come_from_the_registry():
    assert jc.AGENTS == tuple(k for k, v in ex.TYPES.items() if not v["on_request"])
    assert jc.ON_REQUEST_AGENTS == tuple(k for k, v in ex.TYPES.items() if v["on_request"])
    assert jc.AGENTS == ("claude", "codex", "gemini", "opencode", "agy")
    assert jc.ON_REQUEST_AGENTS == ("malice", "grok")


def test_routine_agent_choice_follows_the_registry():
    for agent in jc.AGENTS:
        routines.RodarAgenteParams(agente=agent, tier="light", tarefa_id=1)
    for agent in jc.ON_REQUEST_AGENTS:
        with pytest.raises(ValueError):
            routines.RodarAgenteParams(agente=agent, tier="light", tarefa_id=1)


def test_api_serves_the_flags_the_screens_use(client):
    types = {t["id"]: t for t in client.get("/api/executors").json()["types"]}
    assert set(types) == set(ex.TYPES)
    for slug, t in ex.TYPES.items():
        assert types[slug]["on_request"] is t["on_request"]
        assert types[slug]["provider"] == t["provider"]
        assert types[slug]["quota_prefixes"] == list(t["quota_prefixes"])
        assert types[slug]["ask_first"] is t["ask_first"]
    assert types["malice"]["quota_prefixes"] == ["openrouter-"], "the 9router accounts are the MALICE limit"


AGENT_LIST = re.compile(r"""["'](claude|codex|gemini|opencode|agy|malice|grok)["']\s*,\s*["'](claude|codex|gemini|opencode|agy|malice|grok)["']""")


def test_no_module_but_the_registry_spells_a_list_of_agents():
    offenders = []
    for path in sorted(SERVER.rglob("*.py")):
        if path.name == "executors.py":
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if AGENT_LIST.search(line):
                offenders.append(f"{path.relative_to(SERVER)}:{n}: {line.strip()[:90]}")
    assert offenders == []


def test_the_9router_status_comes_from_its_collector_not_from_a_fixed_word(client, conn):  # noqa: F811
    assert client.get("/api/agents/overview").json()["9router"] == "não monitorado"   # collector never ran
    now = "2026-12-09T20:00:00Z"
    conn.execute("INSERT INTO collector_runs (collector, ok, started_at, ended_at, items, error) VALUES ('ninerouter', 0, ?, ?, 0, 'x')", (now, now))
    conn.commit()
    assert client.get("/api/agents/overview").json()["9router"] == "falhou"
