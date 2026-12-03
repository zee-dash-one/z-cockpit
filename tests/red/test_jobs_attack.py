"""Vermelhos da tarefa 03: ataque e cenários inusitados contra jobs, aprovação, runner e wrapper."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from datetime import timedelta

import pytest

from server import agent_wrapper, jobs_core as jc, runner
from server.collectors import iso
from tests.blue.test_jobs_blue import (  # noqa: F401  (env é fixture)
    AGENT_PAYLOAD, AUTH, HIL, TOKEN, _script, approve, create, env, runs_of, state_of,
)

BODY = {"kind": "backup", "payload": {"target": "z-cockpit"}}
INJECTIONS = ["; rm -rf /", "$(id)", "`id`", "a\nb", "x\x00y", "‮gnp.exe", "| cat /etc/passwd", "&& id", "'; DROP TABLE jobs;--"]


# ------------------------------------------------------------------ token de produtor

@pytest.mark.parametrize("header", [
    None, "", "Bearer", "Bearer ", f"Bearer  {TOKEN}", f"Bearer {TOKEN} ", f" Bearer {TOKEN}", f"Bearer {TOKEN}x",
    f"Bearer {TOKEN[:-1]}", f"Basic {TOKEN}", TOKEN, f"Bearer {TOKEN.upper()}", b"Bearer \xc3\xa9\xc3\xa8", f"Bearer\t{TOKEN}",
])
def test_bad_producer_authorization_is_401(client, env, conn, header):
    headers = {} if header is None else {"Authorization": header}
    r = client.post("/api/jobs", json=BODY, headers=headers)
    assert r.status_code == 401
    assert TOKEN not in r.text
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_lowercase_scheme_and_crlf_in_token_file_accepted(client, env):
    (env["tmp"] / "producer.token").write_bytes(TOKEN.encode() + b"\r\n")
    assert client.post("/api/jobs", json=BODY, headers={"Authorization": f"bearer {TOKEN}"}).status_code == 201


@pytest.mark.parametrize("content", [b"", b"\n", b"   \r\n  ", b"abc", b"\x00" * 40 + b"\n"[:0]])
def test_empty_or_weak_token_file_fails_closed(client, env, content):
    (env["tmp"] / "producer.token").write_bytes(content)
    r = client.post("/api/jobs", json=BODY, headers={"Authorization": "Bearer " + content.decode(errors="ignore").strip()})
    assert r.status_code == 503


def test_token_file_is_a_directory_or_missing_fails_closed(client, env, monkeypatch):
    monkeypatch.setenv("COCKPIT_PRODUCER_TOKEN_FILE", str(env["tmp"]))
    assert client.post("/api/jobs", json=BODY, headers=AUTH).status_code == 503
    monkeypatch.setenv("COCKPIT_PRODUCER_TOKEN_FILE", str(env["tmp"] / "inexistente"))
    assert client.post("/api/jobs", json=BODY, headers=AUTH).status_code == 503


def test_token_compared_in_constant_time(client, env, monkeypatch):
    import hmac
    calls = []
    real = hmac.compare_digest
    monkeypatch.setattr(hmac, "compare_digest", lambda a, b: calls.append(1) or real(a, b))
    client.post("/api/jobs", json=BODY, headers={"Authorization": "Bearer errado"})
    assert calls


# ------------------------------------------------------------------ injeção de shell

@pytest.mark.parametrize("prompt", [p for p in INJECTIONS if "\x00" not in p] + ["--help", "-p evil", "\n\n; touch pwned"])
def test_prompt_is_a_single_literal_argument(client, env, conn, prompt):
    marker = env["tmp"] / "pwned"
    got = env["tmp"] / "arg3"
    _script(env["fallback"], f'printf "%s" "$3" > {got}\necho "argc=$#" > {env["tmp"] / "argc"}\n')
    p = prompt.replace("touch pwned", f"touch {marker}").replace("rm -rf /", f"touch {marker}").replace("$(id)", f"$(touch {marker})")
    jid = create(client, "run_agent", {**AGENT_PAYLOAD, "prompt": p}).json()["id"]
    approve(client, jid)
    assert runner.run_once()[0]["state"] == "done"
    assert not marker.exists()
    assert got.read_text() == p
    assert (env["tmp"] / "argc").read_text().strip() == "argc=3"


def test_nul_in_prompt_is_422(client, env):
    assert create(client, "run_agent", {**AGENT_PAYLOAD, "prompt": "a\x00b"}).status_code == 422
    assert create(client, "run_agent", {**AGENT_PAYLOAD, "prompt": "   \n "}).status_code == 422


@pytest.mark.parametrize("bad", INJECTIONS + ["../etc/passwd", "../../bin/sh", "/bin/sh", "z-cockpit/../x", "Z-COCKPIT",
                                              "z-cockpit ", " z-cockpit", "z-cockpit\n", "a" * 65, "", ".hidden", "-rf"])
@pytest.mark.parametrize("kind", ["deploy", "restart_service", "backup"])
def test_target_injection_and_traversal_is_422(client, env, conn, kind, bad):
    r = create(client, kind, {"target": bad})
    assert r.status_code == 422
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


@pytest.mark.parametrize("tid", INJECTIONS + ["../x", "backup-cockpit;id", "BACKUP-COCKPIT", "backup-cockpit\n"])
def test_template_id_injection_never_creates_or_executes(client, env, conn, tid):
    r = client.post("/api/jobs/from-template", json={"template_id": tid}, headers=HIL)
    assert r.status_code == 404
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
    assert runs_of(env) == []


def test_summary_secret_redacted_and_length_limited(client, env):
    r = create(client, "backup", summary="usar Bearer abc123 e password=hunter2")
    assert "abc123" not in r.json()["summary"] and "hunter2" not in r.json()["summary"]
    assert create(client, "backup", summary="x" * 201).status_code == 422


def test_allowlist_file_with_malicious_entries_is_filtered(client, env):
    env["targets"].write_text(json.dumps({
        "deploy": {"ok": "/bin/true", "rel": "bin/sh", "dots": "/opt/../bin/sh", "bad name": "/bin/true",
                   "num": 5, "../x": "/bin/true"},
        "restart_service": {"u": "x.service; id", "v": "--now", "w": "ok@1.service", "y": "sshd"},
        "backup": ["/bin/true"]}))
    t = jc.load_targets()
    assert t["deploy"] == {"ok": "/bin/true"}
    assert t["restart_service"] == {"w": "ok@1.service"}
    assert t["backup"] == {}


@pytest.mark.parametrize("content", ["", "{", "[]", "null", "\x00\x00", '{"deploy": "x"}'])
def test_broken_allowlist_file_means_no_targets(client, env, content):
    env["targets"].write_text(content)
    assert create(client, "deploy").status_code == 422


# ------------------------------------------------------------------ corpo malformado

@pytest.mark.parametrize("body", [
    {"kind": "backup", "payload": {"target": "z-cockpit"}, "extra": 1},
    {"kind": "backup", "payload": []}, {"kind": "backup", "payload": "z-cockpit"}, {"kind": "backup", "payload": None},
    {"kind": "backup"}, {"payload": {"target": "z-cockpit"}}, {"kind": ["backup"], "payload": {"target": "z-cockpit"}},
    {"kind": "backup", "payload": {"target": ["z-cockpit"]}}, {"kind": "backup", "payload": {"target": 7}},
    {"kind": "run_agent", "payload": {"agent": ["codex"], "tier": 1, "prompt": {"a": 1}}},
    {"kind": "run_agent", "payload": {"agent": "codex", "tier": True, "prompt": "x"}},
    {"kind": "backup", "payload": {"target": "z-cockpit"}, "summary": ["x"]},
    {"kind": "backup", "payload": {"target": "z-cockpit"}, "state": "approved"},
])
def test_wrong_shapes_and_types_are_422(client, env, conn, body):
    assert client.post("/api/jobs", json=body, headers=AUTH).status_code == 422
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


@pytest.mark.parametrize("raw", [b"", b"{", b"[1,2", b"\xff\xfe", b"null", b"\x00"])
def test_malformed_body_is_client_error_not_500(client, env, raw):
    r = client.post("/api/jobs", content=raw, headers={**AUTH, "Content-Type": "application/json"})
    assert r.status_code in (400, 422)


def test_prompt_of_1mb_is_422_without_echo(client, env, conn):
    r = create(client, "run_agent", {**AGENT_PAYLOAD, "prompt": "A" * 1_000_000})
    assert r.status_code == 422 and len(r.text) < 2000
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_body_above_limit_is_413(client, env):
    r = client.post("/api/jobs", content=b'{"kind":"backup","pad":"' + b"A" * 2_100_000 + b'"}',
                    headers={**AUTH, "Content-Type": "application/json"})
    assert r.status_code == 413


def test_project_missing_or_hostile_is_422(client, env, conn):
    for proj in ("nao-existe", "../alpha", "alpha; id", "", "a" * 81, 5):
        assert create(client, "run_agent", {**AGENT_PAYLOAD, "project": proj}).status_code == 422
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_query_params_hostile(client, env):
    assert client.get("/api/jobs?state=' OR 1=1--").status_code == 422
    assert client.get("/api/jobs?limit=-5").status_code == 200
    assert client.get("/api/jobs?limit=99999999999999999999").status_code in (200, 422)
    assert client.get("/api/jobs/abc").status_code == 422
    assert client.get("/api/jobs/-1").status_code == 404
    assert client.get("/api/agents/runs?agent=a;b").status_code == 422
    assert client.get("/api/agents/runs?agent=" + "a" * 40).status_code == 422
    assert client.get("/api/agents/runs?limit=1000").status_code == 422


def test_pending_queue_is_capped(client, env, monkeypatch):
    monkeypatch.setattr(jc, "MAX_PENDING", 3)
    assert [create(client, "backup").status_code for _ in range(4)] == [201, 201, 201, 429]


def test_kind_check_constraint_in_db(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO jobs (kind, summary, payload_json, requested_by) VALUES ('shell','x','{}','x')")


# ------------------------------------------------------------------ corrida: aprovação e execução

def _threads(fn, n):
    out, barrier = [], threading.Barrier(n)

    def work():
        barrier.wait()
        out.append(fn())

    ts = [threading.Thread(target=work) for _ in range(n)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return out


def test_concurrent_approve_exactly_one_wins(client, env, conn):
    jid = create(client, "backup").json()["id"]
    codes = sorted(_threads(lambda: client.post(f"/api/jobs/{jid}/approve", headers=HIL).status_code, 8))
    assert codes == [200] + [409] * 7
    runner.run_once()
    assert runs_of(env) == ["backup ran"]


def test_concurrent_approve_and_reject_one_decision(client, env, conn):
    jid = create(client, "backup").json()["id"]
    results = _threads(lambda: client.post(f"/api/jobs/{jid}/approve", headers=HIL).status_code, 3) + \
        _threads(lambda: client.post(f"/api/jobs/{jid}/reject", headers=HIL).status_code, 3)
    assert results.count(200) == 1
    assert state_of(conn, jid)["state"] in ("approved", "rejected")


def test_concurrent_second_step_with_same_token_one_wins(client, env, conn):
    jid = create(client, "deploy").json()["id"]
    tok = client.post(f"/api/jobs/{jid}/approve", headers=HIL).json()["confirm_token"]
    codes = _threads(lambda: client.post(f"/api/jobs/{jid}/approve", headers=HIL, json={"confirm_token": tok}).status_code, 6)
    assert codes.count(200) == 1 and all(c in (200, 403, 409) for c in codes)
    runner.run_once()
    assert runs_of(env) == ["deploy ran"]


def test_two_runners_never_run_the_same_job(client, env, conn):
    _script(env["tmp"] / "backup.sh", f'sleep 0.3\necho "backup ran" >> {env["runlog"]}\n')
    ids = [create(client, "backup").json()["id"] for _ in range(3)]
    for i in ids:
        approve(client, i, "backup")
    results = _threads(lambda: runner.run_once(max_jobs=3), 4)
    ran = [r["id"] for res in results for r in res]
    assert sorted(ran) == sorted(ids)               # cada job exatamente uma vez
    assert runs_of(env) == ["backup ran"] * 3


def test_claim_is_atomic_per_job(client, env, conn):
    jid = create(client, "backup").json()["id"]
    approve(client, jid, "backup")
    from server.db import connect
    c1, c2 = connect(), connect()
    assert runner.claim(c1)["id"] == jid
    assert runner.claim(c2) is None
    c1.close(), c2.close()


def test_running_job_is_not_picked_and_abandoned_one_fails_without_rerun(client, env, conn, monkeypatch):
    jid = create(client, "backup").json()["id"]
    approve(client, jid, "backup")
    conn.execute("UPDATE jobs SET state='running', started_at=? WHERE id=?", (iso(jc.utcnow()), jid))
    conn.commit()
    assert runner.run_once() == [] and state_of(conn, jid)["state"] == "running"
    real = jc.utcnow()
    monkeypatch.setattr(jc, "utcnow", lambda: real + timedelta(hours=3))
    assert runner.run_once() == []
    row = state_of(conn, jid)
    assert row["state"] == "failed" and "interrompido" in row["error"] and runs_of(env) == []


# ------------------------------------------------------------------ estados inválidos

def test_cannot_approve_expired_even_before_anyone_marked_it(client, env, conn, monkeypatch):
    jid = create(client, "backup").json()["id"]
    real = jc.utcnow()
    monkeypatch.setattr(jc, "utcnow", lambda: real + timedelta(hours=24, seconds=5))
    assert client.post(f"/api/jobs/{jid}/approve", headers=HIL).status_code == 409
    assert state_of(conn, jid)["state"] == "expired"
    assert runner.run_once() == [] and runs_of(env) == []


def test_expired_and_rejected_cannot_be_resurrected(client, env, conn, monkeypatch):
    a = create(client, "backup").json()["id"]
    b = create(client, "backup").json()["id"]
    client.post(f"/api/jobs/{b}/reject", headers=HIL)
    real = jc.utcnow()
    monkeypatch.setattr(jc, "utcnow", lambda: real + timedelta(hours=25))
    client.get("/api/jobs")
    monkeypatch.setattr(jc, "utcnow", lambda: real)             # relógio volta
    for jid in (a, b):
        assert client.post(f"/api/jobs/{jid}/approve", headers=HIL).status_code == 409
    assert state_of(conn, a)["state"] == "expired"


def test_clock_going_backwards_does_not_expire_or_break(client, env, conn, monkeypatch):
    real = jc.utcnow()
    monkeypatch.setattr(jc, "utcnow", lambda: real + timedelta(days=2))
    jid = create(client, "backup").json()["id"]                  # criado "no futuro"
    monkeypatch.setattr(jc, "utcnow", lambda: real)              # relógio volta 2 dias
    assert client.get(f"/api/jobs/{jid}").json()["state"] == "requested"
    approve(client, jid, "backup")
    assert runner.run_once()[0]["state"] == "done"


# ------------------------------------------------------------------ confirmação dupla

def test_confirm_token_cannot_be_reused_or_moved_to_another_job(client, env, conn):
    a = create(client, "deploy").json()["id"]
    b = create(client, "deploy").json()["id"]
    ta = client.post(f"/api/jobs/{a}/approve", headers=HIL).json()["confirm_token"]
    tb = client.post(f"/api/jobs/{b}/approve", headers=HIL).json()["confirm_token"]
    assert client.post(f"/api/jobs/{b}/approve", headers=HIL, json={"confirm_token": ta}).status_code == 403
    assert state_of(conn, b)["state"] == "requested"
    assert client.post(f"/api/jobs/{a}/approve", headers=HIL, json={"confirm_token": ta}).status_code == 200
    assert client.post(f"/api/jobs/{a}/approve", headers=HIL, json={"confirm_token": ta}).status_code == 409
    assert client.post(f"/api/jobs/{b}/approve", headers=HIL, json={"confirm_token": tb}).status_code == 200


def test_confirm_token_expires_after_5_minutes(client, env, conn, monkeypatch):
    jid = create(client, "restart_service").json()["id"]
    tok = client.post(f"/api/jobs/{jid}/approve", headers=HIL).json()["confirm_token"]
    real = jc.utcnow()
    monkeypatch.setattr(jc, "utcnow", lambda: real + timedelta(minutes=5, seconds=2))
    r = client.post(f"/api/jobs/{jid}/approve", headers=HIL, json={"confirm_token": tok})
    assert r.status_code == 403 and state_of(conn, jid)["state"] == "requested"
    approve(client, jid, "restart_service")                      # novo ciclo funciona


def test_reissued_token_invalidates_the_old_one(client, env, conn):
    jid = create(client, "deploy").json()["id"]
    t1 = client.post(f"/api/jobs/{jid}/approve", headers=HIL).json()["confirm_token"]
    t2 = client.post(f"/api/jobs/{jid}/approve", headers=HIL).json()["confirm_token"]
    assert t1 != t2
    assert client.post(f"/api/jobs/{jid}/approve", headers=HIL, json={"confirm_token": t1}).status_code == 403
    assert client.post(f"/api/jobs/{jid}/approve", headers=HIL, json={"confirm_token": t2}).status_code == 200


@pytest.mark.parametrize("token", ["", "x", "' OR 1=1--", "\x00", "A" * 43, None])
def test_garbage_confirm_tokens_never_approve(client, env, conn, token):
    jid = create(client, "deploy").json()["id"]
    client.post(f"/api/jobs/{jid}/approve", headers=HIL)
    r = client.post(f"/api/jobs/{jid}/approve", headers=HIL, json={"confirm_token": token})
    assert r.status_code in (403, 428)
    assert state_of(conn, jid)["state"] == "requested"


def test_confirm_token_wrong_type_or_huge_or_extra_field(client, env, conn):
    jid = create(client, "deploy").json()["id"]
    client.post(f"/api/jobs/{jid}/approve", headers=HIL)
    for body in ({"confirm_token": 5}, {"confirm_token": "A" * 500}, {"confirm_token": "x", "state": "approved"}, ["x"]):
        assert client.post(f"/api/jobs/{jid}/approve", headers=HIL, json=body).status_code == 422
    assert client.post(f"/api/jobs/{jid}/approve", headers=HIL, content=b"{",
                       ).status_code in (400, 422)
    assert state_of(conn, jid)["state"] == "requested"


def test_approved_deploy_is_never_reachable_without_the_second_step(client, env, conn):
    jid = create(client, "deploy").json()["id"]
    for _ in range(3):
        assert client.post(f"/api/jobs/{jid}/approve", headers=HIL).status_code == 428
    assert runner.run_once() == [] and runs_of(env) == []


def test_token_is_stored_only_as_hash_and_not_in_job_json(client, env, conn):
    jid = create(client, "deploy").json()["id"]
    tok = client.post(f"/api/jobs/{jid}/approve", headers=HIL).json()["confirm_token"]
    dump = json.dumps([dict(r) for r in conn.execute("SELECT * FROM jobs")]) + json.dumps(
        [dict(r) for r in conn.execute("SELECT * FROM events")])
    assert tok not in dump
    assert tok not in client.get(f"/api/jobs/{jid}").text and "confirm_hash" not in client.get(f"/api/jobs/{jid}").text
    assert "confirm_hash" not in client.get("/api/jobs").text


# ------------------------------------------------------------------ X-Actor

@pytest.mark.parametrize("actor", ["claude", "codex", "producer:claude", "hil2", "root", "melchior", "agente", "x"])
def test_agent_actor_cannot_approve_reject_or_confirm(client, env, conn, actor):
    jid = create(client, "deploy").json()["id"]
    tok = client.post(f"/api/jobs/{jid}/approve", headers=HIL).json()["confirm_token"]
    h = {"X-Actor": actor}
    refused = (403, 422) if ":" in actor else (403,)      # autor malformado: o stub recusa com 422
    assert client.post(f"/api/jobs/{jid}/approve", headers=h).status_code in refused
    assert client.post(f"/api/jobs/{jid}/approve", headers=h, json={"confirm_token": tok}).status_code in refused
    assert client.post(f"/api/jobs/{jid}/reject", headers=h).status_code in refused
    assert state_of(conn, jid)["state"] == "requested" and state_of(conn, jid)["confirm_hash"]


def test_producer_token_alone_does_not_approve(client, env, conn):
    jid = create(client, "backup").json()["id"]
    assert client.post(f"/api/jobs/{jid}/approve", headers={**AUTH, "X-Actor": "claude"}).status_code == 401  # token de produtor não é principal


# ------------------------------------------------------------------ falhas do runner

def test_missing_executable_fails_with_clear_message(client, env, conn):
    os.unlink(env["deploy"])
    jid = create(client, "deploy").json()["id"]
    approve(client, jid, "deploy")
    assert runner.run_once() == [{"id": jid, "state": "failed", "exit_code": 127}]
    row = state_of(conn, jid)
    assert "não encontrado" in row["error"] and str(env["deploy"]) in row["error"] and os.path.isfile(row["log_path"])
    assert conn.execute("SELECT severity FROM events WHERE body LIKE ?", (f"job #{jid} deploy failed%",)).fetchone()[0] == "warning"


def test_missing_systemctl_and_not_executable(client, env, conn):
    os.unlink(env["systemctl"])
    jid = create(client, "restart_service").json()["id"]
    approve(client, jid, "restart_service")
    assert runner.run_once()[0]["exit_code"] == 127
    env["systemctl"].write_text("#!/bin/sh\n")                  # existe mas sem permissão de execução
    env["systemctl"].chmod(0o644)
    j2 = create(client, "restart_service").json()["id"]
    approve(client, j2, "restart_service")
    r = runner.run_once()[0]
    assert r["state"] == "failed" and r["exit_code"] == 126


def test_target_removed_from_allowlist_after_approval(client, env, conn):
    jid = create(client, "deploy").json()["id"]
    approve(client, jid, "deploy")
    env["targets"].write_text("{}")
    assert runner.run_once()[0]["state"] == "failed"
    assert "allowlist" in state_of(conn, jid)["error"] and runs_of(env) == []


def test_missing_agent_fallback_records_failed_run(client, env, conn):
    os.unlink(env["fallback"])
    jid = create(client).json()["id"]
    approve(client, jid)
    assert runner.run_once()[0]["exit_code"] == 127
    run = conn.execute("SELECT * FROM agent_runs WHERE job_id=?", (jid,)).fetchone()
    assert run["status"] == "failed" and "não encontrado" in run["error"] and run["ended_at"]


def test_job_exceeding_timeout_is_killed_with_children(client, env, conn, monkeypatch):
    monkeypatch.setenv("COCKPIT_JOB_TIMEOUT_BACKUP", "0.5")
    pidfile = env["tmp"] / "child.pid"
    _script(env["tmp"] / "backup.sh", f'sleep 30 &\necho $! > {pidfile}\nwait\n')
    jid = create(client, "backup").json()["id"]
    approve(client, jid, "backup")
    t0 = time.time()
    res = runner.run_once()[0]
    assert time.time() - t0 < 10
    assert res["state"] == "failed" and res["exit_code"] == 124
    assert "timeout" in state_of(conn, jid)["error"]
    pid = int(pidfile.read_text())
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)                                         # filho morreu junto


def test_agent_timeout_records_failed_run(client, env, conn, monkeypatch):
    monkeypatch.setenv("COCKPIT_JOB_TIMEOUT_RUN_AGENT", "0.5")
    _script(env["fallback"], "echo parcial\nsleep 30\n")
    jid = create(client).json()["id"]
    approve(client, jid)
    assert runner.run_once()[0]["exit_code"] == 124
    run = conn.execute("SELECT * FROM agent_runs WHERE job_id=?", (jid,)).fetchone()
    assert run["status"] == "failed" and run["error"].startswith("timeout")


def test_gigantic_output_is_capped_in_log(client, env, conn):
    _script(env["tmp"] / "backup.sh", "head -c 20000000 /dev/zero | tr '\\0' 'A'\n")
    jid = create(client, "backup").json()["id"]
    approve(client, jid, "backup")
    assert runner.run_once()[0]["state"] == "done"
    size = os.path.getsize(state_of(conn, jid)["log_path"])
    assert size < 1_200_000
    assert "descartados" in open(state_of(conn, jid)["log_path"]).read()[-300:]


def test_secrets_in_output_are_redacted_in_log_event_and_runs(client, env, conn):
    secret_out = ('echo "Authorization: Bearer abc.def.SECRET1"\necho "password=hunter2"\n'
                  'echo "url https://user:pw@example.com/x"\necho "api_key: SK-XYZ"\nexit 2\n')
    _script(env["tmp"] / "deploy.sh", secret_out)
    j1 = create(client, "deploy").json()["id"]
    approve(client, j1, "deploy")
    _script(env["fallback"], secret_out)
    j2 = create(client).json()["id"]
    approve(client, j2)
    runner.run_once(max_jobs=2)
    blob = ""
    for jid in (j1, j2):
        row = state_of(conn, jid)
        blob += open(row["log_path"]).read() + (row["error"] or "")
    blob += " ".join(r[0] for r in conn.execute("SELECT error FROM agent_runs WHERE error IS NOT NULL"))
    blob += " ".join(r[0] for r in conn.execute("SELECT body FROM events"))
    for s in ("SECRET1", "hunter2", "user:pw", "SK-XYZ"):
        assert s not in blob
    assert "***" in blob


def test_log_symlink_is_not_followed(client, env, conn):
    victim = env["tmp"] / "victim.txt"
    victim.write_text("intacto")
    jid = create(client, "backup").json()["id"]
    approve(client, jid, "backup")
    logdir = env["tmp"] / "joblogs"
    logdir.mkdir(mode=0o700)
    os.symlink(victim, logdir / f"{jid}.log")
    assert runner.run_once()[0]["state"] == "done"              # o job termina mesmo sem log
    assert victim.read_text() == "intacto" and state_of(conn, jid)["log_path"] is None


def test_job_environment_is_minimal(client, env, conn, monkeypatch):
    monkeypatch.setenv("SEGREDO_DO_RUNNER", "zzz-nao-vazar")
    monkeypatch.setenv("COCKPIT_PRODUCER_TOKEN_FILE", str(env["tmp"] / "producer.token"))
    _script(env["tmp"] / "backup.sh", "env\n")
    jid = create(client, "backup").json()["id"]
    approve(client, jid, "backup")
    runner.run_once()
    out = open(state_of(conn, jid)["log_path"]).read()
    assert "zzz-nao-vazar" not in out and "COCKPIT_" not in out and "PATH=" in out


def test_tampered_or_garbage_payload_in_db_fails_gracefully(client, env, conn):
    rows = [("backup", "{nao-json"), ("backup", "[]"), ("deploy", '{"target": ["x"]}'),
            ("run_agent", '{"agent": "codex"}'), ("backup", '{"target": "z-cockpit; id"}')]
    for kind, payload in rows:
        conn.execute("INSERT INTO jobs (kind, summary, payload_json, state, requested_by, approved_by, approved_at) "
                     "VALUES (?, 's', ?, 'approved', 'x', 'hil', ?)", (kind, payload, iso(jc.utcnow())))
    conn.commit()
    res = runner.run_once(max_jobs=10)
    assert len(res) == 5 and all(r["state"] == "failed" for r in res)
    assert runs_of(env) == []


# ------------------------------------------------------------------ cota malformada

@pytest.mark.parametrize("output", [
    "lixo total\n", "", "\x00\x01\x02", "AGENTE | X | Y\n  codex | monthly | tokens | 5 | 10 | 50%\n",
    "  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT\n  codex | monthly | tokens | abc | 10 | 5%\n",
    "  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT\n  codex | monthly | tokens | " + "9" * 40 + " | 10 | 5%\n",
    "  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT\n  gemini | daily | tokens | 5 | 10 | 5%\n",
])
def test_malformed_agent_control_leaves_quota_null_without_crash(client, env, conn, output):
    (env["tmp"] / "out.txt").write_bytes(output.encode())
    _script(env["control"], f'cat {env["tmp"] / "out.txt"}\n')
    jid = create(client).json()["id"]
    approve(client, jid)
    assert runner.run_once()[0]["state"] == "done"
    run = conn.execute("SELECT * FROM agent_runs WHERE job_id=?", (jid,)).fetchone()
    assert run["status"] == "success" and run["quota_before"] is None and run["quota_after"] is None


def test_agent_control_missing_failing_or_hanging(client, env, conn, monkeypatch):
    os.unlink(env["control"])
    assert agent_wrapper.quota_tokens("codex") is None
    _script(env["control"], "exit 7\n")
    assert agent_wrapper.quota_tokens("codex") is None
    monkeypatch.setattr(agent_wrapper, "STATUS_TIMEOUT", 0.4)
    _script(env["control"], "sleep 30\n")
    t0 = time.time()
    assert agent_wrapper.quota_tokens("codex") is None and time.time() - t0 < 8


def test_agent_control_prefers_longest_window(env):
    _script(env["control"], 'echo "  AGENTE   | PERIODO | UNIDADE  |      USADO |     LIMITE | PCT"\n'
            'echo "  codex | daily | tokens | 1 | 10 | 1%"\necho "  codex | monthly | tokens | 7 | 100 | 7%"\n')
    assert agent_wrapper.quota_tokens("codex") == 7


# ------------------------------------------------------------------ colisão de rota

def test_runs_and_overview_are_not_captured_as_slug(client, env, conn):
    conn.execute("INSERT INTO agents (slug, name, token_hash) VALUES ('runs', 'Antigo', 'h')")   # agente legado com o slug
    conn.commit()
    assert "runs" in client.get("/api/agents/runs").json()
    assert "9router" in client.get("/api/agents/overview").json()
    assert client.get("/api/agents/runs/").status_code in (200, 404, 307)
    assert client.get("/api/agents/nao-existe").status_code == 404
    conn.execute("DELETE FROM agents WHERE slug = 'runs'")     # sem agente legado, escrita nessas rotas não existe
    conn.commit()
    for path in ("/api/agents/runs", "/api/agents/overview"):
        assert client.patch(path, json={"name": "xx"}).status_code in (404, 405)
        assert client.delete(path).status_code in (404, 405)


def test_overview_survives_empty_and_hostile_data(client, env, conn):
    conn.execute("INSERT INTO agent_runs (agent, status, started_at, error) VALUES ('x','failed','lixo','<script>')")
    conn.execute("INSERT INTO quotas (provider, window, ts, used, lim) VALUES ('p','daily','t',NULL,NULL)")
    conn.commit()
    assert client.get("/api/agents/overview").status_code == 200


def test_terminal_states_cannot_be_reopened_in_db(client, env, conn):
    jid = create(client, "backup").json()["id"]
    client.post(f"/api/jobs/{jid}/reject", headers=HIL)
    for new in ("approved", "requested", "running"):
        with pytest.raises(sqlite3.DatabaseError, match="estado final"):
            conn.execute("UPDATE jobs SET state = ? WHERE id = ?", (new, jid))


def test_process_killed_by_signal_is_failed_not_success(client, env, conn):
    _script(env["tmp"] / "backup.sh", "kill -9 $$\n")
    jid = create(client, "backup").json()["id"]
    approve(client, jid, "backup")
    res = runner.run_once()[0]
    assert res["state"] == "failed" and res["exit_code"] == -9
