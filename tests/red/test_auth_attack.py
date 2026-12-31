"""Ataques à autenticação e à aplicação das concessões."""

from __future__ import annotations

import json
import logging

import pytest
from fastapi.testclient import TestClient

from server.auth import passwords
from server.auth.local import sha256_hex
from tests.authkit import (ALL, ORIGIN, PASSWORD, add_agent, add_user, bearer, cookie_header, cookie_of, do_login,
                           fake_clock, local_mode, session_headers)  # noqa: F401

TASK = {"scope": "projeto", "project": "alpha", "title": "Tarefa de ataque"}
SYSTEM_TASK = {"scope": "servidor", "title": "Tarefa do host"}


@pytest.fixture
def hil(client, conn, local_mode):
    add_user(conn, "hil")
    return session_headers(client)


def make_job(conn):
    # Data relativa a agora: um job 'requested' expira em 24 h, então data fixa quebra o teste com o tempo.
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute("INSERT INTO jobs (kind, summary, payload_json, state, requested_by, requested_at) "
                 "VALUES ('backup', 's', '{\"target\": \"z-cockpit\"}', 'requested', 'x', ?)", (now,))
    conn.commit()
    return conn.execute("SELECT MAX(id) FROM jobs").fetchone()[0]


# ------------------------------------------------------------------ o ataque de hoje

@pytest.mark.parametrize("method,path,body", [
    ("post", "/api/tasks", TASK),
    ("patch", "/api/projects/alpha", {"next_action": "x"}),
    ("put", "/api/settings/today_layout", {"layout": "list"}),
    ("post", "/api/agents", {"slug": "evil", "name": "Evil"}),
    ("post", "/api/sync", {}),
    ("post", "/api/events", {"kind": "note", "body": "x"}),
])
def test_local_mode_x_actor_hil_without_session_is_401(client, conn, local_mode, method, path, body):
    r = getattr(client, method)(path, json=body, headers={"X-Actor": "hil", **ORIGIN})
    assert r.status_code == 401


def test_local_mode_cannot_approve_job_with_x_actor_hil(client, conn, local_mode):
    jid = make_job(conn)
    for action in ("approve", "reject"):
        assert client.post(f"/api/jobs/{jid}/{action}", headers={"X-Actor": "hil", **ORIGIN}).status_code == 401
    assert conn.execute("SELECT state FROM jobs WHERE id = ?", (jid,)).fetchone()[0] == "requested"


def test_stub_without_ack_refuses_to_start(monkeypatch):
    from server.app import app

    monkeypatch.setenv("COCKPIT_AUTH_MODE", "stub")
    monkeypatch.delenv("COCKPIT_AUTH_STUB_ACK", raising=False)
    with pytest.raises(RuntimeError, match="STUB_ACK"):
        with TestClient(app):
            pass
    monkeypatch.setenv("COCKPIT_AUTH_STUB_ACK", "yes")
    with pytest.raises(RuntimeError):
        with TestClient(app):
            pass


@pytest.mark.parametrize("mode", ["nope", "oidc", "STUB2"])
def test_invalid_or_unimplemented_mode_refuses_to_start(monkeypatch, mode):
    from server.app import app

    monkeypatch.setenv("COCKPIT_AUTH_MODE", mode)
    with pytest.raises((RuntimeError, NotImplementedError)):
        with TestClient(app):
            pass


def test_invalid_reads_setting_refuses_to_start(monkeypatch):
    from server.app import app

    monkeypatch.setenv("COCKPIT_AUTH_READS", "maybe")
    with pytest.raises(RuntimeError):
        with TestClient(app):
            pass


def test_default_mode_is_local_not_stub(client, monkeypatch):
    monkeypatch.delenv("COCKPIT_AUTH_MODE", raising=False)
    assert client.post("/api/tasks", json=TASK, headers={"X-Actor": "hil"}).status_code == 401


# ------------------------------------------------------------------ tokens de agente

def test_revoked_agent_token_is_refused(client, conn):
    token = add_agent(conn, "codex", [("projetos", None, ALL)])
    conn.execute("UPDATE agents SET revoked_at = '2026-12-03T00:00:00Z'")
    conn.commit()
    assert client.post("/api/tasks", json=TASK, headers=bearer(token)).status_code == 401


def test_tampered_and_invented_tokens_are_refused(client, conn):
    token = add_agent(conn, "codex", [("projetos", None, ALL)])
    flipped = token[:-1] + ("A" if token[-1] != "A" else "B")
    for bad in (flipped, token + "x", token[:-1], "zc_" + "A" * 43, token.replace("zc_", "ZC_"), token[3:]):
        assert client.post("/api/tasks", json=TASK, headers=bearer(bad)).status_code == 401, bad


def test_other_agents_token_cannot_borrow_identity_or_rights(client, conn):
    a = add_agent(conn, "codex", [("projetos", None, ALL)])
    add_agent(conn, "gemini", [])
    assert client.post("/api/tasks", json=TASK, headers={**bearer(a), "X-Actor": "gemini"}).status_code == 403
    b_token = add_agent(conn, "opencode", [])
    r = client.post("/api/tasks", json=TASK | {"title": "sem concessão"}, headers=bearer(b_token))
    assert r.json()["status"] == "proposta"            # não herdou as ações do codex


@pytest.mark.parametrize("header", ["Bearer", "Bearer ", "Bearer  ", "bearer", "Bearer zc_", "Bearer x y"])
def test_bearer_without_valid_token_is_401(client, conn, header):
    add_agent(conn, "codex", [("projetos", None, ALL)])
    assert client.post("/api/tasks", json=TASK, headers={"Authorization": header}).status_code == 401


def test_token_with_space_or_nul_is_refused(client, conn):
    from fastapi import HTTPException

    from server.auth.agent import authenticate_agent_token

    token = add_agent(conn, "codex", [("projetos", None, ALL)])
    assert client.post("/api/tasks", json=TASK, headers=bearer(token + " extra")).status_code == 401
    assert client.post("/api/tasks", json=TASK, headers=bearer(" " + token)).status_code == 401
    for bad in (token + "\x00", "\x00" + token, token + "\x00junk", token[:10] + "\x00" + token[10:]):
        with pytest.raises(HTTPException) as exc:
            authenticate_agent_token(conn, bad)
        assert exc.value.status_code == 401
    try:
        r = client.post("/api/tasks", json=TASK, headers={"Authorization": f"Bearer {token}\x00"})
        assert r.status_code == 401
    except Exception as exc:          # o próprio cliente/protocolo recusa NUL no cabeçalho
        assert "illegal" in str(exc).lower() or "invalid" in str(exc).lower() or "nul" in str(exc).lower()


def test_agent_with_other_x_actor_is_403_even_hil(client, conn):
    token = add_agent(conn, "codex", [("projetos", None, ALL)])
    for who in ("hil", "claude", "CODEX2", "x y"):
        assert client.post("/api/tasks", json=TASK, headers={**bearer(token), "X-Actor": who}).status_code == 403
    assert client.post("/api/tasks", json=TASK, headers={**bearer(token), "X-Actor": "Codex"}).status_code == 201


def test_bad_bearer_never_falls_back_to_a_valid_cookie(client, conn, hil):
    r = client.post("/api/tasks", json=TASK, headers={**hil, "Authorization": "Bearer zc_" + "A" * 43})
    assert r.status_code == 401


def test_producer_token_is_not_a_principal(client, conn, tmp_path, monkeypatch):
    (tmp_path / "p.token").write_text("p" * 40 + "\n")
    monkeypatch.setenv("COCKPIT_PRODUCER_TOKEN_FILE", str(tmp_path / "p.token"))
    assert client.post("/api/tasks", json=TASK, headers=bearer("p" * 40)).status_code == 401


def test_agent_cannot_register_the_reserved_slug_hil(client, hil):
    assert client.post("/api/agents", json={"slug": "hil", "name": "Hil falso"}, headers=hil).status_code == 422


# ------------------------------------------------------------------ agente tentando o que é só do humano

def test_agent_cannot_do_owner_only_actions(client, conn):
    token = add_agent(conn, "codex", [("projetos", None, ALL), ("servidor", None, ALL)])
    other = add_agent(conn, "gemini", [("projetos", None, ALL)])
    h = bearer(token)
    jid = make_job(conn)
    tid = client.post("/api/tasks", json=TASK | {"status": "proposta"}, headers=bearer(other)).json()["id"]
    assert client.post(f"/api/jobs/{jid}/approve", headers=h).status_code == 403
    assert client.post(f"/api/jobs/{jid}/reject", headers=h).status_code == 403
    assert client.post("/api/grants", json={"agent": "codex", "scope": "servidor", "actions": ALL}, headers=h).status_code == 403
    assert client.post("/api/agents", json={"slug": "novo", "name": "Novo"}, headers=h).status_code == 403
    assert client.delete("/api/agents/gemini", headers=h).status_code == 403
    assert client.post("/api/agents/gemini/token", headers=h).status_code == 403
    assert client.patch("/api/agents/gemini", json={"name": "Dono"}, headers=h).status_code == 403
    assert client.patch("/api/grants/1", json={"actions": ALL}, headers=h).status_code == 403
    assert client.delete("/api/grants/1", headers=h).status_code == 403
    assert client.put("/api/settings/today_layout", json={"layout": "list"}, headers=h).status_code == 403
    assert conn.execute("SELECT state FROM jobs WHERE id = ?", (jid,)).fetchone()[0] == "requested"
    assert conn.execute("SELECT status FROM tasks WHERE id = ?", (tid,)).fetchone()[0] == "proposta"
    assert conn.execute("SELECT revoked_at FROM agents WHERE slug = 'gemini'").fetchone()[0] is None


def test_agent_can_change_proposal_status_with_task_grant(client, conn):
    token = add_agent(conn, "codex", [("projetos", None, ALL)])
    url = "/api/tasks"
    h = bearer(token)
    for status in ("aberta", "em_andamento", "feita", "descartada"):
        tid = client.post(url, json=TASK | {"status": "proposta"}, headers=h).json()["id"]
        assert client.patch(f"{url}/{tid}", json={"status": status}, headers=h).json()["status"] == status
    tid = client.post(url, json=TASK | {"status": "proposta"}, headers=h).json()["id"]
    assert client.post(f"{url}/{tid}/approve", headers=h).json()["status"] == "aberta"


def test_agent_without_edit_grant_cannot_open_proposal(client, conn):
    token = add_agent(conn, "codex", [("projetos", None, ["criar"])])
    h = bearer(token)
    tid = client.post("/api/tasks", json=TASK | {"status": "proposta"}, headers=h).json()["id"]
    assert client.patch(f"/api/tasks/{tid}", json={"status": "aberta"}, headers=h).status_code == 403
    assert client.post(f"/api/tasks/{tid}/approve", headers=h).status_code == 403
    assert conn.execute("SELECT status FROM tasks WHERE id = ?", (tid,)).fetchone()[0] == "proposta"


def test_human_non_owner_has_no_owner_powers(client, conn, local_mode):
    add_user(conn, "bob")
    h = session_headers(client, "bob")
    jid = make_job(conn)
    assert client.post(f"/api/jobs/{jid}/approve", headers=h).status_code == 403
    assert client.post("/api/tasks", json=TASK, headers=h).status_code == 403
    assert client.post("/api/grants", json={"agent": "x", "actions": ALL}, headers=h).status_code == 403
    assert client.post("/api/sync", json={}, headers=h).status_code == 202       # autenticado basta


def test_owner_can_do_everything_with_session(client, conn, hil):
    jid = make_job(conn)
    assert client.post("/api/tasks", json=TASK, headers=hil).status_code == 201
    assert client.post(f"/api/jobs/{jid}/reject", headers=hil).status_code == 200
    assert client.put("/api/settings/today_layout", json={"layout": "list"}, headers=hil).status_code == 200


# ------------------------------------------------------------------ escopo de projeto e revogação

def test_grant_for_project_a_cannot_write_project_b(client, conn):
    token = add_agent(conn, "codex", [("projetos", "alpha", ALL)])
    h = bearer(token)
    assert client.post("/api/tasks", json=TASK, headers=h).json()["status"] == "aberta"
    b = client.post("/api/tasks", json=TASK | {"project": "beta"}, headers=h)
    assert b.status_code == 201 and b.json()["status"] == "proposta"             # B: só propõe
    tid = b.json()["id"]
    assert client.patch(f"/api/tasks/{tid}", json={"title": "Alterada em B"}, headers=h).status_code == 403
    assert client.patch(f"/api/tasks/{tid}", json={"status": "descartada"}, headers=h).status_code == 403
    assert client.patch("/api/projects/beta", json={"next_action": "x"}, headers=h).status_code == 403
    assert client.post("/api/projects/beta/changes", headers=h, json={
        "env": "repo", "kind": "merge", "what_changed": "abc"}).status_code == 403
    assert client.post("/api/events", json={"kind": "note", "body": "x"}, headers=h).status_code == 403   # servidor
    assert client.post("/api/tasks", json=SYSTEM_TASK, headers=h).json()["status"] == "proposta"


def test_agent_without_any_grant_is_refused_everywhere_but_proposals(client, conn):
    h = bearer(add_agent(conn, "codex", []))
    assert client.patch("/api/projects/alpha", json={"next_action": "x"}, headers=h).status_code == 403
    assert client.post("/api/events", json={"kind": "note", "body": "x"}, headers=h).status_code == 403
    assert client.post("/api/tasks", json=TASK, headers=h).json()["status"] == "proposta"


def test_grant_revoked_midway_is_refused_on_next_request(client, conn, hil):
    created = client.post("/api/agents", json={"slug": "gemini", "name": "Gemini"}, headers=hil).json()
    h = bearer(created["token"])
    assert client.post("/api/tasks", json=TASK, headers=h).json()["status"] == "aberta"
    for g in created["agent"]["grants"]:
        assert client.delete(f"/api/grants/{g['id']}", headers=hil).status_code == 200
    assert client.post("/api/tasks", json=TASK | {"title": "Depois da revogação"}, headers=h).json()["status"] == "proposta"
    assert client.patch("/api/projects/alpha", json={"next_action": "x"}, headers=h).status_code == 403


def test_agent_revoked_midway_is_refused_on_next_request(client, conn, hil):
    created = client.post("/api/agents", json={"slug": "gemini", "name": "Gemini"}, headers=hil).json()
    h = bearer(created["token"])
    assert client.post("/api/tasks", json=TASK, headers=h).status_code == 201
    assert client.delete("/api/agents/gemini", headers=hil).status_code == 200
    assert client.post("/api/tasks", json=TASK, headers=h).status_code == 401


def test_rotated_token_invalidates_the_old_one(client, conn, hil):
    created = client.post("/api/agents", json={"slug": "gemini", "name": "Gemini"}, headers=hil).json()
    new = client.post("/api/agents/gemini/token", headers=hil).json()["token"]
    assert client.post("/api/tasks", json=TASK, headers=bearer(created["token"])).status_code == 401
    assert client.post("/api/tasks", json=TASK, headers=bearer(new)).status_code == 201


def test_grant_actions_are_not_widened_by_other_projects_grants(client, conn):
    token = add_agent(conn, "codex", [("projetos", "alpha", ["editar"]), ("projetos", "beta", ["criar"])])
    h = bearer(token)
    assert client.patch("/api/projects/alpha", json={"next_action": "x"}, headers=h).status_code == 200
    assert client.patch("/api/projects/beta", json={"next_action": "x"}, headers=h).status_code == 403


# ------------------------------------------------------------------ CSRF (escrita com cookie)

def test_cookie_write_without_origin_or_referer_is_refused(client, conn, hil):
    cookie_only = {k: v for k, v in hil.items() if k == "Cookie"}
    assert client.post("/api/tasks", json=TASK, headers=cookie_only).status_code == 403
    assert client.post("/api/tasks", json=TASK, headers=hil).status_code == 201


@pytest.mark.parametrize("origin", ["http://evil.example", "null", "NULL", "http://testserver.evil.example",
                                    "http://testserver:9999", "https://testserver:444", "ftp://testserver",
                                    "http://user@evil.example", "javascript:alert(1)", "", "http://"])
def test_cookie_write_with_foreign_or_null_origin_is_refused(client, conn, hil, origin):
    h = {**hil, "Origin": origin}
    assert client.post("/api/tasks", json=TASK, headers=h).status_code == 403


def test_origin_wins_over_a_good_referer(client, conn, hil):
    h = {**hil, "Origin": "http://evil.example", "Referer": "http://testserver/cockpit/"}
    assert client.post("/api/tasks", json=TASK, headers=h).status_code == 403


def test_referer_is_used_only_when_origin_is_absent(client, conn, hil):
    base = {"Cookie": hil["Cookie"]}
    assert client.post("/api/tasks", json=TASK, headers={**base, "Referer": "http://testserver/cockpit/"}).status_code == 201
    assert client.post("/api/tasks", json=TASK, headers={**base, "Referer": "http://evil.example/x"}).status_code == 403


def test_forwarded_host_is_honored_and_cannot_be_abused(client, conn, hil):
    proxied = {**hil, "Origin": "https://cockpit.lan", "X-Forwarded-Host": "cockpit.lan"}
    assert client.post("/api/tasks", json=TASK, headers=proxied).status_code == 201
    other = {**hil, "Origin": "https://evil.example", "X-Forwarded-Host": "cockpit.lan"}
    assert client.post("/api/tasks", json=TASK, headers=other).status_code == 403


def test_login_and_logout_also_check_origin(client, conn, local_mode):
    add_user(conn)
    assert do_login(client, headers={"Origin": "http://evil.example"}).status_code == 403
    assert do_login(client, headers={}).status_code == 403
    assert client.post("/api/auth/logout", headers={"Origin": "http://evil.example"}).status_code == 403


def test_bearer_requests_do_not_need_origin(client, conn):
    token = add_agent(conn, "codex", [("projetos", None, ALL)])
    assert client.post("/api/tasks", json=TASK, headers=bearer(token)).status_code == 201


# ------------------------------------------------------------------ sessões

def test_revoked_session_cookie_is_refused(client, conn, hil):
    conn.execute("UPDATE sessions SET revoked_at = '2026-12-03T00:00:00Z'")
    conn.commit()
    assert client.post("/api/tasks", json=TASK, headers=hil).status_code == 401


def test_expired_session_cookie_is_refused(client, conn, local_mode, fake_clock):
    add_user(conn)
    h = session_headers(client)
    fake_clock.advance(hours=12, minutes=1)
    assert client.post("/api/tasks", json=TASK, headers=h).status_code == 401


def test_invented_session_id_is_refused_and_never_adopted(client, conn, local_mode):
    add_user(conn)
    fixated = "A" * 43
    h = {**cookie_header(fixated), **ORIGIN}
    assert client.get("/api/auth/me", headers=h).status_code == 401
    r = client.post("/api/auth/login", json={"username": "hil", "password": PASSWORD}, headers=h)
    assert r.status_code == 200 and cookie_of(r) not in (None, fixated)
    assert conn.execute("SELECT COUNT(*) FROM sessions WHERE id_hash = ?", (sha256_hex(fixated),)).fetchone()[0] == 0
    assert client.get("/api/auth/me", headers=cookie_header(fixated)).status_code == 401


def test_login_revokes_the_session_it_replaces(client, conn, local_mode):
    add_user(conn)
    old = session_headers(client)
    r = client.post("/api/auth/login", json={"username": "hil", "password": PASSWORD}, headers=old)
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=old).status_code == 401


@pytest.mark.parametrize("cookie", ["", "zc_session=", "zc_session=" + "A" * 5000, "zc_session=../../etc",
                                    "zc_session='; DROP TABLE sessions;--", "zc_session=%00"])
def test_garbage_cookies_are_401_not_500(client, conn, local_mode, cookie):
    add_user(conn)
    assert client.get("/api/auth/me", headers={"Cookie": cookie}).status_code == 401
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


def test_session_of_disabled_user_dies_immediately(client, conn, local_mode):
    add_user(conn)
    h = session_headers(client)
    conn.execute("UPDATE users SET disabled_at = '2026-12-03T00:00:00Z'")
    conn.commit()
    assert client.get("/api/auth/me", headers=h).status_code == 401
    assert do_login(client).status_code == 401


def test_logout_twice_and_without_session_is_harmless(client, conn, local_mode):
    add_user(conn)
    h = session_headers(client)
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    assert client.post("/api/auth/logout", headers=ORIGIN).status_code == 200
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_logout_cannot_revoke_someone_elses_session(client, conn, local_mode):
    add_user(conn)
    mine = session_headers(client)
    theirs = session_headers(client)
    assert client.post("/api/auth/logout", headers=mine).status_code == 200
    assert client.get("/api/auth/me", headers=theirs).status_code == 200


# ------------------------------------------------------------------ brute force e enumeração

def test_sixth_attempt_is_blocked_even_with_the_right_password(client, conn, local_mode):
    add_user(conn)
    for _ in range(5):
        assert do_login(client, password="errada errada errada").status_code == 401
    r = do_login(client)
    assert r.status_code == 429 and cookie_of(r) is None
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_lockout_lifts_after_15_minutes(client, conn, local_mode, fake_clock):
    add_user(conn)
    for _ in range(5):
        do_login(client, password="errada errada errada")
    assert do_login(client).status_code == 429
    fake_clock.advance(minutes=15, seconds=1)
    assert do_login(client).status_code == 200


def test_per_ip_limit_applies_across_usernames(client, conn, local_mode):
    add_user(conn)
    for i in range(5):
        assert do_login(client, username=f"user{i}", password="qualquer coisa longa").status_code == 401
    assert do_login(client).status_code == 429          # mesmo IP, usuário e senha certos


def test_per_user_limit_applies_across_ips(client, conn, local_mode):
    add_user(conn)
    for i in range(5):
        conn.execute("INSERT INTO login_attempts (username, ip, at) VALUES ('hil', ?, '2026-12-03T12:00:00Z')", (f"10.0.0.{i}",))
    conn.commit()
    from server.auth import clock
    # relógio real: as linhas antigas (2026-12-03T12:00 fixo) só valem se estiverem na janela; força uma janela viva
    conn.execute("UPDATE login_attempts SET at = ?", (clock.fmt(clock.now()),))
    conn.commit()
    assert do_login(client).status_code == 429


def test_x_real_ip_is_ignored_unless_peer_is_loopback(client, conn, local_mode):
    add_user(conn)
    for i in range(5):
        do_login(client, password="errada errada errada", headers={**ORIGIN, "X-Real-IP": f"9.9.9.{i}"})
    assert do_login(client, headers={**ORIGIN, "X-Real-IP": "8.8.8.8"}).status_code == 429


def test_user_enumeration_gives_identical_answers(client, conn, local_mode):
    add_user(conn)
    a = do_login(client, username="hil", password="senha errada longa")
    b = do_login(client, username="ninguem", password="senha errada longa")
    c = do_login(client, username="Rob'; --", password="senha errada longa")
    assert (a.status_code, a.json()) == (b.status_code, b.json()) == (c.status_code, c.json())
    assert a.status_code == 401 and "inexistente" not in a.text


def test_unicode_password_roundtrip(client, conn, local_mode):
    add_user(conn, "hil", "pässwörd-日本語-🔐-longa")
    assert do_login(client, password="pässwörd-日本語-🔐-longa").status_code == 200
    assert do_login(client, password="passwörd-日本語-🔐-longa").status_code == 401


def test_huge_password_is_refused_before_scrypt(client, conn, local_mode, monkeypatch):
    add_user(conn)
    calls = []
    real = passwords._scrypt
    monkeypatch.setattr(passwords, "_scrypt", lambda *a, **k: calls.append(1) or real(*a, **k))
    r = do_login(client, password="A" * 10_000)
    assert r.status_code == 401 and calls == []
    r = do_login(client, password="é" * 600)            # 1200 bytes: acima do limite de 1024
    assert r.status_code == 401 and calls == []
    with pytest.raises(ValueError):
        passwords.hash_password("A" * 2000)


def test_sql_in_username_and_password(client, conn, local_mode):
    add_user(conn)
    for user, pw in (("hil' OR '1'='1", "x' OR '1'='1' --"), ("hil'; DROP TABLE users;--", "'); DROP TABLE users;--"),
                     ("hil", "' OR 1=1 --")):
        assert do_login(client, username=user, password=pw).status_code in (401, 429)
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


@pytest.mark.parametrize("body", [
    {"username": "hil", "password": PASSWORD, "admin": True},
    {"username": "hil"}, {"password": PASSWORD}, {"username": 1, "password": PASSWORD},
    {"username": "hil", "password": ["a"]}, [], "texto", None,
])
def test_login_rejects_extra_or_malformed_fields_without_echo(client, conn, local_mode, body):
    add_user(conn)
    r = client.post("/api/auth/login", content=json.dumps(body), headers={**ORIGIN, "Content-Type": "application/json"})
    assert r.status_code in (400, 422) and PASSWORD not in r.text and cookie_of(r) is None


def test_login_rejects_non_json_and_oversized_bodies(client, conn, local_mode):
    add_user(conn)
    assert client.post("/api/auth/login", content=b"\xff\xfe", headers=ORIGIN).status_code == 400
    assert client.post("/api/auth/login", content=b"x" * 40_000, headers=ORIGIN).status_code == 413


def test_stub_has_no_login(client):
    assert client.post("/api/auth/login", json={"username": "hil", "password": "x"}, headers=ORIGIN).status_code == 400


# ------------------------------------------------------------------ leituras

def test_reads_required_without_session_is_401(client, conn, local_mode, monkeypatch):
    monkeypatch.setenv("COCKPIT_AUTH_READS", "required")
    for path in ("/api/projects", "/api/today", "/api/tasks", "/api/agents", "/api/jobs", "/api/grants",
                 "/api/agent/context?project=alpha", "/api/auth/me", "/api/events"):
        assert client.get(path).status_code == 401, path
    assert client.get("/api/projects", headers={"Cookie": "zc_session=" + "A" * 43}).status_code == 401
    assert client.get("/api/projects", headers=bearer("zc_" + "A" * 43)).status_code == 401


def test_reads_open_keeps_get_anonymous(client, conn, local_mode):
    for path in ("/api/projects", "/api/today", "/api/tasks", "/api/agents"):
        assert client.get(path).status_code == 200, path


def test_readonly_flag_still_wins(client, conn, hil, monkeypatch):
    monkeypatch.setenv("COCKPIT_READONLY", "1")
    assert client.post("/api/tasks", json=TASK, headers=hil).status_code == 403


# ------------------------------------------------------------------ vazamentos

def test_no_secret_in_responses_or_logs(client, conn, local_mode, caplog):
    caplog.set_level(logging.DEBUG)
    add_user(conn)
    stored_hash = conn.execute("SELECT scrypt_hash FROM users").fetchone()[0]
    login = do_login(client)
    token = cookie_of(login)
    h = {**cookie_header(token), **ORIGIN}
    outputs = [login.text]                       # o token só pode aparecer no Set-Cookie, nunca no corpo
    for path in ("/api/auth/me", "/api/projects", "/api/agents", "/api/grants"):
        outputs.append(client.get(path, headers=h).text)
    outputs.append(do_login(client, password="senha errada longa").text)
    agent = client.post("/api/agents", json={"slug": "gemini", "name": "Gemini"}, headers=h).json()
    outputs += [client.get("/api/agents/gemini").text, client.get("/api/agents").text,
                client.post("/api/auth/logout", headers=h).text]
    blob = "\n".join(outputs) + "\n" + caplog.text
    for secret in (PASSWORD, stored_hash, sha256_hex(token), token, "senha errada longa",
                   sha256_hex(agent["token"])):
        assert secret not in blob
    assert agent["token"] not in blob


def test_database_never_holds_password_or_session_token(client, conn, local_mode):
    add_user(conn)
    token = cookie_of(do_login(client))
    dump = json.dumps([dict(r) for t in ("users", "sessions", "login_attempts") for r in conn.execute(f"SELECT * FROM {t}")])
    assert PASSWORD not in dump and token not in dump
    assert conn.execute("SELECT scrypt_hash FROM users").fetchone()[0].startswith("scrypt$15$8$1$")


def test_scrypt_hash_has_unique_salt_and_rejects_garbage():
    a, b = passwords.hash_password(PASSWORD), passwords.hash_password(PASSWORD)
    assert a != b and passwords.verify_password(a, PASSWORD) and not passwords.verify_password(a, PASSWORD + "x")
    for junk in ("", "scrypt$", "md5$1$1$1$a$b", "scrypt$99$8$1$AA==$AA==", "scrypt$15$8$1$@@@$@@@", "x" * 100):
        assert passwords.verify_password(junk, PASSWORD) is False


# ------------------------------------------------------------------ corridas e proxy (da revisão externa)

def test_parallel_wrong_passwords_cannot_exceed_the_limit(client, conn, local_mode):
    import threading

    add_user(conn)
    codes = []

    def go():
        codes.append(do_login(client, password="errada errada errada").status_code)

    threads = [threading.Thread(target=go) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert codes.count(401) <= 5 and codes.count(429) >= 7
    assert do_login(client).status_code == 429


def test_x_real_ip_is_trusted_only_from_a_loopback_peer(client, conn, local_mode):
    from server.app import app

    add_user(conn)
    with TestClient(app, client=("127.0.0.1", 40000)) as proxy:      # nginx local
        for i in range(5):
            assert do_login(proxy, username=f"user{i}", password="qualquer coisa longa",
                            headers={**ORIGIN, "X-Real-IP": "203.0.113.7"}).status_code == 401
        assert do_login(proxy, headers={**ORIGIN, "X-Real-IP": "203.0.113.7"}).status_code == 429   # IP bloqueado
        assert do_login(proxy, headers={**ORIGIN, "X-Real-IP": "203.0.113.8"}).status_code == 200   # outro cliente
        assert do_login(proxy, headers={**ORIGIN, "X-Real-IP": "evil'; DROP TABLE users"}).status_code in (200, 401)
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


def test_session_dies_with_the_same_clock_second_of_logout(client, conn, local_mode):
    add_user(conn)
    h = session_headers(client)
    client.post("/api/auth/logout", headers=h)
    for _ in range(3):
        assert client.post("/api/tasks", json=TASK, headers=h).status_code == 401
