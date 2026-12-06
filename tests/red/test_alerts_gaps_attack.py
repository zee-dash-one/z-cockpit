"""Vermelhos das lacunas das fases 1 e 2 (plano 09): so_avisar, régua única de cota, disco e deploys."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from server import gate, routines, runner
from server import jobs_core as jc
from server import thresholds as thr
from server.collectors import iso
from tests.alertkit import all_alerts, collector_ok, deliveries
from tests.authkit import add_agent, bearer, local_mode  # noqa: F401
from tests.routinekit import clock, evs, make_due, make_routine, runs, set_rule  # noqa: F401

YEARLY = "0 0 1 1 *"


def _tick():
    res = routines.tick()
    assert "error" not in res.get("alerts", {}), res
    assert not res["alerts"].get("errors"), res
    return res


# ================================================================== so_avisar

@pytest.mark.parametrize("params", [{"severidade": "urgente"}, {"severidade": 2}, {"severidade": None},
                                    {"severidade": "AVISO"}, {"severidade": "aviso", "canal": "telegram"},
                                    {"nivel": "critico"}])
def test_so_avisar_params_closed(conn, params):
    rid = make_routine(conn, expr=YEARLY)
    with pytest.raises(gate.RuleError):
        set_rule(conn, rid, "so_avisar", params)


def test_so_avisar_tampered_params_close_the_gate_without_alert(conn, clock):
    rid = make_routine(conn, action="resumo_diario", expr=YEARLY)
    set_rule(conn, rid, "so_avisar", {"severidade": "info"})
    conn.execute("UPDATE gate_rules SET params_json = '{\"severidade\": \"apocalipse\"}' WHERE routine_id = ?", (rid,))
    conn.commit()
    make_due(conn, rid)
    _tick()
    assert runs(conn, rid)[-1]["state"] == "pulado"
    assert all_alerts(conn, "rotina.aviso") == []
    assert all_alerts(conn, "resumo.diario") == []                                # a ação nunca rodou


def test_so_avisar_never_creates_job_even_with_permissive_action(conn, clock):
    rid = make_routine(conn, expr=YEARLY)                                          # despachar_tarefas
    set_rule(conn, rid, "so_avisar", {"severidade": "critico"})
    make_due(conn, rid)
    _tick()
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
    assert all_alerts(conn, "rotina.aviso")[0]["severity"] == "critico"


def test_so_avisar_description_is_redacted_and_plain(conn, clock):
    desc = "Exemplo: token=SEGREDO-XYZ-123 ‮ <script>x</script>\r\nBcc: a@b.c " + "a" * 600
    rid = make_routine(conn, name="hostil", action="resumo_diario", expr=YEARLY, description=desc)
    set_rule(conn, rid, "so_avisar")
    make_due(conn, rid)
    _tick()
    a = all_alerts(conn, "rotina.aviso")[0]
    assert "SEGREDO-XYZ" not in a["summary"] and "‮" not in a["summary"]
    assert "\n" not in a["summary"] and "\r" not in a["summary"] and len(a["summary"]) <= 300
    assert "SEGREDO-XYZ" not in json.dumps([dict(e) for e in evs(conn)], default=str)


def test_so_avisar_global_rule_alerts_per_routine_without_cross_talk(conn, clock):
    a = make_routine(conn, name="ra", action="resumo_diario", expr=YEARLY)
    b = make_routine(conn, name="rb", action="resumo_diario", expr=YEARLY)
    set_rule(conn, None, "so_avisar", {"severidade": "info"})
    make_due(conn, a)
    _tick()
    got = all_alerts(conn, "rotina.aviso")
    assert [(x["routine_id"], x["severity"]) for x in got] == [(a, "info")]       # b não disparou: nada
    routines.pause(conn, b, actor="hil")
    _tick()
    assert all_alerts(conn, "rotina.aviso")[0]["state"] == "aberto"


def test_so_avisar_notice_event_cannot_be_forged_into_alert(conn, clock):
    """O alerta vem do estado (rotina + regra + último disparo), não de evento solto na espinha."""
    rid = make_routine(conn, action="resumo_diario", expr=YEARLY)
    routines.emit(conn, "routine.notice", "forjado", severity="critico", routine_id=rid)
    conn.commit()
    _tick()
    assert all_alerts(conn, "rotina.aviso") == []


# ================================================================== cota: régua única

@pytest.mark.parametrize("bad", [{"quota": {"warn_pct": 90, "danger_pct": 80}},
                                 {"quota": {"warn_pct": "50", "danger_pct": 85}},
                                 {"disk": {"warn_pct": 95, "danger_pct": 90}},
                                 {"disk": {"warn_pct": 80, "danger_pct": 101}},
                                 {"disk": {"warn_pct": -1, "danger_pct": 90}},
                                 {"disk": {"warn_pct": 80, "danger_pct": 90, "unit": "GB"}},
                                 {"disk": {"warn_pct": True, "danger_pct": 90}},
                                 {"disk": {"limite": 3}}])
def test_threshold_bands_validated(client, bad):
    r = client.put("/api/settings/thresholds", json=bad, headers={"X-Actor": "hil"})
    assert r.status_code == 422, r.text


def test_disk_threshold_write_needs_human_owner(client, conn, local_mode):  # noqa: F811
    tok = add_agent(conn, "codex")
    for h in ({}, bearer(tok)):
        r = client.put("/api/settings/thresholds", json={"disk": {"warn_pct": 1, "danger_pct": 2}}, headers=h)
        assert r.status_code in (401, 403), r.text
    assert client.get("/api/settings/thresholds").json()["effective"]["disk"]["warn_pct"] == 80


def test_corrupt_thresholds_fall_back_to_factory_for_alerts(conn, clock):
    conn.execute("INSERT INTO ui_settings (key, value_json) VALUES (?, ?)",
                 (thr.KEY, json.dumps({"quota": {"warn_pct": 1, "danger_pct": 0}, "disk": "x"})))
    collector_ok(conn, "quotas")
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('codex:tokens', 'monthly', ?, 50, 100)",
                 (iso(clock()),))
    conn.commit()
    _tick()
    assert all_alerts(conn, "cota.agente") == []                                  # padrão de fábrica (70/90)


# ================================================================== disco: dado hostil

@pytest.mark.parametrize("disks", ['"lixo"', '[1,2]', '{"system": "95"}', '{"system": {"percent": "99"}}',
                                   '{"system": {"percent": true}}', '{"system": {"percent": 1e999}}',
                                   '{"system": {"percent": -5}}', "não é json"])
def test_hostile_disk_sample_never_breaks_or_alerts(conn, clock, disks):
    collector_ok(conn, "infra")
    conn.execute("INSERT INTO infra_samples (ts, disks_json, ok) VALUES (?, ?, 1)", (iso(clock()), disks))
    conn.commit()
    _tick()
    assert all_alerts(conn, "disco.enchendo") == []


def test_disk_name_is_bounded_and_plain(conn, clock):
    collector_ok(conn, "infra")
    name = "‮disco\r\ntoken=SEGREDO-1 " + "x" * 300
    conn.execute("INSERT INTO infra_samples (ts, disks_json, ok) VALUES (?, ?, 1)",
                 (iso(clock()), json.dumps({name: {"percent": 99.0}})))
    conn.commit()
    _tick()
    a = all_alerts(conn, "disco.enchendo")[0]
    assert "SEGREDO-1" not in a["summary"] and "‮" not in a["summary"] and "\n" not in a["summary"]
    assert len(a["fingerprint"]) <= 200


def test_too_many_disks_bounded(conn, clock):
    collector_ok(conn, "infra")
    conn.execute("INSERT INTO infra_samples (ts, disks_json, ok) VALUES (?, ?, 1)",
                 (iso(clock()), json.dumps({f"d{i}": {"percent": 99.0} for i in range(500)})))
    conn.commit()
    _tick()
    assert len(all_alerts(conn, "disco.enchendo")) <= 32


# ================================================================== deploys: alvo, commit e gravação

def _script(path, body):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return path


def _targets(tmp_path, monkeypatch, deploy: dict):
    t = tmp_path / "targets.json"
    t.write_text(json.dumps({"deploy": deploy}))
    monkeypatch.setenv("COCKPIT_JOB_TARGETS_FILE", str(t))
    return t


def _job(conn, target, payload=None):
    now = iso(jc.utcnow())
    jid = conn.execute("INSERT INTO jobs (kind, summary, payload_json, state, requested_by, requested_at, approved_by, "
                       "approved_at) VALUES ('deploy', 'x', ?, 'approved', 'hil', ?, 'hil', ?)",
                       (json.dumps(payload or {"target": target}), now, now)).lastrowid
    conn.commit()
    return jid


@pytest.mark.parametrize("entry", [
    {"script": "relativo.sh", "project": "alpha", "env": "prod"},
    {"script": "/x/../y.sh", "project": "alpha", "env": "prod"},
    {"project": "alpha", "env": "prod"},
    {"script": 3, "project": "alpha", "env": "prod"},
])
def test_object_target_with_bad_script_is_dropped(tmp_path, monkeypatch, entry):
    _targets(tmp_path, monkeypatch, {"alvo": entry})
    assert "alvo" not in jc.load_targets()["deploy"]
    assert jc.deploy_target_meta("alvo") is None


@pytest.mark.parametrize("meta", [{"project": "alpha", "env": "dev"}, {"project": "alpha", "env": "PROD"},
                                  {"project": "../etc", "env": "prod"}, {"project": None, "env": "prod"},
                                  {"project": "alpha"}, {"env": "prod"},
                                  {"project": "alpha", "env": "prod", "extra": 1}])
def test_bad_metadata_keeps_script_but_never_records(conn, clock, tmp_path, monkeypatch, meta):
    s = _script(tmp_path / "d.sh", "echo 'z-cockpit-deploy-commit: abcdef1'\n")
    _targets(tmp_path, monkeypatch, {"alvo": {"script": str(s), **meta}})
    assert jc.load_targets()["deploy"]["alvo"] == str(s)
    assert jc.deploy_target_meta("alvo") is None
    _job(conn, "alvo")
    runner.run_once()
    assert conn.execute("SELECT COUNT(*) FROM deploys").fetchone()[0] == 0


def test_unknown_project_never_recorded(conn, clock, tmp_path, monkeypatch):
    s = _script(tmp_path / "d.sh", "echo ok\n")
    _targets(tmp_path, monkeypatch, {"alvo": {"script": str(s), "project": "nao-existe", "env": "prod"}})
    _job(conn, "alvo")
    runner.run_once()
    assert conn.execute("SELECT COUNT(*) FROM deploys").fetchone()[0] == 0


@pytest.mark.parametrize("line,expected", [
    ("z-cockpit-deploy-commit: ABCDEF1", None),                       # maiúsculas: não é o formato
    ("z-cockpit-deploy-commit: abc", None),                           # curto demais
    ("z-cockpit-deploy-commit: " + "a" * 41, None),                   # longo demais
    ("z-cockpit-deploy-commit: abcdef1; rm -rf /", None),
    ("z-cockpit-deploy-commit: abcdef1 token=SEGREDO", None),
    ("  z-cockpit-deploy-commit: abcdef1", None),                     # só no começo da linha
    ("z-cockpit-deploy-commit: abcdef1\nz-cockpit-deploy-commit: 1234567", "1234567"),   # a última vale
])
def test_commit_marker_is_strict(conn, clock, pid, tmp_path, monkeypatch, line, expected):
    s = _script(tmp_path / "d.sh", f"cat <<'EOF'\n{line}\nEOF\n")
    _targets(tmp_path, monkeypatch, {"alvo": {"script": str(s), "project": "alpha", "env": "prod"}})
    _job(conn, "alvo")
    runner.run_once()
    d = conn.execute("SELECT * FROM deploys").fetchone()
    assert d["commit_sha"] == expected
    assert "SEGREDO" not in (d["ref"] or "") + (d["note"] or "")


def test_deploy_recorded_once_even_if_finish_races(conn, clock, pid, tmp_path, monkeypatch):
    s = _script(tmp_path / "d.sh", "echo ok\n")
    _targets(tmp_path, monkeypatch, {"alvo": {"script": str(s), "project": "alpha", "env": "prod"}})
    jid = _job(conn, "alvo")
    row = runner.claim(conn)
    runner.execute(conn, row)
    runner._finish(conn, row, "failed", 1, None, "de novo", output=b"")         # segundo fim: job já terminou
    runner.reap_abandoned(conn)
    d = conn.execute("SELECT * FROM deploys").fetchall()
    assert len(d) == 1 and d[0]["ok"] == 1 and d[0]["job_id"] == jid


def test_payload_cannot_choose_project_or_env(conn, clock, pid, tmp_path, monkeypatch):
    s = _script(tmp_path / "d.sh", "echo ok\n")
    _targets(tmp_path, monkeypatch, {"alvo": {"script": str(s), "project": "alpha", "env": "homol"}})
    with pytest.raises(jc.PayloadError):
        jc.validate_payload("deploy", {"target": "alvo", "env": "prod", "project": "beta"}, conn)
    _job(conn, "alvo", {"target": "alvo", "env": "prod", "project": "beta"})      # gravado direto no banco
    runner.run_once()
    d = conn.execute("SELECT * FROM deploys").fetchall()
    assert [(r["project_id"], r["env"]) for r in d] in ([], [(pid["alpha"], "homol")])


def test_main_ahead_with_hostile_sha_in_db_is_ignored(conn, clock, pid):
    collector_ok(conn, "git")
    conn.execute("INSERT INTO deploys (project_id, ts, ok, env, commit_sha) VALUES (?, ?, 1, 'prod', ?)",
                 (pid["alpha"], iso(clock()), "<script>"))
    conn.execute("INSERT INTO git_state (project_id, ts, ok, last_commit_at, main_commit) VALUES (?, ?, 1, ?, ?)",
                 (pid["alpha"], iso(clock()), iso(clock()), "b" * 40))
    conn.commit()
    _tick()
    assert all_alerts(conn, "git.main_a_frente_de_prod") == []


def test_main_ahead_keeps_state_when_git_collector_is_stale(conn, clock, pid):
    collector_ok(conn, "git")
    conn.execute("INSERT INTO deploys (project_id, ts, ok, env, commit_sha) VALUES (?, ?, 1, 'prod', 'aaaaaaa')",
                 (pid["alpha"], iso(clock())))
    conn.execute("INSERT INTO git_state (project_id, ts, ok, last_commit_at, main_commit) VALUES (?, ?, 1, ?, ?)",
                 (pid["alpha"], iso(clock()), iso(clock()), "b" * 40))
    conn.commit()
    _tick()
    assert all_alerts(conn, "git.main_a_frente_de_prod")[0]["state"] == "aberto"
    clock.advance(hours=6)                                                         # coletor parado
    _tick()
    assert all_alerts(conn, "git.main_a_frente_de_prod")[0]["state"] == "aberto"


def test_deploy_without_backup_never_uses_future_backup_and_counts_once_per_deploy(conn, clock, pid):
    collector_ok(conn, "backups")
    _tick()
    conn.execute("INSERT INTO backups (service, ts, ok) VALUES ('alpha', ?, 0)", (iso(clock() - timedelta(hours=1)),))
    conn.execute("INSERT INTO deploys (project_id, ts, ok, env) VALUES (?, ?, 1, 'prod')", (pid["alpha"], iso(clock())))
    conn.commit()
    _tick()
    _tick()
    a = all_alerts(conn, "deploy.sem_backup")
    assert len(a) == 1 and a[0]["count"] == 1 and a[0]["state"] == "aberto"     # backup vazio = não ok
    assert [d["channel_id"] for d in deliveries(conn, a[0]["id"])] == [1]
