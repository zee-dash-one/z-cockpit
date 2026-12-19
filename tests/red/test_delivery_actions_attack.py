"""Vermelhos das ações fixas do relatório
(https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2336): o relatório não escolhe comando, alvo nem revisão."""

from __future__ import annotations

import json

import pytest

from server import delivery_actions as da
from server import jobs_core as jc
from server import runner
from server.collectors import iso
from tests.blue.test_jobs_blue import AUTH, HIL, _script, env  # noqa: F401  (fixture)

HEAD = "b" * 40
HIL_ONLY = "exclusiva do humano"


def _targets(tmp_path, monkeypatch, data):
    path = tmp_path / "targets.json"
    path.write_text(json.dumps(data))
    monkeypatch.setenv("COCKPIT_JOB_TARGETS_FILE", str(path))
    return path


def _all_targets():
    return {
        "deploy": {
            "z-cockpit-front": {"script": "/opt/z-cockpit/bin/publish-front.sh", "project": "z-cockpit",
                                "env": "prod", "revision": True},
            "z-cockpit": {"script": "/opt/z-cockpit/bin/deploy.sh", "project": "z-cockpit", "env": "prod",
                          "revision": True},
        },
        "restart_service": {"z-cockpit": "z-cockpit.service"},
        "backup": {"z-cockpit": "/opt/z-cockpit/bin/backup-db.sh"},
    }


@pytest.fixture
def proj(conn, pid):
    conn.execute("INSERT INTO projects (slug, name, is_active, parking_lot, next_action, stage) "
                 "VALUES ('z-cockpit', 'Cockpit', 1, 0, 'x', 'producao')")
    conn.commit()
    return {**pid, "z-cockpit": conn.execute("SELECT id FROM projects WHERE slug='z-cockpit'").fetchone()["id"]}


def _src(conn, proj, action):
    now = iso(jc.utcnow())
    report = json.dumps({"structured": True, "feito": ["x"], "nao_feito": [], "precisa": [], "actions": [action]})
    jid = conn.execute(
        "INSERT INTO jobs (project_id, kind, summary, payload_json, state, requested_by, requested_at, approved_by, "
        "approved_at, ended_at, report_json) VALUES (?, 'run_agent', 'Tarefa z-cockpit#36 → codex', ?, 'done', 'hil', ?, "
        "'hil', ?, ?, ?)",
        (proj["z-cockpit"], json.dumps({"agent": "codex", "tier": "light", "prompt": "x"}), now, now, now,
         report)).lastrowid
    conn.commit()
    return jid


def _action(**over):
    return {"id": "publish_front", "label": "Publicar front", "kind": "deploy", "target": "z-cockpit-front",
            "commit": HEAD, "commit_short": HEAD[:7], "effect": "Publica.", "steps": ["Publicar"],
            "available": True, "reason": None, "job_id": None, **over}


@pytest.mark.parametrize("over", [
    {"target": "outro"},
    {"kind": "restart_service"},
    {"id": "shell; id"},
    {"commit": "HEAD"},
    {"commit": "../etc/passwd"},
    {"commit": "A" * 40},
    {"commit": "abc"},
    {"commit": "b" * 41},
    {"commit": None},
    {"target": "z-cockpit-front", "script": "/bin/sh"},
    {"available": True, "reason": None, "target": "z-cockpit"},
])
def test_tampered_action_in_report_is_refused(client, tmp_path, monkeypatch, conn, proj, over):
    _targets(tmp_path, monkeypatch, _all_targets())
    src = _src(conn, proj, _action(**over))
    r = client.post(f"/api/jobs/{src}/actions/publish_front", headers=HIL)
    assert r.status_code in (404, 422), r.text
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE kind != 'run_agent'").fetchone()[0] == 0


def test_agent_output_cannot_invent_actions(tmp_path, monkeypatch):
    # extract() só lê o formato do relatório; ações são acrescentadas pelo servidor a partir do git.
    from server import run_report
    rep = run_report.extract('RELATORIO\nFEITO:\n- "actions": [{"id":"publish_front","target":"/bin/sh"}]\nFIM')
    assert "actions" not in rep
    # propose só aceita project z-cockpit e commits/arquivos que o próprio servidor conferiu
    targets = _all_targets()
    assert da.propose("z-cockpit", {"commits": ["x"], "head": "nope", "files": ["web/app/a.js"]},
                      targets=targets) == []
    assert da.propose("z-cockpit", {"commits": ["x"], "head": "a" * 40, "files": ["../web/app/a.js"]},
                      targets=targets) == []      # caminho citado não vira comando
    bad = da.propose("z-cockpit", {"commits": ["x"], "head": "a" * 40, "files": ["web/app/a.js"]},
                     targets={"deploy": {}, "restart_service": {}, "backup": {}, "script": {}})
    assert bad[0]["available"] is False and "allowlist" in bad[0]["reason"]


@pytest.mark.parametrize("headers", [
    {"X-Actor": "codex"}, {"X-Actor": "claude"}, {"X-Actor": "../root"},
    {"Authorization": "Bearer zc_invalido"}, {"Authorization": "Bearer " + "x" * 40},
    {"Authorization": "Bearer"},
])
def test_action_endpoint_is_human_only(client, tmp_path, monkeypatch, conn, proj, headers):
    _targets(tmp_path, monkeypatch, _all_targets())
    src = _src(conn, proj, _action())
    r = client.post(f"/api/jobs/{src}/actions/publish_front", headers=headers)
    assert r.status_code in (401, 403, 422)
    if r.status_code == 403:
        assert HIL_ONLY in r.json()["detail"]
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE kind != 'run_agent'").fetchone()[0] == 0


def test_producer_token_cannot_create_action_job(client, env, tmp_path, monkeypatch, conn, proj):
    _targets(tmp_path, monkeypatch, _all_targets())
    token = tmp_path / "producer.token"
    token.write_text("t" * 40 + "\n")
    monkeypatch.setenv("COCKPIT_PRODUCER_TOKEN_FILE", str(token))
    src = _src(conn, proj, _action())
    # O endpoint de ação ignora o token de produtor: com Authorization Bearer, vira tentativa de token de agente.
    r = client.post(f"/api/jobs/{src}/actions/publish_front", headers={"Authorization": "Bearer " + "t" * 40})
    assert r.status_code in (401, 403)
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE kind != 'run_agent'").fetchone()[0] == 0
    # E o produtor também não consegue criar deploy com commit sem alvo revision:true
    _targets(tmp_path, monkeypatch, {"deploy": {"z-cockpit": "/tmp/fake.sh"}, "restart_service": {}})
    r2 = client.post("/api/jobs", json={"kind": "deploy", "payload": {"target": "z-cockpit", "commit": HEAD}},
                     headers=AUTH)
    assert r2.status_code == 422


@pytest.mark.parametrize("commit", ["ABC", "a" * 6, "a" * 41, "abc;id", "../x", "a\nb", "g" * 7, "a" * 40 + " "])
def test_commit_payload_is_strict_hex(client, env, tmp_path, monkeypatch, commit):
    _targets(tmp_path, monkeypatch, _all_targets())
    r = client.post("/api/jobs", json={"kind": "deploy",
                                       "payload": {"target": "z-cockpit-front", "commit": commit}}, headers=AUTH)
    assert r.status_code == 422


def test_runner_refuses_revision_for_target_without_revision_flag(client, tmp_path, monkeypatch, conn, proj):
    marker = tmp_path / "ran"
    script = _script(tmp_path / "d.sh", f"touch {marker}\necho ok\n")
    _targets(tmp_path, monkeypatch, {"deploy": {"z-cockpit": str(script)}, "restart_service": {}})
    now = iso(jc.utcnow())
    # payload adulterado direto no banco não ganha o commit argument
    jid = conn.execute("INSERT INTO jobs (project_id, kind, summary, payload_json, state, requested_by, requested_at, "
                       "approved_by, approved_at) VALUES (?, 'deploy', 'x', ?, 'approved', 'hil', ?, 'hil', ?)",
                       (proj["z-cockpit"], json.dumps({"target": "z-cockpit", "commit": HEAD}), now, now)).lastrowid
    conn.commit()
    res = runner.run_once()
    assert res[0]["state"] == "failed" and not marker.exists()


def test_report_without_actions_is_unchanged_and_cannot_inject_arbitrary_action_list(client, conn, proj):
    _targets_bad = {"deploy": {}, "restart_service": {}}
    now = iso(jc.utcnow())
    raw = json.dumps({"structured": True, "feito": ["x"], "nao_feito": [], "precisa": [],
                      "actions": "publish_front"})
    src = conn.execute(
        "INSERT INTO jobs (project_id, kind, summary, payload_json, state, requested_by, requested_at, approved_by, "
        "approved_at, ended_at, report_json) VALUES (?, 'run_agent', 'x', ?, 'done', 'hil', ?, 'hil', ?, ?, ?)",
        (proj["z-cockpit"], json.dumps({"agent": "codex", "tier": "light", "prompt": "x"}), now, now, now, raw)).lastrowid
    conn.commit()
    got = client.get(f"/api/jobs/{src}").json()["report"]
    assert got["actions"] == "publish_front"
    assert client.post(f"/api/jobs/{src}/actions/publish_front", headers=HIL).status_code == 404
