"""Gestão de agentes: tipos fechados no código; modelo, esforço e liga/desliga no cadastro."""

from __future__ import annotations

import pytest

from server import executors as ex
from server import jobs_core as jc
from server import runner
from server.api_executors import require_local_owner
from tests.authkit import add_user, local_mode, session_headers  # noqa: F401  (local_mode é fixture)
from tests.blue.test_project_flow_blue import HIL, _script, create, env, tasks_of  # noqa: F401  (env é fixture)

SEEDS = ["claude", "codex", "gemini", "opencode", "agy", "malice", "grok"]


@pytest.fixture
def owner(client, monkeypatch):
    """O teste de autenticação fica à parte; os demais falam como o dono já autenticado."""
    monkeypatch.setitem(client.app.dependency_overrides, require_local_owner, lambda: None)


@pytest.fixture
def programs(env, monkeypatch):
    """Programas falsos que anotam os argumentos; `gate` anota as chamadas de cota."""
    made = {}
    for name, var in (("grok", "COCKPIT_GROK"), ("claude", "COCKPIT_CLAUDE"), ("codex", "COCKPIT_CODEX"),
                      ("gemini", "COCKPIT_GEMINI"), ("agy", "COCKPIT_AGY"), ("fallback", "COCKPIT_AGENT_FALLBACK"),
                      ("docker", "COCKPIT_DOCKER")):
        args = env["tmp"] / f"{name}.args"
        out = "RESULTADO: OK" if name == "docker" else "feito"
        monkeypatch.setenv(var, str(_script(env["tmp"] / f"{name}-bin", f'printf "%s\\n" "$@" > {args}\necho "{out}"\n')))
        made[name] = args
    gate = env["tmp"] / "gate.log"
    for name, var in (("control", "COCKPIT_AGENT_CONTROL"), ("rate", "COCKPIT_RATE_LIMITER")):
        monkeypatch.setenv(var, str(_script(env["tmp"] / f"{name}-bin", f'echo "{name} $*" >> {gate}\n')))
    made["gate"], made["tmp"] = gate, env["tmp"]
    return made


def run(client, agent):
    assert create(client).status_code in (201, 409)
    task = tasks_of(client, "bots-discord")[0]
    r = client.post(f"/api/tasks/{task['id']}/dispatch", json={"agent": agent, "tier": "light"}, headers=HIL)
    assert r.status_code == 201, r.text
    client.post(f"/api/jobs/{r.json()['job']['id']}/approve", headers=HIL)
    return runner.run_once(kinds=["run_agent"])[0]["state"]


def patch(client, slug, **body):
    return client.patch(f"/api/executors/{slug}", json=body, headers=HIL)


def add(client, **body):
    return client.post("/api/executors", json=body, headers=HIL)


def args(programs, name):
    return programs[name].read_text().splitlines()


def test_the_seven_current_agents_are_seeded_with_the_same_identifiers(client, owner):
    data = client.get("/api/executors").json()
    assert [e["slug"] for e in data["executors"]] == SEEDS
    assert all(e["enabled"] and e["builtin"] and e["model"] is None and e["effort"] is None for e in data["executors"])
    types = {t["id"]: t for t in data["types"]}
    assert types["gemini"]["efforts"] == [] and types["grok"]["efforts"] == ["low", "medium", "high", "xhigh"]


def test_a_new_agent_of_a_known_type_runs_with_its_model_and_effort(client, conn, programs, owner):
    r = add(client, name="Grok Opus", type="grok", model="claude-opus-5-5", effort="high")
    assert r.status_code == 201, r.text
    assert r.json()["slug"] == "grok-opus" and not r.json()["builtin"]
    assert run(client, "grok-opus") == "done"
    sent = args(programs, "grok")
    assert sent[:7] == ["--always-approve", "--sandbox", "disabled", "-m", "claude-opus-5-5", "--reasoning-effort", "high"]
    assert conn.execute("SELECT agent, model FROM agent_runs").fetchone()[:] == ("grok-opus", "claude-opus-5-5")
    assert "grok-opus" not in jc.AGENTS


@pytest.mark.parametrize("slug,expected", [
    ("claude", ["--model", "m1", "--effort", "low", "-p"]),
    ("codex", ["exec", "--skip-git-repo-check", "-m", "m1", "-c", "model_reasoning_effort=low"]),
])
def test_configured_script_agents_run_directly_with_the_quota_check(client, programs, slug, expected, owner):
    assert patch(client, slug, model="m1", effort="low").status_code == 200
    assert run(client, slug) == "done"
    assert args(programs, slug)[:len(expected)] == expected
    assert not programs["fallback"].exists()
    gate = programs["gate"].read_text()
    assert f"control check {slug} tokens 2000" in gate and f"control reserve {slug} tokens 2000" in gate
    assert f"rate record {slug} tokens 2000" in gate


def test_gemini_and_agy_flags(client, programs, owner):
    assert patch(client, "gemini", model="g1").status_code == 200
    assert run(client, "gemini") == "done"
    assert args(programs, "gemini")[:3] == ["-m", "g1", "-p"]


def test_without_model_or_effort_the_fallback_script_is_still_used(client, programs, owner):
    assert run(client, "claude") == "done"
    assert args(programs, "fallback")[:2] == ["claude-light", "2000"]
    assert not programs["claude"].exists()


def test_quota_refusal_stops_the_direct_run(client, programs, monkeypatch, owner):
    monkeypatch.setenv("COCKPIT_AGENT_CONTROL", str(_script(programs["tmp"] / "deny", "exit 1\n")))
    patch(client, "claude", effort="low")
    assert run(client, "claude") == "failed"
    assert not programs["claude"].exists()


def test_malice_takes_model_and_reasoning(client, programs, owner):
    patch(client, "malice", tiers={"junior": {"model": "prov/m", "effort": "minimal"}})
    assert run(client, "malice") == "done"
    sent = args(programs, "docker")
    i = sent.index("--oneshot")
    assert sent[i - 4:i] == ["-m", "prov/m", "--reasoning", "minimal"]


def test_opencode_fixed_model_and_effort(client, env, owner):
    assert patch(client, "opencode", model="a/um, b/dois", effort="high").status_code == 200
    assert run(client, "opencode") == "done"
    sent = env["args"].read_text().splitlines()
    assert "--standalone" not in sent
    assert sent[3:5] == ["-m", "a/um#high"]


@pytest.mark.parametrize("body", [
    {"model": "-x"}, {"model": "a b"}, {"model": "a;rm"}, {"model": "a#high"}, {"model": "a,b"},
    {"effort": "banana"},
])
def test_unsafe_model_or_unknown_effort_is_refused(client, body, owner):
    assert patch(client, "grok", **body).status_code == 422


def test_gemini_has_no_effort_and_bad_new_agents_are_refused(client, owner):
    assert patch(client, "gemini", effort="low").status_code == 422
    assert add(client, name="X", type="bash").status_code == 422
    assert add(client, name="Grok", type="grok").status_code == 422          # identificador em uso
    assert add(client, name="Runs", type="grok").status_code == 422          # reservado
    assert add(client, name="Hil", type="grok").status_code == 422
    assert add(client, name="!!", type="grok").status_code == 422


def test_empty_text_clears_model_and_effort(client, owner):
    patch(client, "grok", model="m1", effort="low")
    r = patch(client, "grok", model="", effort="")
    assert r.json()["model"] is None and r.json()["effort"] is None


def test_switched_off_agent_is_refused_and_a_waiting_job_does_not_run(client, programs, owner):
    assert create(client).status_code == 201
    task = tasks_of(client, "bots-discord")[0]
    job = client.post(f"/api/tasks/{task['id']}/dispatch", json={"agent": "grok", "tier": "light"}, headers=HIL).json()["job"]
    client.post(f"/api/jobs/{job['id']}/approve", headers=HIL)
    assert patch(client, "grok", enabled=False).status_code == 200
    assert runner.run_once(kinds=["run_agent"])[0]["state"] == "failed"
    assert not programs["grok"].exists()
    r = client.post(f"/api/tasks/{task['id']}/dispatch", json={"agent": "grok", "tier": "light"}, headers=HIL)
    assert r.status_code == 422, r.text


def test_only_the_owner_with_a_local_session_changes_agents(client):
    assert client.post("/api/executors", json={"name": "Z", "type": "grok"}).status_code in (401, 403)
    assert client.patch("/api/executors/grok", json={"enabled": False}).status_code in (401, 403)


def test_the_hil_local_session_is_enough(client, conn, local_mode):
    add_user(conn)
    headers = session_headers(client)
    assert client.patch("/api/executors/grok", json={"effort": "low"}, headers=headers).status_code == 200
