"""Blue tests for junior/padrao/senior tiers, per-executor tier config, and legacy compatibility."""

from __future__ import annotations

import pytest

from server import runner
from server.api_executors import require_local_owner
from tests.blue.test_executors_blue import HIL, args, owner, patch, programs  # noqa: F401
from tests.blue.test_project_flow_blue import create, env, tasks_of  # noqa: F401


def _dispatch_and_run(client, agent: str, tier: str) -> str:
    assert create(client).status_code in (201, 409)
    task = tasks_of(client, "bots-discord")[0]
    client.patch(f"/api/tasks/{task['id']}", json={"status": "aberta"}, headers=HIL)
    r = client.post(f"/api/tasks/{task['id']}/dispatch", json={"agent": agent, "tier": tier}, headers=HIL)
    assert r.status_code == 201, r.text
    client.post(f"/api/jobs/{r.json()['job']['id']}/approve", headers=HIL)
    return runner.run_once(kinds=["run_agent"])[0]["state"]


@pytest.mark.parametrize("tier", ["junior", "padrao", "senior", "light", "heavy"])
def test_dispatch_accepts_new_and_legacy_tiers(client, env, tier):
    assert create(client).status_code in (201, 409)
    task = tasks_of(client, "bots-discord")[0]
    r = client.post(f"/api/tasks/{task['id']}/dispatch", json={"agent": "codex", "tier": tier}, headers=HIL)
    assert r.status_code == 201, r.text
    assert r.json()["job"]["payload"]["tier"] == tier


def test_malice_ships_with_default_junior_padrao_senior_efforts(client, programs, owner):
    data = client.get("/api/executors").json()
    malice = next(e for e in data["executors"] if e["slug"] == "malice")
    assert malice["tiers"]["junior"] == {"model": None, "effort": "low"}
    assert malice["tiers"]["padrao"] == {"model": None, "effort": "medium"}
    assert malice["tiers"]["senior"] == {"model": None, "effort": "high"}

    assert _dispatch_and_run(client, "malice", "junior") == "done"
    sent = args(programs, "docker")
    assert "--reasoning" in sent and sent[sent.index("--reasoning") + 1] == "low"
    assert "-m" not in sent


def test_agy_ships_with_default_junior_padrao_senior_tiers(client, programs, owner):
    data = client.get("/api/executors").json()
    agy = next(e for e in data["executors"] if e["slug"] == "agy")
    assert agy["tiers"]["junior"]["model"] == "gemini-4-hydrogen-low"
    assert agy["tiers"]["junior"]["effort"] == "low"
    assert agy["tiers"]["padrao"]["model"] == "gemini-4-neon-medium"
    assert agy["tiers"]["padrao"]["effort"] == "medium"
    assert agy["tiers"]["senior"]["model"] == "gemini-4-neon-high"
    assert agy["tiers"]["senior"]["effort"] == "high"

    assert _dispatch_and_run(client, "agy", "senior") == "done"
    sent = args(programs, "agy")
    assert "--model" in sent and sent[sent.index("--model") + 1] == "gemini-4-neon-high"
    assert "--effort" in sent and sent[sent.index("--effort") + 1] == "high"


def test_executor_custom_tiers_override_model_and_effort_per_level(client, programs, owner):
    r = patch(client, "codex", tiers={
        "junior": {"model": "m-jr", "effort": "low"},
        "padrao": {"model": "m-std", "effort": "medium"},
        "senior": {"model": "m-sr", "effort": "high"},
    })
    assert r.status_code == 200, r.text
    assert r.json()["tiers"]["senior"] == {"model": "m-sr", "effort": "high"}

    for tier, expected_model, expected_effort in (
        ("junior", "m-jr", "low"),
        ("padrao", "m-std", "medium"),
        ("senior", "m-sr", "high"),
    ):
        assert _dispatch_and_run(client, "codex", tier) == "done"
        sent = args(programs, "codex")
        assert "-m" in sent and sent[sent.index("-m") + 1] == expected_model
        assert f"model_reasoning_effort={expected_effort}" in sent


def test_executor_rejects_unknown_tier_key_or_bad_effort(client, owner):
    r1 = patch(client, "codex", tiers={"estagiario": {"model": "m1"}})
    assert r1.status_code == 422
    r2 = patch(client, "codex", tiers={"senior": {"effort": "turbo"}})
    assert r2.status_code == 422


def test_run_grants_match_legacy_and_canonical_tiers(client, conn, monkeypatch):
    from server import jobs_core as jc
    from server import run_grants
    from server.api_run_grants import require_local_owner as grant_owner
    from server.auth import Principal

    monkeypatch.setitem(client.app.dependency_overrides, grant_owner,
                        lambda: Principal(kind="human", id="hil", display="hil", via="local"))
    r = client.put("/api/agents/codex/run-grant", json={
        "auto_run": True, "tiers": ["junior", "padrao"], "repos": None,
        "daily_limit": None, "expires_at": None, "allow_sensitive": False,
    }, headers=HIL)
    assert r.status_code == 200, r.text
    now = jc.utcnow()
    t = {"title": "Ajustar tela", "body": ""}
    g_jr, _ = run_grants.evaluate(conn, agent="codex", tier="light", project_slug="z-cockpit", task=t, now=now)
    g_std, _ = run_grants.evaluate(conn, agent="codex", tier="padrao", project_slug="z-cockpit", task=t, now=now)
    g_sr, _ = run_grants.evaluate(conn, agent="codex", tier="senior", project_slug="z-cockpit", task=t, now=now)
    assert g_jr is not None and g_std is not None and g_sr is None

    r2 = client.put("/api/agents/codex/run-grant", json={
        "auto_run": True, "tiers": ["light"], "repos": None,
        "daily_limit": None, "expires_at": None, "allow_sensitive": False,
    }, headers=HIL)
    assert r2.status_code == 200, r2.text
    g_jr2, _ = run_grants.evaluate(conn, agent="codex", tier="junior", project_slug="z-cockpit", task=t, now=now)
    g_sr2, _ = run_grants.evaluate(conn, agent="codex", tier="senior", project_slug="z-cockpit", task=t, now=now)
    assert g_jr2 is not None and g_sr2 is None
