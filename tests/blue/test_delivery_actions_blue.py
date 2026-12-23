"""Azuis das ações fixas de publicação/reinício no relatório da execução
(https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2336).

A proposta é derivada pelo servidor dos commits e arquivos da execução; a ação vira um job normal
(requested -> approved -> running -> done|failed), com confirmação dupla e destinos fixos na allowlist.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess

import pytest

from server import delivery_actions as da
from server import jobs_core as jc
from server import runner
from server.collectors import iso
from tests.blue.test_jobs_blue import AUTH, HIL, _script, env  # noqa: F401  (fixture)

HEAD = "a" * 40
TARGETS = {
    "deploy": {
        "z-cockpit-front": {"script": "/opt/z-cockpit/bin/publish-front.sh", "project": "z-cockpit", "env": "prod",
                            "revision": True},
        "z-cockpit": {"script": "/opt/z-cockpit/bin/deploy.sh", "project": "z-cockpit", "env": "prod",
                      "revision": True},
    },
    "restart_service": {"z-cockpit": "z-cockpit.service"},
    "backup": {"z-cockpit": "/opt/z-cockpit/bin/backup-db.sh"},
}
GIT_FRONT = {"commits": [f"{HEAD[:7]} feat(web): x"], "dirty": 0, "head": HEAD,
             "files": ["web/app/lib/x.js", "web/app/test/x.test.js", ".docs/app-web/x.md"]}
GIT_BACKEND = {"commits": [f"{HEAD[:7]} fix(server): y"], "dirty": 0, "head": HEAD,
               "files": ["server/runner.py", "tests/blue/test_x.py"]}


def _targets(tmp_path, monkeypatch, data=None):
    path = tmp_path / "targets.json"
    path.write_text(json.dumps(TARGETS if data is None else data))
    monkeypatch.setenv("COCKPIT_JOB_TARGETS_FILE", str(path))
    return path


def _git_repo(path, files_by_commit):
    """Cria um repo git de verdade com um commit por item (lista de {caminho: conteúdo})."""
    path.mkdir(parents=True)
    git = lambda *a: subprocess.run(["git", "-C", str(path), *a], capture_output=True, text=True, check=True)
    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "Teste")
    out = []
    for i, files in enumerate(files_by_commit, 1):
        for rel, body in files.items():
            f = path / rel
            if body is None:
                f.unlink(missing_ok=True)
                continue
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(body)
        git("add", "-A")
        git("commit", "-q", "-m", f"commit {i}")
        out.append(git("rev-parse", "HEAD").stdout.strip())
    return out


def _app_copy(path, files):
    for rel, body in files.items():
        f = path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body)
    return path


def _run_job(conn, pid, report_json, *, summary="Tarefa z-cockpit#36 → codex", state="done"):
    now = iso(jc.utcnow())
    jid = conn.execute(
        "INSERT INTO jobs (project_id, kind, summary, payload_json, state, requested_by, requested_at, "
        "approved_by, approved_at, ended_at, report_json) VALUES (?, 'run_agent', ?, ?, ?, 'hil', ?, 'hil', ?, ?, ?)",
        (pid["z-cockpit"], summary, json.dumps({"agent": "codex", "tier": "light", "prompt": "x"}),
         state, now, now, now, report_json)).lastrowid
    conn.commit()
    return jid


def _report(actions, **extra):
    return json.dumps({"structured": True, "feito": ["entregue"], "nao_feito": [], "precisa": [],
                       "actions": actions, **extra})


@pytest.fixture
def proj(conn, pid):
    conn.execute("INSERT INTO projects (slug, name, is_active, parking_lot, next_action, stage) "
                 "VALUES ('z-cockpit', 'Cockpit', 1, 0, 'x', 'producao')")
    conn.commit()
    return {**pid, "z-cockpit": conn.execute("SELECT id FROM projects WHERE slug='z-cockpit'").fetchone()["id"]}


# ------------------------------------------------------------------ derivação da proposta

def test_static_only_commit_offers_only_publish_front(tmp_path):
    acts = da.propose("z-cockpit", GIT_FRONT, targets=TARGETS, cwd=str(tmp_path), app_directory=str(tmp_path / "app"))
    assert [a["id"] for a in acts] == ["publish_front"]
    a = acts[0]
    assert (a["kind"], a["target"], a["commit"], a["commit_short"]) == ("deploy", "z-cockpit-front", HEAD, HEAD[:7])
    assert a["available"] is True and a["reason"] is None
    assert "Publicar front" in a["label"] and "Publicar" in a["effect"]
    assert a["steps"] and "www" in a["effect"]


def test_backend_commit_when_copy_differs_offers_install_and_restart(tmp_path):
    app = _app_copy(tmp_path / "app", {"server/runner.py": "novo\n"})
    acts = da.propose("z-cockpit", GIT_BACKEND, targets=TARGETS, app_directory=str(app), cwd=str(tmp_path))
    assert [a["id"] for a in acts] == ["install_cockpit"]
    a = acts[0]
    assert (a["kind"], a["target"], a["commit"]) == ("deploy", "z-cockpit", HEAD)
    assert len(a["steps"]) == 2
    assert "instal" in a["label"].lower() and "reinici" in a["label"].lower()
    assert "instala" in a["effect"].lower() and "reinicia" in a["effect"].lower()


def test_backend_commit_already_installed_offers_only_restart(tmp_path):
    app = _app_copy(tmp_path / "app", {"server/runner.py": "novo\n"})
    repo = tmp_path / "repo"
    sha = _git_repo(repo, [{"server/runner.py": "novo\n"}])[0]
    git = {"commits": [f"{sha[:7]} fix(server): y"], "dirty": 0, "head": sha, "files": ["server/runner.py"]}
    acts = da.propose("z-cockpit", git, targets=TARGETS, app_directory=str(app), cwd=str(repo))
    assert [a["id"] for a in acts] == ["restart_cockpit"]
    a = acts[0]
    assert (a["kind"], a["target"], a["commit"]) == ("restart_service", "z-cockpit", sha)
    assert a["available"] is True


def test_front_and_backend_together_offer_both_actions(tmp_path):
    repo = tmp_path / "repo"
    sha = _git_repo(repo, [{"server/runner.py": "novo\n", "web/app/x.js": "x\n"}])[0]
    app = _app_copy(tmp_path / "app", {"server/runner.py": "antigo\n"})
    git = {"commits": [f"{sha[:7]} x"], "dirty": 0, "head": sha, "files": ["server/runner.py", "web/app/x.js"]}
    acts = da.propose("z-cockpit", git, targets=TARGETS, app_directory=str(app), cwd=str(repo))
    assert [a["id"] for a in acts] == ["publish_front", "install_cockpit"]


def test_irrelevant_or_missing_commit_offers_nothing():
    git = {"commits": ["abc1234 docs"], "dirty": 0, "head": HEAD,
           "files": [".docs/x.md", "tests/test_x.py", "deploy/bin/deploy.sh"]}
    assert da.propose("z-cockpit", git, targets=TARGETS) == []
    assert da.propose("outro-projeto", GIT_FRONT, targets=TARGETS) == []
    assert da.propose("z-cockpit", {**GIT_FRONT, "commits": [], "head": None}, targets=TARGETS) == []
    assert da.propose("z-cockpit", {**GIT_FRONT, "commits": [], "head": HEAD}, targets=TARGETS) == []
    assert da.propose("z-cockpit", None, targets=TARGETS) == []


def test_allowlist_controls_availability_with_reason(tmp_path):
    without_front = {**TARGETS, "deploy": {"z-cockpit": TARGETS["deploy"]["z-cockpit"]}}
    a = da.propose("z-cockpit", GIT_FRONT, targets=without_front)[0]
    assert a["available"] is False and "allowlist" in a["reason"]
    no_rev = {**TARGETS, "deploy": {"z-cockpit-front": {"script": "/x.sh", "project": "z-cockpit", "env": "prod"},
                                    "z-cockpit": TARGETS["deploy"]["z-cockpit"]}}
    a = da.propose("z-cockpit", GIT_FRONT, targets=no_rev)[0]
    assert a["available"] is False and "revisão" in a["reason"]
    no_restart = {**TARGETS, "restart_service": {}}
    repo = tmp_path / "repo"
    sha = _git_repo(repo, [{"server/runner.py": "novo\n"}])[0]
    app = _app_copy(tmp_path / "app", {"server/runner.py": "novo\n"})
    git = {"commits": [f"{sha[:7]} y"], "dirty": 0, "head": sha, "files": ["server/runner.py"]}
    acts = da.propose("z-cockpit", git, targets=no_restart, cwd=str(repo), app_directory=str(app))
    assert [x["id"] for x in acts] == ["restart_cockpit"]
    assert acts[0]["available"] is False and "allowlist" in acts[0]["reason"]


def test_the_34_case_is_front_only_and_never_restarts_api(tmp_path):
    """Caso https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2334 (mudou só web/): a proposta
    é Publicar front; nenhuma ação de reiniciar aparece."""
    repo = tmp_path / "repo"
    sha = _git_repo(repo, [{"web/app/lib/job-toast.js": "// novo\n"}])[0]
    git = {"commits": [f"{sha[:7]} feat(web): recolher cards"], "dirty": 0, "head": sha,
           "files": ["web/app/lib/job-toast.js", "web/app/lib/job-progress.js", "web/app/app.css"]}
    acts = da.propose("z-cockpit", git, targets=TARGETS, cwd=str(repo), app_directory=str(tmp_path / "app"))
    assert [a["id"] for a in acts] == ["publish_front"]
    assert all(a["kind"] != "restart_service" for a in acts)


# ------------------------------------------------------------------ payload, allowlist e runner

def test_deploy_payload_accepts_commit_only_for_revision_target(tmp_path, monkeypatch, conn):
    _targets(tmp_path, monkeypatch)
    payload, _ = jc.validate_payload("deploy", {"target": "z-cockpit-front", "commit": HEAD}, conn)
    assert payload == {"target": "z-cockpit-front", "commit": HEAD}
    no_commit, _ = jc.validate_payload("deploy", {"target": "z-cockpit-front"}, conn)
    assert no_commit == {"target": "z-cockpit-front"}
    base = jc.load_targets()
    monkeypatch.setattr(jc, "load_targets",
                        lambda: {**base, "deploy": {**base["deploy"], "sem-rev": "/x.sh"}})
    # sem revision:true na forma objeto, commit é recusado
    data = {"deploy": {"sem-rev": {"script": "/x.sh", "project": "z-cockpit", "env": "prod"}}}
    monkeypatch.setattr(jc, "_read_targets_file", lambda: {**data, "restart_service": {}})
    with pytest.raises(jc.PayloadError):
        jc.validate_payload("deploy", {"target": "sem-rev", "commit": HEAD}, conn)


def test_deploy_target_meta_revision_flag_strict(tmp_path, monkeypatch):
    data = {"deploy": {
        "ok": {"script": "/x.sh", "project": "z-cockpit", "env": "prod", "revision": True},
        "false": {"script": "/x.sh", "project": "z-cockpit", "env": "prod", "revision": False},
        "num": {"script": "/x.sh", "project": "z-cockpit", "env": "prod", "revision": 1},
        "other": {"script": "/x.sh", "project": "z-cockpit", "env": "prod", "revision": "true"},
    }}
    path = tmp_path / "targets.json"
    path.write_text(json.dumps(data))
    monkeypatch.setenv("COCKPIT_JOB_TARGETS_FILE", str(path))
    assert jc.deploy_target_meta("ok")["revision"] is True and jc.deploy_accepts_revision("ok")
    assert jc.deploy_accepts_revision("false") is False
    assert jc.deploy_target_meta("num") is None and jc.deploy_accepts_revision("num") is False
    assert jc.deploy_target_meta("other") is None
    allowed = set(jc.load_targets()["deploy"])
    assert {"ok", "false", "num", "other"} <= allowed             # script válido fica na allowlist antiga, sem revision


def test_runner_build_passes_commit_as_last_argument_for_revision(tmp_path, monkeypatch):
    script = _script(tmp_path / "deploy.sh", "true\n")
    path = tmp_path / "targets.json"
    path.write_text(json.dumps({"deploy": {
        "rev": {"script": str(script), "project": "z-cockpit", "env": "prod", "revision": True},
        "old": str(script)}}))
    monkeypatch.setenv("COCKPIT_JOB_TARGETS_FILE", str(path))
    assert runner._build("deploy", {"target": "rev", "commit": HEAD}) == [str(script), HEAD]
    assert runner._build("deploy", {"target": "rev"}) == [str(script)]
    assert runner._build("deploy", {"target": "old"}) == [str(script)]
    with pytest.raises(LookupError):
        runner._build("deploy", {"target": "old", "commit": HEAD})
    with pytest.raises(LookupError):
        runner._build("deploy", {"target": "rev", "commit": "ABC"})


def test_runner_executes_revision_and_records_deploy(client, tmp_path, monkeypatch, conn, proj):
    argf = tmp_path / "arg"
    script = _script(tmp_path / "front.sh", f'echo "z-cockpit-deploy-commit: {HEAD}"\nprintf "%s" "$1" > {argf}\necho ok\n')
    path = tmp_path / "targets.json"
    path.write_text(json.dumps({"deploy": {"z-cockpit-front": {"script": str(script), "project": "z-cockpit",
                                                             "env": "prod", "revision": True}},
                                "restart_service": {"z-cockpit": "z-cockpit.service"}}))
    monkeypatch.setenv("COCKPIT_JOB_TARGETS_FILE", str(path))
    monkeypatch.setenv("COCKPIT_SYSTEMCTL", str(_script(tmp_path / "systemctl", "true\n")))
    report = _report([{"id": "publish_front", "label": "Publicar front", "kind": "deploy",
                       "target": "z-cockpit-front", "commit": HEAD, "commit_short": HEAD[:7],
                       "effect": "Publica o front.", "steps": ["Publicar"]}])
    src = _run_job(conn, proj, report)
    r = client.post(f"/api/jobs/{src}/actions/publish_front", headers=HIL)
    assert r.status_code == 201, r.text
    job = r.json()
    assert job["state"] == "requested" and job["kind"] == "deploy"
    assert job["payload"] == {"target": "z-cockpit-front", "commit": HEAD}
    a1 = client.post(f"/api/jobs/{job['id']}/approve", headers=HIL)
    assert a1.status_code == 428
    a2 = client.post(f"/api/jobs/{job['id']}/approve", headers=HIL, json={"confirm_token": a1.json()["confirm_token"]})
    assert a2.status_code == 200 and a2.json()["state"] == "approved"
    assert runner.run_once() == [{"id": job["id"], "state": "done", "exit_code": 0}]
    assert argf.read_text() == HEAD
    d = conn.execute("SELECT * FROM deploys WHERE job_id = ?", (job["id"],)).fetchone()
    assert d and d["commit_sha"] == HEAD and d["ok"] == 1 and d["env"] == "prod" and d["project_id"] == proj["z-cockpit"]
    # o relatório de origem agora mostra o job e o estado final
    got = client.get(f"/api/jobs/{src}").json()["report"]["actions"][0]
    assert got["job_id"] == job["id"] and got["job_state"] == "done" and got["available"] is True


# ------------------------------------------------------------------ API: autorização, inválido, duplicata, falha

def test_action_api_authorization_and_shape(client, env, tmp_path, monkeypatch, conn, proj):
    _targets(tmp_path, monkeypatch)
    report = _report([{"id": "publish_front", "label": "Publicar front", "kind": "deploy",
                       "target": "z-cockpit-front", "commit": HEAD, "commit_short": HEAD[:7],
                       "effect": "Publica o front.", "steps": ["Publicar"]}])
    src = _run_job(conn, proj, report)
    url = f"/api/jobs/{src}/actions/publish_front"
    assert client.post(url, headers={"X-Actor": "codex"}).status_code == 403
    assert client.post(url, headers={"Authorization": "Bearer zc_naoexiste"}).status_code == 401
    assert client.post("/api/jobs/999999/actions/publish_front", headers=HIL).status_code == 404
    assert client.post(f"/api/jobs/{src}/actions/nao_existe", headers=HIL).status_code == 404
    # job que não é run_agent não tem ações de relatório
    other = client.post("/api/jobs", json={"kind": "backup", "payload": {"target": "z-cockpit"}}, headers=AUTH).json()["id"]
    assert client.post(f"/api/jobs/{other}/actions/publish_front", headers=HIL).status_code == 404
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = 'deploy'").fetchone()[0] == 0
    ok = client.post(url, headers=HIL)
    assert ok.status_code == 201 and ok.json()["requested_by"] == "hil"


def test_action_api_invalid_target_unavailable_is_refused(client, tmp_path, monkeypatch, conn, proj):
    no_front = {**TARGETS, "deploy": {"z-cockpit": TARGETS["deploy"]["z-cockpit"]}}
    _targets(tmp_path, monkeypatch, no_front)
    report = _report([{"id": "publish_front", "label": "Publicar front", "kind": "deploy",
                       "target": "z-cockpit-front", "commit": HEAD, "commit_short": HEAD[:7],
                       "effect": "Publica.", "steps": ["Publicar"]}])
    src = _run_job(conn, proj, report)
    # GET já mostra indisponível com motivo
    a = client.get(f"/api/jobs/{src}").json()["report"]["actions"][0]
    assert a["available"] is False and "allowlist" in a["reason"]
    r = client.post(f"/api/jobs/{src}/actions/publish_front", headers=HIL)
    assert r.status_code == 422
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = 'deploy'").fetchone()[0] == 0
    # destino adulterado no relatório também é 422
    bad = {**TARGETS, "deploy": {**TARGETS["deploy"], "outro": {"script": "/tmp/x", "project": "z-cockpit",
                                                                 "env": "prod", "revision": True}}}
    _targets(tmp_path, monkeypatch, bad)
    tampered = _report([{"id": "publish_front", "label": "Publicar front", "kind": "deploy",
                         "target": "outro", "commit": HEAD, "commit_short": HEAD[:7],
                         "effect": "x", "steps": ["x"]}])
    src2 = _run_job(conn, proj, tampered)
    assert client.post(f"/api/jobs/{src2}/actions/publish_front", headers=HIL).status_code == 422


def test_action_api_avoids_duplicate_and_tracks_state(client, tmp_path, monkeypatch, conn, proj):
    _targets(tmp_path, monkeypatch)
    report = _report([{"id": "restart_cockpit", "label": "Reiniciar Cockpit", "kind": "restart_service",
                       "target": "z-cockpit", "commit": HEAD, "commit_short": HEAD[:7],
                       "effect": "Reinicia.", "steps": ["Reiniciar"]}])
    src = _run_job(conn, proj, report)
    url = f"/api/jobs/{src}/actions/restart_cockpit"
    first = client.post(url, headers=HIL)
    assert first.status_code == 201
    jid = first.json()["id"]
    assert client.post(url, headers=HIL).status_code == 409
    assert conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = 'restart_service'").fetchone()[0] == 1
    got = client.get(f"/api/jobs/{src}").json()["report"]["actions"][0]
    assert got["job_id"] == jid and got["job_state"] == "requested"
    # depois de aprovado/rodando/concluído continua sem duplicar
    a1 = client.post(f"/api/jobs/{jid}/approve", headers=HIL)
    a2 = client.post(f"/api/jobs/{jid}/approve", headers=HIL, json={"confirm_token": a1.json()["confirm_token"]})
    assert a2.status_code == 200
    assert client.post(url, headers=HIL).status_code == 409
    monkeypatch.setenv("COCKPIT_SYSTEMCTL", str(_script(tmp_path / "systemctl", "true\n")))
    runner.run_once()
    assert client.post(url, headers=HIL).status_code == 409
    assert client.get(f"/api/jobs/{src}").json()["report"]["actions"][0]["job_state"] == "done"


def test_action_api_failure_is_visible_and_retry_is_possible(client, tmp_path, monkeypatch, conn, proj):
    fail = _script(tmp_path / "fail.sh", 'echo "falha de publicação" >&2\nexit 3\n')
    path = tmp_path / "targets.json"
    path.write_text(json.dumps({"deploy": {"z-cockpit-front": {"script": str(fail), "project": "z-cockpit",
                                                             "env": "prod", "revision": True}},
                                "restart_service": {"z-cockpit": "z-cockpit.service"}}))
    monkeypatch.setenv("COCKPIT_JOB_TARGETS_FILE", str(path))
    report = _report([{"id": "publish_front", "label": "Publicar front", "kind": "deploy",
                       "target": "z-cockpit-front", "commit": HEAD, "commit_short": HEAD[:7],
                       "effect": "Publica.", "steps": ["Publicar"]}])
    src = _run_job(conn, proj, report)
    job = client.post(f"/api/jobs/{src}/actions/publish_front", headers=HIL).json()
    a1 = client.post(f"/api/jobs/{job['id']}/approve", headers=HIL).json()
    client.post(f"/api/jobs/{job['id']}/approve", headers=HIL, json={"confirm_token": a1["confirm_token"]})
    assert runner.run_once()[0]["state"] == "failed"
    a = client.get(f"/api/jobs/{src}").json()["report"]["actions"][0]
    assert a["job_state"] == "failed" and "falha de publicação" in (a["job_error"] or "")
    # depois de falhar, a mesma ação pode ser pedida de novo (sem duplicar enquanto a nova está ativa)
    again = client.post(f"/api/jobs/{src}/actions/publish_front", headers=HIL)
    assert again.status_code == 201 and again.json()["id"] != job["id"]
    assert client.post(f"/api/jobs/{src}/actions/publish_front", headers=HIL).status_code == 409


def test_task_reports_endpoint_carries_actions(client, tmp_path, monkeypatch, conn, proj):
    _targets(tmp_path, monkeypatch)
    tid = conn.execute("INSERT INTO tasks (project_id, scope, code, title, status, body, priority) "
                       "VALUES (?, 'projeto', '36', 'Ação', 'aberta', '', 'media')", (proj["z-cockpit"],)).lastrowid
    conn.commit()
    report = _report([{"id": "publish_front", "label": "Publicar front", "kind": "deploy",
                       "target": "z-cockpit-front", "commit": HEAD, "commit_short": HEAD[:7],
                       "effect": "Publica.", "steps": ["Publicar"]}],
                     git={"commits": [f"{HEAD[:7]} x"], "dirty": 0, "head": HEAD, "files": ["web/app/x.js"]})
    now = iso(jc.utcnow())
    conn.execute("INSERT INTO jobs (project_id, kind, summary, payload_json, state, requested_by, requested_at, "
                 "approved_by, approved_at, ended_at, report_json) VALUES (?, 'run_agent', 'Tarefa z-cockpit#36 → codex', ?, "
                 "'done', 'hil', ?, 'hil', ?, ?, ?)",
                 (proj["z-cockpit"], json.dumps({"agent": "codex", "tier": "light", "prompt": "x", "task_id": tid,
                                                  "project": "z-cockpit"}), now, now, now, report))
    conn.commit()
    reps = client.get(f"/api/tasks/{tid}/reports").json()["reports"]
    assert reps[0]["report"]["actions"][0]["available"] is True


# ------------------------------------------------------------------ scripts de publicação e instalação

def test_publish_front_script_publishes_only_the_approved_commit(tmp_path):
    repo = tmp_path / "repo"
    c1, c2 = _git_repo(repo, [
        {"web/app/old.js": "antigo\n", "web/app/a.js": "v1\n", "web/index.html": "raiz\n"},
        {"web/app/a.js": "v2\n", "web/app/novo.js": "novo\n", "web/app/old.js": None},
    ])
    (repo / "web/app/sujo.js").write_text("sem commit\n")        # árvore de trabalho suja: nunca publica
    www = tmp_path / "www"
    (www / "app").mkdir(parents=True)
    (www / "app/stale.js").write_text("sobra antiga\n")           # não está no commit: sai
    (www / "index.html").write_text("backup da raiz\n")
    script = os.path.join(os.path.dirname(os.path.dirname(__file__)), "..", "deploy", "bin", "publish-front.sh")
    env = {**os.environ, "COCKPIT_REPO": str(repo), "COCKPIT_WWW": str(www),
           "GIT_TEST_ASSUME_DIFFERENT_OWNER": "1"}
    r = subprocess.run([script, c1], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert f"z-cockpit-deploy-commit: {c1}" in r.stdout
    assert (www / "app/a.js").read_text() == "v1\n"
    assert (www / "app/old.js").read_text() == "antigo\n"
    assert not (www / "app/novo.js").exists() and not (www / "app/stale.js").exists()
    assert not (www / "app/sujo.js").exists()
    assert (www / "index.html").read_text() == "backup da raiz\n"
    r2 = subprocess.run([script, c2], capture_output=True, text=True, env=env)
    assert r2.returncode == 0, r2.stderr
    assert (www / "app/a.js").read_text() == "v2\n" and (www / "app/novo.js").read_text() == "novo\n"
    assert not (www / "app/old.js").exists()
    assert not (www / "app/sujo.js").exists()
    for bad in ("", "zzzzzzz", "ABCDEF1", c1 + ";id", "a" * 41):
        assert subprocess.run([script, bad], capture_output=True, env=env).returncode != 0


def test_publish_front_script_fails_when_commit_does_not_exist(tmp_path):
    repo = tmp_path / "repo"
    _git_repo(repo, [{"web/app/a.js": "v1\n"}])
    www = tmp_path / "www"
    www.mkdir(exist_ok=True)
    script = os.path.join(os.path.dirname(os.path.dirname(__file__)), "..", "deploy", "bin", "publish-front.sh")
    r = subprocess.run([script, "deadbee"], capture_output=True, text=True,
                       env={**os.environ, "COCKPIT_REPO": str(repo), "COCKPIT_WWW": str(www)})
    assert r.returncode != 0 and not (www / "app").exists()


def test_deploy_script_installs_versioned_code_and_restarts(tmp_path):
    repo = tmp_path / "repo"
    c1, c2 = _git_repo(repo, [{"server/app.py": "v1\n", "web/app/a.js": "web\n"}, {"server/app.py": "v2\n"}])
    app = tmp_path / "app"
    app.mkdir()
    (app / "server").mkdir()
    (app / "server/stale.py").write_text("antigo\n")
    ctl = _script(tmp_path / "systemctl", f'echo "$@" > {tmp_path / "ctl"}\n')
    script = os.path.join(os.path.dirname(os.path.dirname(__file__)), "..", "deploy", "bin", "deploy.sh")
    env = {**os.environ, "COCKPIT_REPO": str(repo), "COCKPIT_APP_DIR": str(app), "COCKPIT_SYSTEMCTL": str(ctl),
           "GIT_TEST_ASSUME_DIFFERENT_OWNER": "1"}
    r = subprocess.run([script, c2], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert f"z-cockpit-deploy-commit: {c2}" in r.stdout
    assert (app / "server/app.py").read_text() == "v2\n"
    assert (tmp_path / "ctl").read_text().strip() == "restart z-cockpit.service"
    # um commit anterior também pode ser instalado quando pedido pela revisão explícita
    r1 = subprocess.run([script, c1], capture_output=True, text=True, env=env)
    assert r1.returncode == 0, r1.stderr
    assert (app / "server/app.py").read_text() == "v1\n"


def test_deploy_keeps_the_live_tree_when_an_old_file_cannot_be_removed(tmp_path):
    if subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode != 0:
        pytest.skip("sudo -n indisponível para criar arquivo de outro dono")
    repo = tmp_path / "repo"
    commit, = _git_repo(repo, [{"server/app.py": "v2\n"}])
    app = tmp_path / "app"
    cache = app / "server" / "__pycache__"
    cache.mkdir(parents=True)
    (app / "server" / "app.py").write_text("v1\n")
    locked = cache / "foreign.pyc"
    locked.write_text("pyc\n")
    subprocess.run(["sudo", "-n", "chown", "root:root", str(cache), str(locked)], check=True)
    subprocess.run(["sudo", "-n", "chmod", "555", str(cache)], check=True)
    ctl = _script(tmp_path / "systemctl", f'echo "$@" > {tmp_path / "ctl"}\n')
    script = os.path.join(os.path.dirname(os.path.dirname(__file__)), "..", "deploy", "bin", "deploy.sh")
    env = {**os.environ, "COCKPIT_REPO": str(repo), "COCKPIT_APP_DIR": str(app), "COCKPIT_SYSTEMCTL": str(ctl),
           "GIT_TEST_ASSUME_DIFFERENT_OWNER": "1"}
    try:
        r = subprocess.run([script, commit], capture_output=True, text=True, env=env)
        assert r.returncode == 0, r.stderr
        assert (app / "server" / "app.py").read_text() == "v2\n"
    finally:
        subprocess.run(["sudo", "-n", "chown", "-R", f"{os.getuid()}:{os.getgid()}", str(app)], check=False)
        subprocess.run(["sudo", "-n", "chmod", "-R", "u+rwx", str(app)], check=False)


def _run_under_restrict_suid(argv, env):
    """O runner de deploy sobe com RestrictSUIDSGID=yes; o GNU tar 1.35 falha aí com ENOSYS."""
    systemd_run = subprocess.run(["systemd-run", "--user", "--wait", "--pipe", "--collect",
                                  "-p", "RestrictSUIDSGID=yes", "--", "true"],
                                 capture_output=True, text=True)
    if systemd_run.returncode != 0:
        pytest.skip("systemd-run --user indisponível para RestrictSUIDSGID")
    setenv = [f"--setenv={key}={env[key]}" for key in
              ("PATH", "HOME", "COCKPIT_REPO", "COCKPIT_APP_DIR", "COCKPIT_SYSTEMCTL",
               "COCKPIT_WWW", "GIT_TEST_ASSUME_DIFFERENT_OWNER") if key in env]
    return subprocess.run(
        ["systemd-run", "--user", "--wait", "--pipe", "--collect",
         "-p", "RestrictSUIDSGID=yes", *setenv, "--", *argv],
        capture_output=True, text=True)


def test_deploy_and_publish_extract_commit_under_restrict_suid(tmp_path):
    repo = tmp_path / "repo"
    commit, = _git_repo(repo, [{"server/app.py": "v1\n", "web/app/a.js": "web\n",
                                "web/lib/x.js": "lib\n"}])
    app = tmp_path / "app"
    app.mkdir()
    ctl = _script(tmp_path / "systemctl", f'echo "$@" > {tmp_path / "ctl"}\n')
    deploy = os.path.join(os.path.dirname(os.path.dirname(__file__)), "..", "deploy", "bin", "deploy.sh")
    env = {**os.environ, "COCKPIT_REPO": str(repo), "COCKPIT_APP_DIR": str(app),
           "COCKPIT_SYSTEMCTL": str(ctl), "GIT_TEST_ASSUME_DIFFERENT_OWNER": "1"}
    r = _run_under_restrict_suid([deploy, commit], env)
    assert r.returncode == 0, r.stderr
    assert (app / "server/app.py").read_text() == "v1\n"

    www = tmp_path / "www"
    www.mkdir(exist_ok=True)
    publish = os.path.join(os.path.dirname(os.path.dirname(__file__)), "..", "deploy", "bin", "publish-front.sh")
    env_pub = {**os.environ, "COCKPIT_REPO": str(repo), "COCKPIT_WWW": str(www),
               "GIT_TEST_ASSUME_DIFFERENT_OWNER": "1"}
    r2 = _run_under_restrict_suid([publish, commit], env_pub)
    assert r2.returncode == 0, r2.stderr
    assert (www / "app/a.js").read_text() == "web\n"


def test_publish_front_script_refuses_destination_it_cannot_replace(tmp_path):
    repo = tmp_path / "repo"
    commit, = _git_repo(repo, [{"web/app/a.js": "v1\n", "web/app/app.css": "css\n"}])
    www = tmp_path / "www"
    (www / "app").mkdir(parents=True)
    (www / "app/app.css").write_text("velho\n")
    (www / "app").chmod(0o555)
    script = os.path.join(os.path.dirname(os.path.dirname(__file__)), "..", "deploy", "bin", "publish-front.sh")
    r = subprocess.run([script, commit], capture_output=True, text=True,
                       env={**os.environ, "COCKPIT_REPO": str(repo), "COCKPIT_WWW": str(www),
                            "GIT_TEST_ASSUME_DIFFERENT_OWNER": "1"})
    (www / "app").chmod(0o755)
    assert r.returncode != 0
    assert "destino sem escrita" in r.stderr
    assert (www / "app/app.css").read_text() == "velho\n"
