"""Vermelhos do comando de operador dos exemplos: não enfraquece a validação, não toca rotina alheia, não deixa
rotina sem a regra so_avisar ligada, e a rota HTTP continua só do hil local."""

from __future__ import annotations

import json

import pytest

from server import gate, routines, routines_cli
from tests.authkit import add_agent, bearer, local_mode  # noqa: F401
from tests.routinekit import clock, make_routine, runs  # noqa: F401


def test_name_taken_by_someone_else_is_never_touched(conn, clock, capsys):
    mine = make_routine(conn, name="exemplo-aviso", expr="0 0 1 1 *")
    assert routines_cli.main(["seed-examples"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ocupadas"] == ["exemplo-aviso"] and "exemplo-aviso" not in out["criadas"]
    row = routines.get_routine(conn, mine)
    assert row["created_by"] == "hil" and row["action_kind"] == "despachar_tarefas"
    assert conn.execute("SELECT COUNT(*) FROM gate_rules WHERE routine_id = ?", (mine,)).fetchone()[0] == 0
    assert routines_cli.main(["remove-examples"]) == 0
    assert routines.get_routine(conn, mine) is not None


def test_seed_goes_through_create_routine_validation(conn, clock, monkeypatch):
    def refuse(*a, **kw):
        raise routines.RoutineError([{"field": "name", "message": "recusado pela validação"}])

    monkeypatch.setattr(routines, "create_routine", refuse)
    assert routines_cli.main(["seed-examples"]) != 0
    assert conn.execute("SELECT COUNT(*) FROM routines").fetchone()[0] == 0


def test_rule_failure_leaves_routine_disabled_and_rerun_completes(conn, clock, capsys, monkeypatch):
    real = gate.upsert_rule

    def broken(*a, **kw):
        raise gate.RuleError([{"field": "kind", "message": "falha simulada"}])

    monkeypatch.setattr(gate, "upsert_rule", broken)
    assert routines_cli.main(["seed-examples"]) != 0
    capsys.readouterr()
    rows = conn.execute("SELECT * FROM routines").fetchall()
    assert rows and all(r["enabled"] == 0 for r in rows)                          # nunca dispara sem a regra
    conn.execute("UPDATE routines SET next_due_at = '2000-01-01T00:00:00Z'")
    conn.commit()
    routines.tick()
    assert runs(conn) == []
    monkeypatch.setattr(gate, "upsert_rule", real)
    assert routines_cli.main(["seed-examples"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["criadas"] or out["completadas"]
    names = {r["name"]: r for r in conn.execute("SELECT * FROM routines WHERE deleted_at IS NULL")}
    assert set(names) == {"exemplo-info", "exemplo-aviso", "exemplo-critico"}
    for r in names.values():
        assert r["enabled"] == 1
        assert conn.execute("SELECT COUNT(*) FROM gate_rules WHERE routine_id = ? AND kind = 'so_avisar' AND "
                            "enabled = 1", (r["id"],)).fetchone()[0] == 1


def test_hil_disabled_example_is_not_reenabled_by_seed(conn, clock, capsys):
    assert routines_cli.main(["seed-examples"]) == 0
    rid = conn.execute("SELECT id FROM routines WHERE name = 'exemplo-critico'").fetchone()[0]
    routines.update_routine(conn, rid, {"enabled": False}, actor="hil")
    capsys.readouterr()
    assert routines_cli.main(["seed-examples"]) == 0
    assert routines.get_routine(conn, rid)["enabled"] == 0


def test_cli_rejects_unknown_command(conn):
    with pytest.raises(SystemExit) as exc:
        routines_cli.main(["seed-everything"])
    assert exc.value.code == 2


def test_http_routes_still_refuse_seeding_by_agent_or_stub(client, conn):
    body = {"name": "exemplo-x", "trigger": {"kind": "cron", "expr": "0 0 1 1 *"},
            "action": {"kind": "resumo_diario", "params": {}}}
    # o autor do seed nem cabe num X-Actor (422); e o stub nunca é sessão local (403)
    assert client.post("/api/routines", json=body, headers={"X-Actor": "seed:exemplos"}).status_code in (401, 403, 422)
    assert client.post("/api/routines", json=body, headers={"X-Actor": "hil"}).status_code == 403   # stub
    assert conn.execute("SELECT COUNT(*) FROM routines").fetchone()[0] == 0


def test_agent_token_cannot_create_routine(client, conn, local_mode):  # noqa: F811
    tok = add_agent(conn, "codex")
    body = {"name": "exemplo-x", "trigger": {"kind": "cron", "expr": "0 0 1 1 *"},
            "action": {"kind": "resumo_diario", "params": {}}}
    assert client.post("/api/routines", json=body, headers=bearer(tok)).status_code == 403
