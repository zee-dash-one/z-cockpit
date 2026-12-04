"""Autenticação e concessões: caminhos felizes (login local, sessão, Bearer de agente, concessões)."""

from __future__ import annotations

import pytest

from server.auth import cli as auth_cli
from server.auth.local import sha256_hex
from tests.authkit import (ALL, ORIGIN, PASSWORD, add_agent, add_user, bearer, cookie_header, cookie_of, do_login,
                           fake_clock, local_mode, session_headers)  # noqa: F401

TASK = {"scope": "projeto", "project": "alpha", "title": "Tarefa de teste"}


@pytest.fixture
def hil(client, conn, local_mode):
    add_user(conn, "hil")
    return session_headers(client)


def test_login_sets_hardened_cookie(client, conn, local_mode):
    add_user(conn)
    r = do_login(client)
    assert r.status_code == 200 and r.json()["principal"] == {
        "kind": "human", "id": "hil", "display": "hil", "via": "local", "is_owner": True}
    raw = [h for h in r.headers.get_list("set-cookie") if h.startswith("zc_session=")][0].lower()
    for part in ("httponly", "secure", "samesite=strict", "path=/cockpit/", "max-age=43200"):
        assert part in raw


def test_session_token_is_stored_only_as_hash(client, conn, local_mode):
    add_user(conn)
    token = cookie_of(do_login(client))
    row = conn.execute("SELECT * FROM sessions").fetchone()
    assert row["id_hash"] == sha256_hex(token) and token not in str(dict(row))


def test_me_returns_principal_or_401(client, conn, local_mode):
    add_user(conn)
    assert client.get("/api/auth/me").status_code == 401
    h = session_headers(client)
    me = client.get("/api/auth/me", headers=h).json()
    assert me["principal"]["id"] == "hil" and me["mode"] == "local"


def test_logout_revokes_session(client, conn, local_mode):
    add_user(conn)
    h = session_headers(client)
    assert client.post("/api/auth/logout", headers=h).json() == {"ok": True}
    assert client.get("/api/auth/me", headers=h).status_code == 401
    assert conn.execute("SELECT revoked_at FROM sessions").fetchone()["revoked_at"]


def test_session_expires_after_12h_idle_and_slides(client, conn, local_mode, fake_clock):
    add_user(conn)
    h = session_headers(client)
    for _ in range(3):                       # 3 x 11h: cada uso empurra o prazo (deslizante)
        fake_clock.advance(hours=11)
        assert client.get("/api/auth/me", headers=h).status_code == 200
    fake_clock.advance(hours=12, seconds=1)  # parado por mais de 12h
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_session_has_7_day_absolute_cap(client, conn, local_mode, fake_clock):
    add_user(conn)
    h = session_headers(client)
    for _ in range(15):                      # 15 x 11h = 6d 21h, sempre ativo
        fake_clock.advance(hours=11)
        assert client.get("/api/auth/me", headers=h).status_code == 200
    fake_clock.advance(hours=11)             # 7d 8h desde o login
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_sliding_refresh_renews_cookie_max_age(client, conn, local_mode, fake_clock):
    add_user(conn)
    h = session_headers(client)
    fake_clock.advance(hours=1)
    r = client.get("/api/auth/me", headers=h)
    assert "max-age=43200" in r.headers["set-cookie"].lower()


def test_agent_bearer_works_and_author_is_token_slug(client, conn):
    token = add_agent(conn, "claude", [("projetos", None, ALL), ("servidor", None, ALL)])
    r = client.post("/api/tasks", json=TASK, headers=bearer(token))
    assert r.status_code == 201 and r.json()["origin"] == "api:claude" and "note" not in r.json()
    assert client.get("/api/auth/me", headers=bearer(token)).json()["principal"] == {
        "kind": "agent", "id": "claude", "display": "Claude", "via": "token", "is_owner": False}
    assert client.post("/api/tasks", json=TASK | {"title": "Outra"}, headers={**bearer(token), "X-Actor": "claude"}).status_code == 201


def test_agent_token_works_in_local_mode_too(client, conn, local_mode):
    token = add_agent(conn, "codex", [("projetos", None, ALL)])
    assert client.post("/api/tasks", json=TASK, headers=bearer(token)).status_code == 201


def test_default_grants_all_gives_every_action(client, conn, hil):
    r = client.post("/api/agents", json={"slug": "gemini", "name": "Gemini"}, headers=hil)
    assert r.status_code == 201 and r.json()["token"].startswith("zc_")
    grants = r.json()["agent"]["grants"]
    assert {(g["scope"], g["project"]) for g in grants} == {("projetos", None), ("servidor", None)}
    assert all(g["actions"] == ALL for g in grants)
    ctx = client.get("/api/agent/context?project=alpha", headers=bearer(r.json()["token"])).json()["permissions"]
    assert ctx["project"] == dict.fromkeys(ALL, True) and ctx["servidor"] == dict.fromkeys(ALL, True)


def test_default_grants_none_gives_nothing(client, conn, hil):
    r = client.post("/api/agents", json={"slug": "gemini", "name": "Gemini", "default_grants": "none"}, headers=hil)
    assert r.json()["agent"]["grants"] == []
    ctx = client.get("/api/agent/context?project=alpha", headers=bearer(r.json()["token"])).json()["permissions"]
    assert not any(ctx["project"].values()) and not any(ctx["servidor"].values())


def test_context_reports_enforced_true(client, conn, hil):
    owner = client.get("/api/agent/context?project=alpha", headers=hil).json()["permissions"]
    assert owner["enforced"] is True and owner["is_owner"] is True and owner["project"]["criar"] is True
    anon = client.get("/api/agent/context?project=alpha").json()["permissions"]
    assert anon["enforced"] is True and anon["actor"] is None and not any(anon["project"].values())


def test_context_shows_bearer_agent_grants(client, conn):
    token = add_agent(conn, "codex", [("projetos", "alpha", ["editar"])])
    p = client.get("/api/agent/context?project=alpha", headers=bearer(token)).json()["permissions"]
    assert p["actor"] == "codex" and p["project"] == {"criar": False, "concluir": False, "editar": True}
    p = client.get("/api/agent/context?project=beta", headers=bearer(token)).json()["permissions"]
    assert not any(p["project"].values())


def test_agent_without_criar_only_proposes(client, conn):
    token = add_agent(conn, "codex", [("projetos", None, ["editar"])])
    r = client.post("/api/tasks", json=TASK, headers=bearer(token))
    assert r.status_code == 201 and r.json()["status"] == "proposta" and "criar" in r.json()["note"]
    assert r.json()["proposed_by"] == "codex"
    r2 = client.post("/api/tasks", json=TASK | {"title": "Já proposta", "status": "proposta"}, headers=bearer(token))
    assert r2.status_code == 201 and r2.json()["status"] == "proposta" and "note" not in r2.json()


def test_agent_without_concluir_cannot_complete(client, conn):
    token = add_agent(conn, "codex", [("projetos", None, ["criar", "editar"])])
    tid = client.post("/api/tasks", json=TASK, headers=bearer(token)).json()["id"]
    for status in ("feita", "descartada"):
        r = client.patch(f"/api/tasks/{tid}", json={"status": status}, headers=bearer(token))
        assert r.status_code == 403 and "concluir" in r.json()["detail"]
    assert client.patch(f"/api/tasks/{tid}", json={"status": "em_andamento"}, headers=bearer(token)).status_code == 200
    assert client.patch(f"/api/tasks/{tid}", json={"title": "Novo título"}, headers=bearer(token)).status_code == 200


def test_agent_with_concluir_completes(client, conn):
    token = add_agent(conn, "codex", [("projetos", None, ["criar", "concluir"])])
    tid = client.post("/api/tasks", json=TASK, headers=bearer(token)).json()["id"]
    assert client.patch(f"/api/tasks/{tid}", json={"status": "feita"}, headers=bearer(token)).json()["status"] == "feita"
    # concluir sem editar: não muda título
    assert client.patch(f"/api/tasks/{tid}", json={"title": "Outro título"}, headers=bearer(token)).status_code == 403


def test_server_scope_task_needs_servidor_grant(client, conn):
    only_projects = add_agent(conn, "codex", [("projetos", None, ALL)])
    both = add_agent(conn, "gemini", [("servidor", None, ALL)])
    body = {"scope": "servidor", "title": "Tarefa do host"}
    assert client.post("/api/tasks", json=body, headers=bearer(only_projects)).json()["status"] == "proposta"
    assert client.post("/api/tasks", json=body, headers=bearer(both)).json()["status"] == "aberta"


def test_memory_docs_and_project_need_editar(client, conn):
    ok = add_agent(conn, "codex", [("projetos", "alpha", ["editar"])])
    no = add_agent(conn, "gemini", [("projetos", "alpha", ["criar", "concluir"])])
    change = {"env": "repo", "kind": "merge", "what_changed": "xyz", "why": "y"}
    for path, body, method in (
        ("/api/projects/alpha/changes", change, "post"),
        ("/api/projects/alpha/docs", {"kind": "prd", "title": "PRD", "body": "texto longo o bastante"}, "post"),
        ("/api/projects/alpha", {"next_action": "fazer y"}, "patch"),
    ):
        assert getattr(client, method)(path, json=body, headers=bearer(ok)).status_code in (200, 201), path
        r = getattr(client, method)(path, json=body, headers=bearer(no))
        assert r.status_code == 403 and "editar" in r.json()["detail"], path


def test_events_need_editar_in_servidor(client, conn):
    ok = add_agent(conn, "codex", [("servidor", None, ["editar"])])
    no = add_agent(conn, "gemini", [("projetos", None, ALL)])
    body = {"kind": "note", "body": "olá"}
    eid = client.post("/api/events", json=body, headers=bearer(ok)).json()["id"]
    assert client.post(f"/api/events/{eid}/resolve", headers=bearer(ok)).status_code == 200
    assert client.post("/api/events", json=body, headers=bearer(no)).status_code == 403


def test_sync_accepts_any_authenticated_principal(client, conn):
    token = add_agent(conn, "codex", [])
    r = client.post("/api/sync", json={}, headers=bearer(token))
    assert r.status_code == 202
    assert conn.execute("SELECT requested_by FROM collect_requests").fetchone()[0] == "codex"


def test_agent_job_creation_needs_criar_in_servidor(client, conn, tmp_path, monkeypatch):
    ok = add_agent(conn, "codex", [("servidor", None, ["criar"])])
    no = add_agent(conn, "gemini", [("projetos", None, ALL)])
    body = {"kind": "backup", "payload": {"target": "z-cockpit"}}
    assert client.post("/api/jobs", json=body, headers=bearer(no)).status_code == 403
    r = client.post("/api/jobs", json=body, headers=bearer(ok))
    assert r.status_code in (201, 422), r.text      # 422 = alvo não configurado neste ambiente de teste
    assert r.status_code != 403


def test_reads_open_by_default_and_required_blocks_anonymous(client, conn, local_mode, monkeypatch):
    add_user(conn)
    assert client.get("/api/projects").status_code == 200
    monkeypatch.setenv("COCKPIT_AUTH_READS", "required")
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/health").status_code == 200       # monitoramento fica aberto
    h = session_headers(client)
    assert client.get("/api/projects", headers=h).status_code == 200
    token = add_agent(conn, "codex", [])
    assert client.get("/api/projects", headers=bearer(token)).status_code == 200


def test_stub_mode_uses_x_actor(client, conn):
    r = client.patch("/api/projects/alpha", json={"next_action": "ok"}, headers={"X-Actor": "hil"})
    assert r.status_code == 200
    assert client.put("/api/settings/today_layout", json={"layout": "list"}).status_code == 200  # padrão: hil
    assert client.patch("/api/projects/alpha", json={"next_action": "ok"}, headers={"X-Actor": "mallory"}).status_code == 403


def test_cli_manages_users_without_printing_password(conn, capsys, monkeypatch):
    answers = iter(["uma senha bem longa", "uma senha bem longa"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(answers))
    assert auth_cli.main(["set-password", "Hil"]) == 0
    out = capsys.readouterr()
    assert "uma senha bem longa" not in out.out + out.err and "criado" in out.out
    assert auth_cli.main(["list-users"]) == 0
    assert "hil\tativo" in capsys.readouterr().out
    assert auth_cli.main(["disable", "hil"]) == 0
    assert conn.execute("SELECT disabled_at FROM users").fetchone()[0]
    assert auth_cli.main(["revoke-sessions", "hil"]) == 0
    assert auth_cli.main(["enable", "hil"]) == 0


def test_cli_rejects_short_or_mismatched_password(conn, capsys, monkeypatch):
    answers = iter(["curta", "curta"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(answers))
    assert auth_cli.main(["set-password", "hil"]) == 1
    answers = iter(["uma senha bem longa", "outra senha bem longa"])
    assert auth_cli.main(["set-password", "hil"]) == 1
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


def test_password_change_revokes_sessions(client, conn, local_mode):
    add_user(conn)
    h = session_headers(client)
    add_user(conn, "hil", "uma senha nova e longa")
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_grant_session_writes_short_session_that_does_not_slide(client, conn, local_mode, tmp_path, fake_clock, capsys, monkeypatch):
    add_user(conn)
    out = tmp_path / "loan"
    monkeypatch.setattr("getpass.getpass", lambda prompt="": PASSWORD)
    assert auth_cli.main(["grant-session", "hil", "--minutes", "3", "--out", str(out)]) == 0
    token = out.read_text().strip()
    printed = capsys.readouterr()
    assert token not in printed.out + printed.err
    assert oct(out.stat().st_mode & 0o777) == "0o640"
    h = {**cookie_header(token), **ORIGIN}
    assert client.get("/api/auth/me", headers=h).status_code == 200
    fake_clock.advance(minutes=2)                      # ainda vale e, ao ser usada, não pode renovar para 12 h
    assert client.get("/api/auth/me", headers=h).status_code == 200
    fake_clock.advance(minutes=2)                      # 4 min depois: morreu
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_grant_session_rejects_wrong_password_and_bad_minutes(conn, tmp_path, monkeypatch):
    add_user(conn)
    out = tmp_path / "loan"
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "senha errada demais")
    assert auth_cli.main(["grant-session", "hil", "--out", str(out)]) == 1
    assert not out.exists()
    assert auth_cli.main(["grant-session", "hil", "--minutes", "99", "--out", str(out)]) == 1
    assert not out.exists()


def test_grant_session_hold_revokes_and_removes_file_on_exit(client, conn, local_mode, tmp_path, monkeypatch):
    add_user(conn)
    out = tmp_path / "loan"
    monkeypatch.setattr("getpass.getpass", lambda prompt="": PASSWORD)
    seen = {}

    def fake_sleep(_):
        token = out.read_text().strip()
        seen["live"] = client.get("/api/auth/me", headers={**cookie_header(token), **ORIGIN}).status_code
        seen["token"] = token
        raise KeyboardInterrupt  # simulates Ctrl+C inside the hold loop

    monkeypatch.setattr("time.sleep", fake_sleep)
    with pytest.raises(KeyboardInterrupt):
        auth_cli.main(["grant-session", "hil", "--hold", "--out", str(out)])
    assert seen["live"] == 200 and not out.exists()
    assert client.get("/api/auth/me", headers={**cookie_header(seen["token"]), **ORIGIN}).status_code == 401
