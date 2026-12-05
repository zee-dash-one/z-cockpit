"""Red team (fase 3 do zvault): o cockpit nunca guarda nem vaza valor, só o Hil local revela dev/homol,
prod nunca sai pelo navegador, não existe rotação no cockpit e o token do consumidor fica fora de banco e log."""

from __future__ import annotations

import base64
import logging
import os
import shutil
import subprocess
import time
from datetime import timedelta
from pathlib import Path

import pytest

from server import derive
from server.auth import cli as auth_cli
from tests.authkit import (ALL, ORIGIN, add_agent, add_user, bearer, cookie_header, local_mode,  # noqa: F401
                           session_headers)
from tests.vaultkit import (SENSITIVE, SYNTH_TOKEN, SYNTH_VALUES, assert_no_secret, broker, collect, entry,  # noqa: F401
                            sockdir, token_file, ts)

ZVAULT_REPO = Path(__file__).resolve().parents[3] / "z-vault"


def _now():
    return derive._utcnow()


def seed(b, now):
    b.entries = [entry("alpha", env, "API_KEY", updated=ts(now - timedelta(days=3))) for env in ("dev", "homol", "prod")]
    b.values = dict(SYNTH_VALUES)


def sid(conn, env):
    return conn.execute("SELECT id FROM secrets WHERE env = ? AND key = 'API_KEY'", (env,)).fetchone()["id"]


def dump(conn) -> str:
    return "\n".join(conn.iterdump())


# ---------------------------------------------------------------- quem pode revelar

def test_stub_mode_never_reveals_even_as_hil(client, conn, token_file, broker):
    now = _now()
    seed(broker, now)
    collect(conn, now)
    r = client.post(f"/api/projects/alpha/secrets/{sid(conn, 'dev')}/reveal", headers={"X-Actor": "hil"})
    assert r.status_code == 403 and "stub" in r.json()["detail"]
    assert broker.gets() == 0
    assert [tuple(a) for a in conn.execute("SELECT actor, result FROM secret_access")] == [("human:hil", "denied")]


def test_agent_token_never_reveals(client, conn, token_file, broker, local_mode):
    now = _now()
    seed(broker, now)
    collect(conn, now)
    tok = add_agent(conn, "claude", [("projetos", None, ALL), ("servidor", None, ALL)])
    r = client.post(f"/api/projects/alpha/secrets/{sid(conn, 'dev')}/reveal", headers=bearer(tok))
    assert r.status_code == 403 and broker.gets() == 0


def test_other_human_never_reveals(client, conn, token_file, broker, local_mode):
    add_user(conn, "malice")
    now = _now()
    seed(broker, now)
    collect(conn, now)
    r = client.post(f"/api/projects/alpha/secrets/{sid(conn, 'dev')}/reveal", headers=session_headers(client, "malice"))
    assert r.status_code == 403 and broker.gets() == 0


def test_loaned_session_never_reveals(client, conn, token_file, broker, local_mode, tmp_path):
    add_user(conn)
    now = _now()
    seed(broker, now)
    collect(conn, now)
    out = tmp_path / "loan"
    auth_cli.grant_session(conn, "hil", "correct horse battery", 3, str(out))
    token = out.read_text().strip()
    r = client.post(f"/api/projects/alpha/secrets/{sid(conn, 'dev')}/reveal", headers={**cookie_header(token), **ORIGIN})
    assert r.status_code == 403 and "emprestada" in r.json()["detail"]
    assert broker.gets() == 0


def test_reveal_without_same_origin_is_refused(client, conn, token_file, broker, local_mode):
    add_user(conn)
    now = _now()
    seed(broker, now)
    collect(conn, now)
    hdr = session_headers(client)
    hdr = {k: v for k, v in hdr.items() if k != "Origin"}
    r = client.post(f"/api/projects/alpha/secrets/{sid(conn, 'dev')}/reveal", headers={**hdr, "Origin": "https://evil.example"})
    assert r.status_code == 403 and broker.gets() == 0


def test_reveal_is_post_only(client, conn, token_file, broker, local_mode):
    now = _now()
    seed(broker, now)
    collect(conn, now)
    for m in ("get", "put", "patch", "delete"):
        assert getattr(client, m)(f"/api/projects/alpha/secrets/{sid(conn, 'dev')}/reveal").status_code == 405


@pytest.mark.parametrize("confirm", [None, "API_KEY"])
def test_prod_is_403_for_everyone_and_never_reaches_broker(client, conn, token_file, broker, local_mode, confirm):
    add_user(conn)
    now = _now()
    seed(broker, now)
    collect(conn, now)
    body = {"confirm": confirm} if confirm else None
    r = client.post(f"/api/projects/alpha/secrets/{sid(conn, 'prod')}/reveal", json=body, headers=session_headers(client))
    assert r.status_code == 403 and "zvault get alpha prod API_KEY" in r.json()["detail"]
    assert broker.gets() == 0


def test_secret_of_other_project_is_404(client, conn, token_file, broker, local_mode):
    add_user(conn)
    now = _now()
    seed(broker, now)
    collect(conn, now)
    r = client.post(f"/api/projects/beta/secrets/{sid(conn, 'dev')}/reveal", headers=session_headers(client))
    assert r.status_code == 404 and broker.gets() == 0


def test_reveal_extra_body_fields_refused(client, conn, token_file, broker, local_mode):
    add_user(conn)
    now = _now()
    seed(broker, now)
    collect(conn, now)
    r = client.post(f"/api/projects/alpha/secrets/{sid(conn, 'dev')}/reveal", json={"value": "x", "rotate": True},
                    headers=session_headers(client))
    assert r.status_code == 422 and broker.gets() == 0


# ---------------------------------------------------------------- nada de rotação ou escrita no cockpit

def test_no_rotation_or_write_route_for_secrets():
    from server.app import app

    for route in app.routes:
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", set()) or set()
        assert "rotat" not in path.lower()
        if "secret" in path or "vault" in path or "cofre" in path:
            write = methods & {"POST", "PUT", "PATCH", "DELETE"}
            assert not write or path.endswith("/reveal"), (path, methods)


def test_job_kinds_unchanged():
    from server.job_templates import TEMPLATES  # noqa: F401  (só garante que nada novo foi registrado)
    from server.jobs_core import KINDS

    # docs_write (gestão dos docs, 06/12/2026) é o quinto tipo: grava só em `.docs/`, nunca abre o cofre e não tem
    # modelo fixo (nasce só de POST /api/knowledge/changes).
    assert set(KINDS) == {"run_agent", "deploy", "restart_service", "backup", "docs_write", "script"}   # script: rotinas no lugar do cron
    assert all(t.kind != "docs_write" for t in TEMPLATES)


def test_ui_has_no_rotation_control():
    web = Path(__file__).resolve().parents[2] / "web" / "app"
    import re

    pat = re.compile(r"(secret|vault|cofre)[^\n]*/rotat", re.IGNORECASE)
    for f in [*web.glob("views/*.js"), *web.glob("lib/*.js")]:
        assert not pat.search(f.read_text(encoding="utf-8")), f.name
    sv = (web / "lib" / "secrets-view.js").read_text(encoding="utf-8")
    assert "/rotate" not in sv and "Rotacionar" not in sv and "rotate(" not in sv


# ---------------------------------------------------------------- vazamento

def test_nothing_secret_in_db_logs_or_responses(client, conn, token_file, broker, local_mode, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    add_user(conn)
    now = _now()
    seed(broker, now)
    collect(conn, now)
    hdr = session_headers(client)
    r1 = client.post(f"/api/projects/alpha/secrets/{sid(conn, 'dev')}/reveal", headers=hdr)
    assert r1.status_code == 200
    r2 = client.post(f"/api/projects/alpha/secrets/{sid(conn, 'homol')}/reveal", json={"confirm": "API_KEY"}, headers=hdr)
    assert r2.status_code == 200
    for path in ("/api/projects/alpha/secrets", "/api/infra", "/api/infra/summary", "/api/today", "/api/projects",
                 "/api/collect/status"):
        assert_no_secret(client.get(path, headers=hdr).text)
    assert_no_secret(dump(conn))
    out, err = capfd.readouterr()
    assert_no_secret(out + err + caplog.text)


def test_broker_sending_extra_fields_is_not_stored(client, conn, token_file, broker):
    now = _now()
    seed(broker, now)
    for e in broker.entries:
        e["value"] = SYNTH_VALUES[("alpha", e["env"], "API_KEY")]
        e["nonce"] = "00ff"
    collect(conn, now)
    assert conn.execute("SELECT COUNT(*) FROM secrets WHERE present = 1").fetchone()[0] == 3
    assert_no_secret(dump(conn))


def test_malformed_entries_are_skipped(client, conn, token_file, broker):
    now = _now()
    seed(broker, now)
    broker.entries += [entry("alpha", "staging", "X", updated=ts(now)), entry("alpha", "dev", "bad key", updated=ts(now)),
                       entry("Alpha", "dev", "API_KEY", updated=ts(now)), {"namespace": "alpha"}]
    res = collect(conn, now)
    assert res.ok and res.warnings
    assert conn.execute("SELECT COUNT(*) FROM secrets").fetchone()[0] == 3


def test_listing_changed_midway_marks_nothing_absent(client, conn, token_file, broker):
    now = _now()
    seed(broker, now)
    collect(conn, now)
    broker.mutate_total = True
    broker.entries = broker.entries[:1]  + [entry("alpha", "dev", f"K{i}", updated=ts(now)) for i in range(4)]
    res = collect(conn, now)
    assert not res.ok
    assert conn.execute("SELECT COUNT(*) FROM secrets WHERE present = 0").fetchone()[0] == 0


def test_slug_that_is_not_a_namespace_is_skipped(client, conn, token_file, broker):
    conn.execute("INSERT INTO projects (slug, name, stage) VALUES ('my.proj', 'Dot', 'ideia')")
    conn.commit()
    now = _now()
    seed(broker, now)
    res = collect(conn, now)
    assert res.ok and res.detail["skipped_projects"] == 1


# ---------------------------------------------------------------- token e socket

@pytest.mark.parametrize("case", ["missing", "group_readable", "symlink", "short", "not_b64", "huge"])
def test_bad_token_file_fails_closed_without_leaking(client, conn, broker, tmp_path, monkeypatch, case):
    d = tmp_path / "t"
    d.mkdir(mode=0o700)
    p = d / "tok"
    good = base64.b64encode(SYNTH_TOKEN) + b"\n"
    if case == "group_readable":
        p.write_bytes(good)
        os.chmod(p, 0o440)
    elif case == "symlink":
        real = d / "real"
        real.write_bytes(good)
        os.chmod(real, 0o400)
        p.symlink_to(real)
    elif case == "short":
        p.write_bytes(base64.b64encode(b"x" * 16))
        os.chmod(p, 0o400)
    elif case == "not_b64":
        p.write_bytes(b"!!!not-base64!!!")
        os.chmod(p, 0o400)
    elif case == "huge":
        p.write_bytes(good * 20)
        os.chmod(p, 0o400)
    monkeypatch.setenv("COCKPIT_ZVAULT_TOKEN_FILE", str(p))
    seed(broker, _now())
    res = collect(conn, _now())
    assert not res.ok and "consumer_token" in res.error
    assert broker.connections == 0, "token inválido: nada vai para o broker"
    row = conn.execute("SELECT error, detail FROM collector_runs WHERE collector = 'vault'").fetchone()
    assert_no_secret(str(tuple(row)))
    items = {i["id"]: i for i in client.get("/api/infra/summary").json()["items"]}
    assert items["cofre"]["state"] == "failed" and items["cofre"]["level"] != "green"


def test_symlinked_socket_gets_nothing(client, conn, token_file, broker, sockdir, monkeypatch):
    link = os.path.join(sockdir, "link.sock")
    os.symlink(broker.path, link)
    monkeypatch.setenv("COCKPIT_ZVAULT_SOCKET", link)
    res = collect(conn, _now())
    assert not res.ok and "inseguro" in res.error
    assert broker.connections == 0


def test_socket_in_group_writable_dir_gets_nothing(client, conn, token_file, tmp_path, monkeypatch):
    import tempfile

    from tests.vaultkit import FakeBroker

    d = tempfile.mkdtemp(prefix="zcw-", dir="/tmp")
    try:
        os.chmod(d, 0o770)
        fb = FakeBroker(os.path.join(d, "b.sock"))
        monkeypatch.setenv("COCKPIT_ZVAULT_SOCKET", fb.path)
        res = collect(conn, _now())
        fb.close()
        assert not res.ok and fb.connections == 0
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_missing_socket_is_failure_not_green(client, conn, token_file):
    res = collect(conn, _now())
    assert not res.ok and "socket ausente" in res.error
    cofre = client.get("/api/infra").json()["cofre"]
    assert cofre["state"] == "failed" and cofre["level"] != "green"


def test_token_never_in_env_or_db(client, conn, token_file, broker):
    seed(broker, _now())
    collect(conn, _now())
    assert_no_secret(dump(conn))
    for v in os.environ.values():
        assert base64.b64encode(SYNTH_TOKEN).decode() not in v


# ---------------------------------------------------------------- broker real (zvault) em diretório temporário

def _has_real_zvault() -> bool:
    if not (ZVAULT_REPO / "zvault" / "broker.py").exists() or not os.path.exists("/usr/bin/python3"):
        return False
    r = subprocess.run(["/usr/bin/python3", "-c", "import cryptography"], capture_output=True)
    return r.returncode == 0


@pytest.mark.skipif(not _has_real_zvault(), reason="z-vault ou python3-cryptography indisponível")
def test_real_broker_end_to_end(client, conn, local_mode, sockdir, tmp_path, monkeypatch):
    work = tmp_path / "zv"
    work.mkdir(mode=0o700)
    tokdir = tmp_path / "tokdir"
    tokdir.mkdir(mode=0o700)
    tok, ready, sock = tokdir / "consumer.token", tmp_path / "ready", os.path.join(sockdir, "broker.sock")
    helper = Path(__file__).resolve().parents[1] / "zvault_real_broker.py"
    proc = subprocess.Popen(["/usr/bin/python3", str(helper), str(ZVAULT_REPO), str(work), sock, str(tok), str(ready)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for _ in range(200):
            if ready.exists() or proc.poll() is not None:
                break
            time.sleep(0.05)
        assert ready.exists() and ready.read_text() == "ok", "broker real não subiu"
        monkeypatch.setenv("COCKPIT_ZVAULT_TOKEN_FILE", str(tok))
        monkeypatch.setenv("COCKPIT_ZVAULT_SOCKET", sock)
        res = collect(conn, _now())
        assert res.ok and res.detail["vault"] == "open" and res.items == 3, (res.error, res.detail)
        add_user(conn)
        hdr = session_headers(client)
        r = client.post(f"/api/projects/alpha/secrets/{sid(conn, 'dev')}/reveal", headers=hdr)
        assert r.status_code == 200 and r.json()["value"] == SYNTH_VALUES[("alpha", "dev", "API_KEY")]
        r = client.post(f"/api/projects/alpha/secrets/{sid(conn, 'prod')}/reveal", headers=hdr)
        assert r.status_code == 403
        # depois do get, o próximo meta traz o último uso
        collect(conn, _now())
        assert conn.execute("SELECT last_used_at FROM secrets WHERE env = 'dev'").fetchone()[0] is not None
        assert_no_secret(dump(conn))
    finally:
        proc.terminate()
        try:
            out, err = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
    assert_no_secret((out + err).decode("utf-8", "replace"))
