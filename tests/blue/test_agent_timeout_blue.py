"""Run-agent time limit per level (junior/padrao/senior): budget in the prompt and a clear timeout report."""

from __future__ import annotations

import pytest

from server import config, runner
from tests.blue.test_dispatch_blue import HIL, _script, dispatch, env, make_task  # noqa: F401  (env is a fixture)


@pytest.fixture(autouse=True)
def _no_generic_override(monkeypatch):
    for tier in ("", "_JUNIOR", "_PADRAO", "_SENIOR"):
        monkeypatch.delenv(f"COCKPIT_JOB_TIMEOUT_RUN_AGENT{tier}", raising=False)


def test_default_limit_grows_with_the_level_and_legacy_names_map():
    assert config.agent_timeout("junior") == 900
    assert config.agent_timeout("padrao") == 1800
    assert config.agent_timeout("senior") == 3600
    assert config.agent_timeout("light") == 900
    assert config.agent_timeout("heavy") == 3600


def test_limit_stays_under_the_runner_unit_limit(monkeypatch):
    monkeypatch.setenv("COCKPIT_JOB_TIMEOUT_RUN_AGENT_SENIOR", "99999")
    assert config.agent_timeout("senior") == config.AGENT_TIMEOUT_MAX < 3900


def test_level_env_wins_over_generic_env(monkeypatch):
    monkeypatch.setenv("COCKPIT_JOB_TIMEOUT_RUN_AGENT", "120")
    monkeypatch.setenv("COCKPIT_JOB_TIMEOUT_RUN_AGENT_SENIOR", "2400")
    assert config.agent_timeout("junior") == 120
    assert config.agent_timeout("senior") == 2400


def test_prompt_tells_the_agent_its_time_budget(client, env):
    t = make_task(client)
    p = dispatch(client, t["id"], tier="senior").json()["job"]["payload"]["prompt"]
    assert "60 minutos" in p and "relatório" in p
    p2 = dispatch(client, make_task(client, title="Outra")["id"], tier="junior").json()["job"]["payload"]["prompt"]
    assert "15 minutos" in p2


def test_timeout_is_reported_as_timeout_not_as_bad_format(client, env, conn, monkeypatch):
    monkeypatch.setenv("COCKPIT_JOB_TIMEOUT_RUN_AGENT_JUNIOR", "0.5")
    _script(env["base"].parent / "fake-fallback.sh", "echo trabalhando\nsleep 30\n")
    t = make_task(client)
    job = dispatch(client, t["id"], tier="junior").json()["job"]
    client.post(f"/api/jobs/{job['id']}/approve", headers=HIL)
    res = runner.run_once(kinds=["run_agent"])[0]
    assert res["state"] == "failed" and res["exit_code"] == 124
    row = conn.execute("SELECT error, report_json FROM jobs WHERE id = ?", (job["id"],)).fetchone()
    assert row["error"].startswith("timeout após")
    import json
    report = json.loads(row["report_json"])
    assert report["timed_out"] is True and report["limit_min"] == pytest.approx(0.5 / 60, abs=0.01)
    assert report["attention"] is True
    task = client.get(f"/api/tasks/{t['id']}").json()
    assert task["status"] == "aberta"
