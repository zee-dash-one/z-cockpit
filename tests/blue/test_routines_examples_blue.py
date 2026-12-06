"""Azuis do comando de operador `python -m server.routines_cli seed-examples|remove-examples` (plano 09).

Sempre com banco temporário (conftest): nenhum teste abre o banco de produção.
"""

from __future__ import annotations

import json
from datetime import timedelta

from server import cronexpr, routines, routines_cli
from server.collectors import iso, parse_iso
from tests.alertkit import add_channel, all_alerts, deliveries
from tests.routinekit import clock, evs, make_routine, runs  # noqa: F401

NAMES = ("exemplo-info", "exemplo-aviso", "exemplo-critico")


def _seed(capsys, cmd="seed-examples") -> dict:
    assert routines_cli.main([cmd]) == 0
    return json.loads(capsys.readouterr().out)


def _examples(conn):
    return {r["name"]: r for r in conn.execute("SELECT * FROM routines WHERE created_by = 'seed:exemplos' AND "
                                               "deleted_at IS NULL ORDER BY id")}


def test_seed_creates_three_enabled_notice_routines(conn, clock, capsys):
    out = _seed(capsys)
    assert sorted(out["criadas"]) == sorted(NAMES)
    ex = _examples(conn)
    assert set(ex) == set(NAMES)
    for name, sev in zip(NAMES, ("info", "aviso", "critico")):
        r = ex[name]
        assert r["enabled"] == 1 and r["paused_at"] is None and r["created_by"] == "seed:exemplos"
        assert r["description"].startswith("Exemplo:")
        assert r["action_kind"] == "resumo_diario" and r["trigger_kind"] == "cron"
        assert r["timezone"] == "America/Sao_Paulo"
        rule = conn.execute("SELECT * FROM gate_rules WHERE routine_id = ?", (r["id"],)).fetchall()
        assert [(x["kind"], json.loads(x["params_json"]), x["enabled"]) for x in rule] == \
            [("so_avisar", {"severidade": sev}, 1)]
        due = parse_iso(r["next_due_at"])
        assert clock() < due <= clock() + timedelta(minutes=10)                  # primeiro disparo em minutos
        nxt = cronexpr.next_after(cronexpr.parse(r["trigger_expr"]), due, r["timezone"])
        assert nxt - due == timedelta(hours=24)                                   # depois, a cada 24 h
    ev = evs(conn, "seed.examples")
    assert len(ev) == 1 and json.loads(ev[0]["detail_json"])["acao"] == "criar"
    assert {e["message"] for e in evs(conn, "routine.created")} and all(
        "seed:exemplos" in e["message"] for e in evs(conn, "routine.created"))


def test_seed_is_idempotent(conn, clock, capsys):
    _seed(capsys)
    out = _seed(capsys)
    assert out["criadas"] == [] and sorted(out["existentes"]) == sorted(NAMES)
    assert conn.execute("SELECT COUNT(*) FROM routines").fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM gate_rules").fetchone()[0] == 3


def test_examples_fire_soon_and_open_alerts_by_severity(conn, clock, capsys):
    tg = add_channel(conn)
    _seed(capsys)
    clock.advance(minutes=10)
    res = routines.tick()
    assert len(res["fired"]) == 0 and res["skipped"] == 3                         # só avisar: nenhum job
    a = {x["routine_id"]: x for x in all_alerts(conn, "rotina.aviso")}
    ex = _examples(conn)
    assert {name: a[ex[name]["id"]]["severity"] for name in NAMES} == \
        {"exemplo-info": "info", "exemplo-aviso": "aviso", "exemplo-critico": "critico"}
    assert deliveries(conn, a[ex["exemplo-info"]["id"]]["id"]) == []
    assert [d["channel_id"] for d in deliveries(conn, a[ex["exemplo-aviso"]["id"]]["id"])] == [1]
    assert {d["channel_id"] for d in deliveries(conn, a[ex["exemplo-critico"]["id"]]["id"])} == {1, tg}
    assert all("Exemplo:" in x["summary"] for x in a.values())
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
    assert all_alerts(conn, "resumo.diario") == []                                # a ação nunca roda
    for r in _examples(conn).values():
        assert parse_iso(r["next_due_at"]) - clock() > timedelta(hours=23)


def test_clock_turned_on_days_later_fires_once(conn, clock, capsys):
    _seed(capsys)
    clock.advance(days=3)
    routines.tick()
    assert all(len(runs(conn, r["id"])) == 1 for r in _examples(conn).values())
    assert len(all_alerts(conn, "rotina.aviso")) == 3


def test_remove_examples_soft_deletes_only_seeded_and_resolves(conn, clock, capsys):
    other = make_routine(conn, name="minha", expr="0 0 1 1 *")
    _seed(capsys)
    clock.advance(minutes=10)
    routines.tick()
    out = _seed(capsys, "remove-examples")
    assert sorted(out["removidas"]) == sorted(NAMES)
    assert _examples(conn) == {}
    assert routines.get_routine(conn, other) is not None
    routines.tick()
    assert {x["state"] for x in all_alerts(conn, "rotina.aviso")} == {"resolvido"}
    ev = evs(conn, "seed.examples")
    assert [json.loads(e["detail_json"])["acao"] for e in ev] == ["criar", "remover"]
    out = _seed(capsys, "remove-examples")
    assert out["removidas"] == []
    out = _seed(capsys)                                                            # dá para semear de novo
    assert sorted(out["criadas"]) == sorted(NAMES)


def test_seed_timestamps_are_iso(conn, clock, capsys):
    _seed(capsys)
    for r in _examples(conn).values():
        assert r["created_at"] == iso(clock())
