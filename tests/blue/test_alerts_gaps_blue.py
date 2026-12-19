"""Azuis das lacunas das fases 1 e 2 (plano 09): so_avisar com severidade, régua única de cota, disco, deploys com
ambiente e commit (publicação, main à frente de prod, deploy sem backup recente)."""

from __future__ import annotations

import json
import subprocess
from datetime import timedelta

import pytest

from server import alerts, gate, routines, runner
from server import jobs_core as jc
from server import thresholds as thr
from server.collectors import git as git_collector
from server.collectors import iso
from tests.alertkit import add_channel, all_alerts, collector_ok, deliveries, set_settings
from tests.routinekit import clock, evs, make_due, make_routine, routine, runs, set_rule  # noqa: F401

YEARLY = "0 0 1 1 *"


def _tick():
    res = routines.tick()
    assert "error" not in res.get("alerts", {}), res
    assert not res["alerts"].get("errors"), res
    return res


def _fire(conn, rid):
    make_due(conn, rid)
    return _tick()


def _set_thresholds(conn, data: dict):
    conn.execute("INSERT INTO ui_settings (key, value_json) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET "
                 "value_json = excluded.value_json", (thr.KEY, json.dumps(data)))
    conn.commit()


def _notice_routine(conn, name="lembrete", severidade=None, description="Exemplo: conferir o backup"):
    rid = make_routine(conn, name=name, action="resumo_diario", expr=YEARLY, description=description)
    set_rule(conn, rid, "so_avisar", {} if severidade is None else {"severidade": severidade})
    return rid


# ================================================================== 1. so_avisar gera alerta visível

def test_so_avisar_default_severity_is_aviso(conn, clock):
    rid = _notice_routine(conn)
    rule = conn.execute("SELECT params_json FROM gate_rules WHERE routine_id = ?", (rid,)).fetchone()
    assert json.loads(rule["params_json"]) == {"severidade": "aviso"}
    _fire(conn, rid)
    ev = evs(conn, "routine.notice", rid)
    assert len(ev) == 1 and ev[0]["severity"] == "aviso"
    a = all_alerts(conn, "rotina.aviso")
    assert len(a) == 1 and a[0]["severity"] == "aviso" and a[0]["state"] == "aberto" and a[0]["routine_id"] == rid
    assert "lembrete" in a[0]["summary"] and "Exemplo: conferir o backup" in a[0]["summary"]
    assert [(d["channel_id"], d["state"]) for d in deliveries(conn, a[0]["id"])] == [(1, "enviada")]
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0           # nunca cria job
    assert runs(conn, rid)[-1]["state"] == "so_aviso"


def test_so_avisar_critico_uses_telegram_and_info_only_history_and_summary(conn, clock):
    tg = add_channel(conn)
    crit = _notice_routine(conn, "crit", "critico")
    info = _notice_routine(conn, "info", "info")
    make_due(conn, crit)
    make_due(conn, info)
    _tick()
    c = all_alerts(conn, "rotina.aviso")
    by = {a["routine_id"]: a for a in c}
    assert by[crit]["severity"] == "critico" and by[info]["severity"] == "info"
    assert {d["channel_id"] for d in deliveries(conn, by[crit]["id"])} == {1, tg}
    assert deliveries(conn, by[info]["id"]) == []                                 # info: só histórico e resumo
    assert evs(conn, "routine.notice", info)[0]["severity"] == "info"
    summary = alerts.build_daily_summary(conn, clock())
    assert any("info" in ln for ln in summary["secoes"][0]["linhas"])
    clock.advance(hours=30)
    _tick()
    assert alerts.get_alert(conn, by[info]["id"])["reminders"] == 0              # info nunca reavisa


def test_so_avisar_dedupe_and_reminder(conn, clock):
    rid = _notice_routine(conn)
    _fire(conn, rid)
    clock.advance(minutes=1)
    _fire(conn, rid)
    a = all_alerts(conn, "rotina.aviso")
    assert len(a) == 1 and len(deliveries(conn)) == 1
    clock.advance(hours=25)
    _tick()
    assert alerts.get_alert(conn, a[0]["id"])["reminders"] == 1                  # aviso: a cada 24 h


@pytest.mark.parametrize("how", ["pause", "delete", "disable", "rule_removed", "rule_disabled"])
def test_so_avisar_resolves_when_routine_stops_notifying(conn, clock, how):
    rid = _notice_routine(conn)
    _fire(conn, rid)
    assert all_alerts(conn, "rotina.aviso")[0]["state"] == "aberto"
    if how == "pause":
        routines.pause(conn, rid, actor="hil")
    elif how == "delete":
        routines.delete_routine(conn, rid, actor="hil")
    elif how == "disable":
        routines.update_routine(conn, rid, {"enabled": False}, actor="hil")
    elif how == "rule_removed":
        rule = conn.execute("SELECT id FROM gate_rules WHERE routine_id = ?", (rid,)).fetchone()["id"]
        gate.delete_rule(conn, rule, actor="hil")
    else:
        set_rule(conn, rid, "so_avisar", {}, enabled=False)
    _tick()
    assert all_alerts(conn, "rotina.aviso")[0]["state"] == "resolvido"


def test_so_avisar_resolves_when_next_fire_is_not_a_notice_and_reopens(conn, clock):
    rid = _notice_routine(conn)
    _fire(conn, rid)
    set_rule(conn, rid, "janela", {"inicio": "00:00", "fim": "00:01", "dias": None, "fuso": "UTC"})
    clock.advance(minutes=1)
    _fire(conn, rid)                                                              # pulou pela janela
    assert all_alerts(conn, "rotina.aviso")[0]["state"] == "resolvido"
    conn.execute("DELETE FROM gate_rules WHERE kind = 'janela'")
    conn.commit()
    clock.advance(minutes=1)
    _fire(conn, rid)
    a = all_alerts(conn, "rotina.aviso")
    assert [x["state"] for x in a] == ["resolvido", "aberto"]                     # voltou: linha nova


def test_so_avisar_severity_change_is_a_transition(conn, clock):
    rid = _notice_routine(conn)
    _fire(conn, rid)
    set_rule(conn, rid, "so_avisar", {"severidade": "critico"})
    _tick()
    a = all_alerts(conn, "rotina.aviso")
    assert [(x["severity"], x["state"]) for x in a] == [("aviso", "resolvido"), ("critico", "aberto")]


def test_so_avisar_ack_keeps_it_quiet_while_still_notifying(conn, clock):
    rid = _notice_routine(conn)
    _fire(conn, rid)
    a = all_alerts(conn, "rotina.aviso")[0]
    alerts.acknowledge(conn, a["id"], actor="hil")
    clock.advance(days=2)
    _fire(conn, rid)
    after = all_alerts(conn, "rotina.aviso")
    assert len(after) == 1 and after[0]["state"] == "reconhecido" and after[0]["reminders"] == 0


def test_so_avisar_in_catalog(client):
    cat = client.get("/api/alerts/catalog").json()
    assert "rotina.aviso" in cat["kinds"]
    rules = client.get("/api/routines/catalog").json()["rules"]["so_avisar"]
    assert rules["params_schema"]["properties"]["severidade"]["default"] == "aviso"


# ================================================================== 3. régua única de cota (thresholds)

def _quotas(conn, clock, rows):
    collector_ok(conn, "quotas")
    t = iso(clock())
    conn.executemany("INSERT INTO quotas (provider, window, ts, used, lim) VALUES (?, ?, ?, ?, ?)",
                     [(p, w, t, u, lim) for p, w, u, lim in rows])
    conn.commit()


def test_quota_alerts_follow_user_thresholds(conn, clock):
    _quotas(conn, clock, [("claude:tokens", "weekly", 55, 100), ("codex:tokens", "monthly", 86, 100)])
    _tick()
    got = {(a["fingerprint"], a["severity"]) for a in all_alerts(conn, "cota.agente")}
    assert got == {("cota.agente:codex:tokens:monthly", "aviso")}                 # padrão de fábrica 70/90
    _set_thresholds(conn, {"quota": {"warn_pct": 50, "danger_pct": 85}})         # override do hil
    _tick()
    live = {(a["fingerprint"], a["severity"]) for a in all_alerts(conn, "cota.agente") if a["state"] == "aberto"}
    assert live == {("cota.agente:claude:tokens:weekly", "aviso"), ("cota.agente:codex:tokens:monthly", "critico")}
    assert "aviso a partir de 50%" in all_alerts(conn, "cota.agente")[-1]["summary"]


def test_quota_disabled_in_thresholds_resolves_and_never_alerts(conn, clock):
    _quotas(conn, clock, [("codex:tokens", "monthly", 99, 100)])
    _tick()
    assert all_alerts(conn, "cota.agente")[0]["state"] == "aberto"
    _set_thresholds(conn, {"quota": {"enabled": False}})
    _tick()
    assert [a["state"] for a in all_alerts(conn, "cota.agente")] == ["resolvido"]


def test_quota_openrouter_per_account_uses_thresholds(conn, clock):
    set_settings(conn, quota_contas={"provedores": {"openrouter": {"unidade": "requests", "contas": [
        {"nome": "a", "limite": 1000}]}}})
    _quotas(conn, clock, [("openrouter-a:requests", "daily", 750, 999999999)])
    _tick()
    a = all_alerts(conn, "cota.agente")
    assert [(x["fingerprint"], x["severity"]) for x in a] == [("cota.agente:openrouter-a:requests:daily", "aviso")]


def test_alert_settings_no_longer_have_a_quota_band(client):
    s = client.get("/api/alerts/settings").json()
    assert "quota_faixa" not in s["defaults"] and "quota_faixa" not in s["effective"]


# ================================================================== 4. disco enchendo (régua do usuário)

def _disks(conn, clock, disks):
    collector_ok(conn, "infra")
    conn.execute("INSERT INTO infra_samples (ts, disks_json, ok) VALUES (?, ?, 1)", (iso(clock()), json.dumps(disks)))
    conn.commit()


def test_disk_threshold_factory_default_and_editable(client, conn):
    eff = client.get("/api/settings/thresholds").json()
    assert eff["defaults"]["disk"] == {"enabled": True, "warn_pct": 80, "danger_pct": 90}
    assert eff["units"]["disk"] == {"warn_pct": "%", "danger_pct": "%"}
    r = client.put("/api/settings/thresholds", json={"disk": {"warn_pct": 70, "danger_pct": 95}},
                   headers={"X-Actor": "hil"})
    assert r.status_code == 200, r.text
    assert r.json()["effective"]["disk"]["warn_pct"] == 70


def test_disk_filling_aviso_and_critico(conn, clock):
    _disks(conn, clock, {"system": {"percent": 85.0}, "data": {"percent": 95.5}, "docker": {"percent": 10.0}})
    _tick()
    got = {(a["fingerprint"], a["severity"]) for a in all_alerts(conn, "disco.enchendo")}
    assert got == {("disco.enchendo:system", "aviso"), ("disco.enchendo:data", "critico")}
    assert "96%" in [a for a in all_alerts(conn, "disco.enchendo") if a["severity"] == "critico"][0]["summary"]
    _set_thresholds(conn, {"disk": {"warn_pct": 90, "danger_pct": 99}})
    _tick()
    live = {(a["fingerprint"], a["severity"]) for a in all_alerts(conn, "disco.enchendo") if a["state"] == "aberto"}
    assert live == {("disco.enchendo:data", "aviso")}


def test_disk_without_fresh_infra_keeps_state_and_null_disk_keeps(conn, clock):
    _disks(conn, clock, {"system": {"percent": 95.0}, "data": {"percent": 95.0}})
    _tick()
    assert len([a for a in all_alerts(conn, "disco.enchendo") if a["state"] == "aberto"]) == 2
    _disks(conn, clock, {"system": None, "data": {"percent": 10.0}})
    _tick()
    st = {a["fingerprint"]: a["state"] for a in all_alerts(conn, "disco.enchendo")}
    assert st == {"disco.enchendo:system": "aberto", "disco.enchendo:data": "resolvido"}
    collector_ok(conn, "infra", ok=0)                                             # coletor falhou: sem dado
    clock.advance(minutes=30)
    _tick()
    assert all_alerts(conn, "disco.enchendo")[0]["state"] == "aberto"


def test_disk_disabled_never_alerts(conn, clock):
    _set_thresholds(conn, {"disk": {"enabled": False}})
    _disks(conn, clock, {"system": {"percent": 99.0}})
    _tick()
    assert all_alerts(conn, "disco.enchendo") == []


# ================================================================== 5. deploys com ambiente e commit

SHA = "0123456789abcdef0123456789abcdef01234567"


def _script(path, body):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return path


@pytest.fixture
def deploy_env(tmp_path, monkeypatch):
    ok = _script(tmp_path / "deploy-ok.sh", f'echo publicando\necho "z-cockpit-deploy-commit: {SHA}"\n')
    bad = _script(tmp_path / "deploy-bad.sh", 'echo "z-cockpit-deploy-commit: abcdef1"\nexit 3\n')
    plain = _script(tmp_path / "deploy-plain.sh", "echo sem commit\n")
    targets = tmp_path / "targets.json"
    targets.write_text(json.dumps({"deploy": {
        "alpha-prod": {"script": str(ok), "project": "alpha", "env": "prod"},
        "alpha-homol": {"script": str(bad), "project": "alpha", "env": "homol"},
        "beta-prod": {"script": str(plain), "project": "beta", "env": "prod"},
        "legado": str(ok)}}))
    monkeypatch.setenv("COCKPIT_JOB_TARGETS_FILE", str(targets))
    return targets


def _deploy_job(conn, target):
    payload, project_id = jc.validate_payload("deploy", {"target": target}, conn)
    now = iso(jc.utcnow())
    jid = conn.execute("INSERT INTO jobs (project_id, kind, summary, payload_json, state, requested_by, requested_at, "
                       "approved_by, approved_at) VALUES (?, 'deploy', ?, ?, 'approved', 'hil', ?, 'hil', ?)",
                       (project_id, f"deploy {target}", json.dumps(payload), now, now)).lastrowid
    conn.commit()
    return jid


def test_targets_object_form_keeps_script_allowlist(deploy_env):
    t = jc.load_targets()["deploy"]
    assert set(t) == {"alpha-prod", "alpha-homol", "beta-prod", "legado"}
    assert t["alpha-prod"].endswith("deploy-ok.sh")
    assert jc.deploy_target_meta("alpha-prod") == {"project": "alpha", "env": "prod", "revision": False}
    assert jc.deploy_target_meta("legado") is None


def test_runner_records_deploy_with_env_and_commit(conn, clock, pid, deploy_env):
    jid = _deploy_job(conn, "alpha-prod")
    runner.run_once()
    d = conn.execute("SELECT * FROM deploys").fetchall()
    assert len(d) == 1
    d = d[0]
    assert (d["project_id"], d["env"], d["commit_sha"], d["ok"], d["job_id"], d["source"]) == \
        (pid["alpha"], "prod", SHA, 1, jid, "job")
    assert d["ts"] and d["ref"] == SHA[:12]


def test_runner_records_failed_deploy_and_missing_commit(conn, clock, pid, deploy_env):
    _deploy_job(conn, "alpha-homol")
    _deploy_job(conn, "beta-prod")
    runner.run_once(max_jobs=2)
    rows = {r["env"] + ":" + str(r["project_id"]): r for r in conn.execute("SELECT * FROM deploys")}
    homol = rows[f"homol:{pid['alpha']}"]
    assert homol["ok"] == 0 and homol["commit_sha"] == "abcdef1"
    prod = rows[f"prod:{pid['beta']}"]
    assert prod["ok"] == 1 and prod["commit_sha"] is None


def test_legacy_target_runs_but_is_not_recorded(conn, clock, deploy_env):
    jid = _deploy_job(conn, "legado")
    runner.run_once()
    assert conn.execute("SELECT state FROM jobs WHERE id = ?", (jid,)).fetchone()[0] == "done"
    assert conn.execute("SELECT COUNT(*) FROM deploys").fetchone()[0] == 0
    ev = conn.execute("SELECT body FROM events ORDER BY id DESC LIMIT 5").fetchall()
    assert any("não registrado em deploys" in e["body"] for e in ev)


def test_recorded_deploy_feeds_publication_alerts(conn, clock, pid, deploy_env):
    _tick()                                                                        # cursores no fim
    _deploy_job(conn, "alpha-homol")
    runner.run_once()
    _tick()
    f = all_alerts(conn, "publicacao.homol.falhou")
    assert len(f) == 1 and f[0]["state"] == "aberto" and f[0]["project"] == "alpha"


def test_abandoned_deploy_is_recorded_as_failed(conn, clock, pid, deploy_env):
    jid = _deploy_job(conn, "alpha-prod")
    old = iso(clock() - timedelta(hours=3))
    conn.execute("UPDATE jobs SET state = 'running', started_at = ? WHERE id = ?", (old, jid))
    conn.commit()
    runner.reap_abandoned(conn)
    d = conn.execute("SELECT * FROM deploys").fetchone()
    assert d["ok"] == 0 and d["env"] == "prod" and d["job_id"] == jid


# ------------------------------------------------------------------ git: commit da main

def _repo(path):
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_COMMITTER_DATE": "2026-11-30T10:00:00Z", "GIT_AUTHOR_DATE": "2026-11-30T10:00:00Z",
           "PATH": "/usr/bin:/bin", "HOME": str(path)}
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True, env=env)
    (path / "f").write_text("x")
    subprocess.run(["git", "-C", str(path), "add", "f"], check=True, env=env)
    subprocess.run(["git", "-C", str(path), "commit", "-q", "-m", "m"], check=True, env=env)
    subprocess.run(["git", "-C", str(path), "checkout", "-q", "-b", "outra"], check=True, env=env)
    (path / "g").write_text("y")
    subprocess.run(["git", "-C", str(path), "add", "g"], check=True, env=env)
    subprocess.run(["git", "-C", str(path), "commit", "-q", "-m", "n"], check=True, env=env)
    return subprocess.run(["git", "-C", str(path), "rev-parse", "main"], check=True, capture_output=True,
                          text=True).stdout.strip()


def test_git_collector_records_main_commit_not_head(conn, pid, tmp_path, now):
    from tests.conftest import add_access

    repo = tmp_path / "r"
    repo.mkdir()
    main_sha = _repo(repo)
    add_access(conn, pid["alpha"], repo)
    git_collector.run(conn, now=now, sources={})
    row = conn.execute("SELECT * FROM git_state").fetchone()
    assert row["ok"] == 1 and row["main_commit"] == main_sha


# ------------------------------------------------------------------ main à frente de prod (info)

def _git_state(conn, project_id, sha, when):
    conn.execute("INSERT INTO git_state (project_id, ts, ok, last_commit_at, main_commit) VALUES (?, ?, 1, ?, ?)",
                 (project_id, iso(when), iso(when), sha))
    conn.commit()


def _deploy_row(conn, project_id, env, ok, sha, when):
    conn.execute("INSERT INTO deploys (project_id, ts, ok, env, commit_sha, source) VALUES (?, ?, ?, ?, ?, 'job')",
                 (project_id, iso(when), ok, env, sha))
    conn.commit()


def test_main_ahead_of_prod_is_info_only_in_daily_summary(conn, clock, pid):
    add_channel(conn)
    collector_ok(conn, "git")
    _deploy_row(conn, pid["alpha"], "prod", 1, "aaaaaaa", clock())
    _git_state(conn, pid["alpha"], "b" * 40, clock())
    _tick()
    a = all_alerts(conn, "git.main_a_frente_de_prod")
    assert len(a) == 1 and a[0]["severity"] == "info" and a[0]["project"] == "alpha"
    assert deliveries(conn, a[0]["id"]) == []
    summary = alerts.build_daily_summary(conn, clock())
    assert any("alpha" in ln for ln in summary["secoes"][0]["linhas"])
    _deploy_row(conn, pid["alpha"], "prod", 1, "b" * 40, clock())               # publicado
    _tick()
    assert all_alerts(conn, "git.main_a_frente_de_prod")[0]["state"] == "resolvido"


def test_main_ahead_ignores_failed_homol_short_sha_and_missing_data(conn, clock, pid):
    collector_ok(conn, "git")
    _deploy_row(conn, pid["alpha"], "prod", 1, "abcdef1", clock())
    _deploy_row(conn, pid["alpha"], "prod", 0, "9999999", clock())              # falhou: não conta
    _deploy_row(conn, pid["alpha"], "homol", 1, "8888888", clock())             # homol: não conta
    _git_state(conn, pid["alpha"], "abcdef1" + "0" * 33, clock())                 # mesmo commit (curto x longo)
    _deploy_row(conn, pid["beta"], "prod", 1, None, clock())                      # sem commit: não sabe
    _git_state(conn, pid["beta"], "c" * 40, clock())
    _tick()
    assert all_alerts(conn, "git.main_a_frente_de_prod") == []


# ------------------------------------------------------------------ deploy sem backup recente (aviso)

def test_deploy_without_recent_backup_uses_user_band_at_deploy_time(conn, clock, pid):
    collector_ok(conn, "backups")
    _tick()                                                                        # cursores no fim
    conn.execute("INSERT INTO backups (service, ts, ok) VALUES ('alpha', ?, 1)", (iso(clock() - timedelta(days=5)),))
    conn.execute("INSERT INTO backups (service, ts, ok) VALUES ('beta', ?, 1)", (iso(clock() - timedelta(hours=2)),))
    conn.commit()
    _deploy_row(conn, pid["alpha"], "prod", 1, SHA, clock())                      # 5 dias > aviso de 3: alerta
    _deploy_row(conn, pid["beta"], "prod", 1, SHA, clock())                       # backup recente: não
    _deploy_row(conn, pid["alpha"], "homol", 1, SHA, clock())                     # homol: não conta
    _tick()
    a = all_alerts(conn, "deploy.sem_backup")
    assert [(x["fingerprint"], x["severity"], x["state"]) for x in a] == \
        [("deploy.sem_backup:alpha", "aviso", "aberto")]
    assert "5" in a[0]["summary"]
    clock.advance(hours=1)
    conn.execute("INSERT INTO backups (service, ts, ok) VALUES ('alpha', ?, 1)", (iso(clock()),))
    conn.commit()
    collector_ok(conn, "backups")
    _tick()
    assert all_alerts(conn, "deploy.sem_backup")[0]["state"] == "resolvido"    # backup ok


def test_deploy_backup_check_is_as_of_deploy_time(conn, clock, pid):
    collector_ok(conn, "backups")
    _tick()
    _deploy_row(conn, pid["alpha"], "prod", 1, SHA, clock() - timedelta(hours=1))
    conn.execute("INSERT INTO backups (service, ts, ok) VALUES ('alpha', ?, 1)", (iso(clock() - timedelta(days=9)),))
    conn.execute("INSERT INTO backups (service, ts, ok) VALUES ('alpha', ?, 1)", (iso(clock()),))   # DEPOIS do deploy
    conn.commit()
    _set_thresholds(conn, {"backup": {"warn_days": 1, "danger_days": 2}})
    _tick()
    a = all_alerts(conn, "deploy.sem_backup")
    assert len(a) == 1                                                             # o backup de depois não vale
    assert a[0]["state"] == "resolvido"                                            # mas já está ok agora


def test_deploy_without_any_backup_configured_does_not_alert(conn, clock, pid):
    collector_ok(conn, "backups")
    _tick()
    _deploy_row(conn, pid["gamma"], "prod", 1, SHA, clock())
    _tick()
    assert all_alerts(conn, "deploy.sem_backup") == []


def test_catalog_lists_new_detectors_and_pending_ones(client):
    cat = client.get("/api/alerts/catalog").json()
    for k in ("rotina.aviso", "disco.enchendo", "git.main_a_frente_de_prod", "deploy.sem_backup"):
        assert k in cat["kinds"], k
    ni = cat["not_implemented"]
    keys = set(ni) if isinstance(ni, dict) else {x.get("kind") for x in ni}
    assert "cofre.acesso_incomum" in keys and any("openrouter" in k for k in keys)
    assert "disco.enchendo" not in keys and "deploy_sem_backup" not in keys


def test_infra_deploys_expose_env_commit_and_job(client, conn, clock, pid):
    _deploy_row(conn, pid["alpha"], "prod", 1, SHA, clock())
    d = client.get("/api/infra").json()["deploys"][0]
    assert (d["project"], d["env"], d["commit_sha"], d["ok"]) == ("alpha", "prod", SHA, True) and "job_id" in d


def test_deploy_without_backup_resolves_when_backup_band_disabled(conn, clock, pid):
    collector_ok(conn, "backups")
    _tick()
    conn.execute("INSERT INTO backups (service, ts, ok) VALUES ('alpha', ?, 1)", (iso(clock() - timedelta(days=9)),))
    conn.commit()
    _deploy_row(conn, pid["alpha"], "prod", 1, SHA, clock())
    _tick()
    assert all_alerts(conn, "deploy.sem_backup")[0]["state"] == "aberto"
    _set_thresholds(conn, {"backup": {"enabled": False}})
    _tick()
    assert all_alerts(conn, "deploy.sem_backup")[0]["state"] == "resolvido"
