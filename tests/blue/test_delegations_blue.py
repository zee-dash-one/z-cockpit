"""Blue tests for cross-project task delegation (DELEGAR:), awaiting state, and auto-resume."""

from __future__ import annotations

import json
import subprocess

import pytest

from server import jobs_core as jc
from server import routine_dispatch, run_report, runner, scaffold
from server.api_run_grants import require_local_owner as grant_owner
from server.auth import Principal
from tests.blue.test_dispatch_blue import HIL, _script


@pytest.fixture
def multi_env(tmp_path, monkeypatch, client):
    """Two git repositories (alpha and beta) registered as projects + controllable fake agent."""
    base = tmp_path / "repos"
    monkeypatch.setenv("COCKPIT_REPOS_BASE", str(base))
    for slug in ("alpha", "beta", "gamma"):
        repo = base / slug
        repo.mkdir(parents=True)
        subprocess.run(["git", "-C", str(repo), "init", "-q", "-b", "main"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@example.com"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "Tester"], check=True)
        (repo / "README.md").write_text(f"# {slug}\n")
        scaffold.ensure_project(slug, slug.title())   # em produção AGENTS.md, .docs e zk já estão commitados
        subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "init"], check=True)
        client.post("/api/projects", json={"slug": slug, "name": slug.title()}, headers=HIL)

    out_script = tmp_path / "agent_behavior.sh"
    out_script.write_text("echo ok\n")
    prompt_Capture = tmp_path / "last_prompt.txt"
    fallback = _script(
        tmp_path / "fake-fallback.sh",
        f'printf "%s" "$3" > {prompt_Capture}\n. {out_script}\n',
    )
    monkeypatch.setenv("COCKPIT_AGENT_FALLBACK", str(fallback))
    monkeypatch.setitem(
        client.app.dependency_overrides,
        grant_owner,
        lambda: Principal(kind="human", id="hil", display="hil", via="local"),
    )
    return {"base": base, "behavior": out_script, "last_prompt": prompt_Capture}


def _make_task(client, project="alpha", title="Coletar consumo AGY", **extra):
    payload = {"scope": "projeto", "project": project, "title": title, "body": "Detalhe", "assigned_to": "codex"}
    payload.update(extra)
    r = client.post("/api/tasks", json=payload, headers=HIL)
    assert r.status_code == 201, r.text
    return r.json()


def _allow_auto_run(client, agent="codex", repos=None, allow_sensitive=False):
    r = client.put(
        f"/api/agents/{agent}/run-grant",
        json={
            "auto_run": True,
            "tiers": None,
            "repos": repos,
            "daily_limit": None,
            "expires_at": None,
            "allow_sensitive": allow_sensitive,
        },
        headers=HIL,
    )
    assert r.status_code == 200, r.text


def test_git_facts_ignores_ephemeral_python_caches(multi_env):
    repo = multi_env["base"] / "alpha"
    (repo / "scripts" / "__pycache__").mkdir(parents=True)
    (repo / "scripts" / "__pycache__" / "mod.cpython-314.pyc").write_bytes(b"123")
    (repo / ".pytest_cache").mkdir()
    (repo / ".pytest_cache" / "README.md").write_text("cache")
    facts = run_report.git_facts(str(repo), "2020-01-01T00:00:00Z")
    assert facts is not None
    assert facts["dirty"] == 0

    (repo / "real_uncommitted.py").write_text("x = 1\n")
    facts2 = run_report.git_facts(str(repo), "2020-01-01T00:00:00Z")
    assert facts2["dirty"] == 1


def test_handoff_delegation_auto_runs_under_grant_and_auto_closes_origin(client, conn, multi_env):
    _allow_auto_run(client, "codex")
    t_a = _make_task(client, "alpha", "Medir consumo no servidor")

    multi_env["behavior"].write_text(
        'echo "ok" > entrega.txt\n'
        'git add entrega.txt && git commit -qm "feat: add collector"\n'
        'cat <<EOF\n'
        'RELATORIO\n'
        'FEITO:\n'
        '- Criado coletor de consumo com testes\n'
        'NAO FEITO:\n'
        '- nada\n'
        'PRECISA DE VOCE:\n'
        '- nada\n'
        'DELEGAR:\n'
        '- projeto: beta | modo: handoff | titulo: Integrar consumo na aba Quotas | detalhe: Ler JSON do coletor em quotas.py e exibir janelas 5h e weekly.\n'
        'FIM\n'
        'EOF\n'
    )
    d = client.post(f"/api/tasks/{t_a['id']}/dispatch", json={"agent": "codex", "tier": "padrao"}, headers=HIL)
    assert d.status_code == 201
    runner.run_once(kinds=["run_agent"])

    a_after = client.get(f"/api/tasks/{t_a['id']}").json()
    assert a_after["status"] == "aguardando"
    assert a_after["awaiting_mode"] == "handoff"
    assert a_after["depends_on"] == ["beta#01"]
    assert a_after["blocked_by"] == ["beta#01"]

    beta_tasks = client.get("/api/tasks?project=beta").json()["tasks"]
    assert len(beta_tasks) == 1
    t_b = beta_tasks[0]
    assert t_b["ref"] == "beta#01"
    assert t_b["delegated_from"] == "alpha#01"
    assert t_b["assigned_to"] == "codex"
    # Covered by run_grant and non-sensitive -> job already approved & task in progress/open!
    b_job = conn.execute(
        "SELECT id, state FROM jobs WHERE kind = 'run_agent' AND json_extract(payload_json, '$.task_id') = ?",
        (t_b["id"],),
    ).fetchone()
    assert b_job is not None and b_job["state"] == "approved"

    # Now B runs and finishes cleanly -> A must auto-close as 'feita'!
    multi_env["behavior"].write_text(
        'echo "ui" > ui.js\n'
        'git add ui.js && git commit -qm "feat: integrate quota view"\n'
        'cat <<EOF\n'
        'RELATORIO\n'
        'FEITO:\n'
        '- Integrado no coletor e tela\n'
        'NAO FEITO:\n'
        '- nada\n'
        'PRECISA DE VOCE:\n'
        '- nada\n'
        'FIM\n'
        'EOF\n'
    )
    runner.run_once(kinds=["run_agent"])

    b_done = client.get(f"/api/tasks/{t_b['id']}").json()
    a_done = client.get(f"/api/tasks/{t_a['id']}").json()
    assert b_done["status"] == "feita"
    assert a_done["status"] == "feita"
    assert a_done["completed_at"] is not None


def test_retomar_delegation_pauses_origin_bypasses_24h_guard_and_injects_dep_context(client, conn, multi_env):
    _allow_auto_run(client, "codex")
    t_a = _make_task(client, "alpha", "Consumir novo endpoint do beta")

    multi_env["behavior"].write_text(
        'cat <<EOF\n'
        'RELATORIO\n'
        'FEITO:\n'
        '- Mapeado cliente HTTP\n'
        'NAO FEITO:\n'
        '- nada\n'
        'PRECISA DE VOCE:\n'
        '- nada\n'
        'DELEGAR:\n'
        '- projeto: beta | modo: retomar | titulo: Expor rota GET /api/v2/items | detalhe: Criar endpoint retornando lista JSON paginada.\n'
        'FIM\n'
        'EOF\n'
    )
    client.post(f"/api/tasks/{t_a['id']}/dispatch", json={"agent": "codex", "tier": "padrao"}, headers=HIL)
    runner.run_once(kinds=["run_agent"])

    a_wait = client.get(f"/api/tasks/{t_a['id']}").json()
    assert a_wait["status"] == "aguardando"
    assert a_wait["awaiting_mode"] == "retomar"

    # Manual dispatch while blocked returns 409 unless force=True
    r_blocked = client.post(f"/api/tasks/{t_a['id']}/dispatch", json={"agent": "codex", "tier": "padrao"}, headers=HIL)
    assert r_blocked.status_code == 409

    # Run B to completion
    multi_env["behavior"].write_text(
        'echo "api" > api.py\n'
        'git add api.py && git commit -qm "feat: add /api/v2/items"\n'
        'cat <<EOF\n'
        'RELATORIO\n'
        'FEITO:\n'
        '- Endpoint GET /api/v2/items publicado com paginacao cursor\n'
        'NAO FEITO:\n'
        '- nada\n'
        'PRECISA DE VOCE:\n'
        '- nada\n'
        'FIM\n'
        'EOF\n'
    )
    runner.run_once(kinds=["run_agent"])

    # A is unlocked immediately and bypasses the 24h RETRY_WINDOW in routine_dispatch!
    routine_dispatch.run(conn, routine_name="despachar-tarefas", now=jc.utcnow())
    a_resumed = client.get(f"/api/tasks/{t_a['id']}").json()
    assert a_resumed["status"] in ("aberta", "em_andamento")

    # Run the resumed job of A and check that <<<DEPENDENCIAS was injected into A's prompt!
    runner.run_once(kinds=["run_agent"])
    prompt_seen = multi_env["last_prompt"].read_text()
    assert "<<<DEPENDENCIAS" in prompt_seen
    assert "beta#01" in prompt_seen
    assert "GET /api/v2/items publicado" in prompt_seen


def test_sensitive_delegation_waits_for_one_click_approval(client, conn, multi_env):
    _allow_auto_run(client, "codex", allow_sensitive=False)
    t_a = _make_task(client, "alpha", "Coletor de consumo pronto para integrar")

    multi_env["behavior"].write_text(
        'echo "x" > s.py && git add s.py && git commit -qm "feat: script"\n'
        'cat <<EOF\n'
        'RELATORIO\n'
        'FEITO:\n'
        '- Script pronto\n'
        'NAO FEITO:\n'
        '- nada\n'
        'PRECISA DE VOCE:\n'
        '- nada\n'
        'DELEGAR:\n'
        '- projeto: beta | modo: handoff | titulo: Ajustar deploy e cofre de segredos | detalhe: Configurar deploy automatico e segredo no cofre.\n'
        'FIM\n'
        'EOF\n'
    )
    client.post(f"/api/tasks/{t_a['id']}/dispatch", json={"agent": "codex", "tier": "padrao"}, headers=HIL)
    runner.run_once(kinds=["run_agent"])

    t_b = client.get("/api/tasks?project=beta").json()["tasks"][0]
    b_job = conn.execute(
        "SELECT state FROM jobs WHERE kind = 'run_agent' AND json_extract(payload_json, '$.task_id') = ?",
        (t_b["id"],),
    ).fetchone()
    assert b_job is not None and b_job["state"] == "requested"


def test_discarded_dependency_does_not_auto_close_or_loop_origin(client, multi_env):
    _allow_auto_run(client, "codex")
    t_a = _make_task(client, "alpha", "Tarefa dependente")
    r = client.post(
        f"/api/tasks/{t_a['id']}/delegate",
        json={
            "project": "beta",
            "mode": "handoff",
            "title": "Mudanca recusada pelo Hil",
            "detail": "Criar integracao experimental que sera descartada.",
        },
        headers=HIL,
    )
    assert r.status_code == 201, r.text
    t_b = r.json()["delegated"]
    client.patch(f"/api/tasks/{t_b['id']}", json={"status": "descartada"}, headers=HIL)

    a_now = client.get(f"/api/tasks/{t_a['id']}").json()
    assert a_now["status"] == "aguardando"
    assert a_now["blocking_issue"] is not None
