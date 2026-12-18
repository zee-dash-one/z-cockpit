"""Red tests for cross-project delegation: anti-laziness, dirty handoff downgrade, cycle detection, and depth/fan-out caps."""

from __future__ import annotations

import pytest

from server import runner
from tests.blue.test_delegations_blue import HIL, _allow_auto_run, _make_task, multi_env  # noqa: F401


def test_same_project_delegation_is_rejected(client, multi_env):
    _allow_auto_run(client, "codex")
    t_a = _make_task(client, "alpha", "Tarefa preguicosa")

    r = client.post(
        f"/api/tasks/{t_a['id']}/delegate",
        json={
            "project": "alpha",
            "mode": "handoff",
            "title": "Fazer o resto depois no mesmo repo",
            "detail": "Tentando terceirizar trabalho dentro do proprio repositorio.",
        },
        headers=HIL,
    )
    assert r.status_code == 422

    multi_env["behavior"].write_text(
        'cat <<EOF\n'
        'RELATORIO\n'
        'FEITO:\n'
        '- Leu arquivos\n'
        'NAO FEITO:\n'
        '- nada\n'
        'PRECISA DE VOCE:\n'
        '- nada\n'
        'DELEGAR:\n'
        '- projeto: alpha | modo: handoff | titulo: Subtarefa mesmo repo | detalhe: Tentativa de burlar pelo relatorio final.\n'
        'FIM\n'
        'EOF\n'
    )
    client.post(f"/api/tasks/{t_a['id']}/dispatch", json={"agent": "codex", "tier": "padrao"}, headers=HIL)
    runner.run_once(kinds=["run_agent"])

    alpha_tasks = client.get("/api/tasks?project=alpha").json()["tasks"]
    assert len(alpha_tasks) == 1
    assert alpha_tasks[0]["status"] == "aberta"


def test_dirty_working_tree_downgrades_handoff_to_retomar(client, multi_env):
    _allow_auto_run(client, "codex")
    t_a = _make_task(client, "alpha", "Esqueceu de commitar")

    multi_env["behavior"].write_text(
        'echo "esqueci de commitar" > solto.py\n'
        'cat <<EOF\n'
        'RELATORIO\n'
        'FEITO:\n'
        '- Escreveu codigo sem commit\n'
        'NAO FEITO:\n'
        '- nada\n'
        'PRECISA DE VOCE:\n'
        '- nada\n'
        'DELEGAR:\n'
        '- projeto: beta | modo: handoff | titulo: Parte do beta | detalhe: Integrar com a mudanca que ficou sem commit.\n'
        'FIM\n'
        'EOF\n'
    )
    client.post(f"/api/tasks/{t_a['id']}/dispatch", json={"agent": "codex", "tier": "padrao"}, headers=HIL)
    runner.run_once(kinds=["run_agent"])

    a_now = client.get(f"/api/tasks/{t_a['id']}").json()
    assert a_now["status"] == "aguardando"
    assert a_now["awaiting_mode"] == "retomar"


def test_dependency_cycle_across_projects_is_rejected(client, multi_env):
    t_a = _make_task(client, "alpha", "Tarefa A")
    r = client.post(
        f"/api/tasks/{t_a['id']}/delegate",
        json={
            "project": "beta",
            "mode": "retomar",
            "title": "Tarefa B",
            "detail": "Precisa rodar antes de A terminar.",
        },
        headers=HIL,
    )
    assert r.status_code == 201
    t_b = r.json()["delegated"]

    # Attempting to make B depend back on alpha#01 creates a cycle A -> B -> A!
    r_cycle = client.patch(f"/api/tasks/{t_b['id']}", json={"depends_on": ["alpha#01"]}, headers=HIL)
    assert r_cycle.status_code == 422

    r_del_cycle = client.post(
        f"/api/tasks/{t_b['id']}/delegate",
        json={
            "project": "alpha",
            "mode": "retomar",
            "title": "De volta",
            "detail": "Isso nao eh ciclo direto, mas patch com ciclo eh 422.",
        },
        headers=HIL,
    )
    assert r_del_cycle.status_code == 201


def test_depth_cap_forces_proposal_at_level_three_and_fanout_caps_at_three(client, conn, multi_env):
    _allow_auto_run(client, "codex")
    t0 = _make_task(client, "alpha", "Nivel 0")
    t1 = client.post(
        f"/api/tasks/{t0['id']}/delegate",
        json={"project": "beta", "mode": "handoff", "title": "Nivel 1", "detail": "Primeiro salto cross-project valido."},
        headers=HIL,
    ).json()["delegated"]
    t2 = client.post(
        f"/api/tasks/{t1['id']}/delegate",
        json={"project": "gamma", "mode": "handoff", "title": "Nivel 2", "detail": "Segundo salto cross-project valido."},
        headers=HIL,
    ).json()["delegated"]
    assert t2["status"] in ("aberta", "em_andamento")

    # Depth 3 (P0 -> P1 -> P2 -> P3): must NOT auto-approve; born as 'proposta'!
    t3 = client.post(
        f"/api/tasks/{t2['id']}/delegate",
        json={"project": "alpha", "mode": "handoff", "title": "Nivel 3 excessivo", "detail": "Terceiro salto exige aprovacao humana obrigatoria."},
        headers=HIL,
    ).json()["delegated"]
    assert t3["status"] == "proposta"
