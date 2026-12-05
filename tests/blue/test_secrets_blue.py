"""Blue team (fase 3 do zvault): espelho de metadados, aba Segredos, selo de rotação, alerta no Hoje e reveal."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from server import derive
from tests.authkit import add_user, local_mode, session_headers  # noqa: F401  (local_mode é fixture)
from tests.vaultkit import (SYNTH_VALUES, assert_no_secret, broker, collect, entry, sockdir, token_file,  # noqa: F401
                            ts)


def _now():
    return derive._utcnow()


def seed_entries(b, now, *, prod_age_days=10, homol_age_days=10):
    b.entries = [
        entry("alpha", "dev", "API_KEY", updated=ts(now - timedelta(days=5)), rotate_days=365,
              last_used=ts(now - timedelta(hours=3))),
        entry("alpha", "dev", "PUBLIC_URL", sensitivity="public", updated=ts(now - timedelta(days=900)), rotate_days=365),
        entry("alpha", "homol", "API_KEY", updated=ts(now - timedelta(days=homol_age_days)), rotate_days=180),
        entry("alpha", "prod", "API_KEY", updated=ts(now - timedelta(days=prod_age_days)), rotate_days=90),
        entry("orphan-ns", "dev", "X_KEY", updated=ts(now)),
    ]
    b.values = dict(SYNTH_VALUES)


def secret_id(conn, env, key="API_KEY", slug="alpha"):
    return conn.execute("SELECT s.id FROM secrets s JOIN projects p ON p.id = s.project_id "
                        "WHERE p.slug = ? AND s.env = ? AND s.key = ?", (slug, env, key)).fetchone()["id"]


def dump(conn) -> str:
    return "\n".join(conn.iterdump())


def test_not_configured_is_na_never_green(client, conn):
    res = collect(conn, _now())
    assert res.ok and res.detail == {"vault": "not_configured"}
    items = {i["id"]: i for i in client.get("/api/infra/summary").json()["items"]}
    assert items["cofre"]["state"] == "na" and items["cofre"]["level"] == "unknown"
    cofre = client.get("/api/infra").json()["cofre"]
    assert cofre["vault"] == "not_configured" and cofre["level"] != "green"
    p = next(p for p in client.get("/api/projects").json()["projects"] if p["slug"] == "alpha")
    assert "secrets" not in p["rag_detail"]["operation"]["signals"]


def test_collector_mirrors_metadata_only(client, conn, token_file, broker):
    now = _now()
    seed_entries(broker, now)
    res = collect(conn, now)
    assert res.ok, res.error
    assert res.detail["vault"] == "open" and res.detail["orphan_namespaces"] == 1
    rows = {(r["env"], r["key"]): r for r in conn.execute("SELECT * FROM secrets").fetchall()}
    assert set(rows) == {("dev", "API_KEY"), ("dev", "PUBLIC_URL"), ("homol", "API_KEY"), ("prod", "API_KEY")}
    r = rows[("dev", "API_KEY")]
    assert r["present"] == 1 and r["provider"] == "zvault" and r["ref"] == "z-vault://alpha/dev/API_KEY"
    assert r["last_used_at"] == ts(now - timedelta(hours=3)) and r["last_rotated_at"] == ts(now - timedelta(days=5))
    assert rows[("dev", "PUBLIC_URL")]["sensitivity"] == "public"
    assert broker.gets() == 0, "o coletor nunca pede valor"
    assert_no_secret(dump(conn))


def test_required_from_env_example_missing_is_red(client, conn, token_file, broker, tmp_path, pid):
    repo = tmp_path / "repo-alpha"
    repo.mkdir()
    conn.execute("INSERT INTO project_access (project_id, local_path, is_git) VALUES (?, ?, 0)", (pid["alpha"], str(repo)))
    conn.commit()
    (repo / ".env.example").write_text("API_KEY=troque-isto\nexport DB_URL=postgres://exemplo\nPORT=8080\n# COMMENT=x\n")
    now = _now()
    seed_entries(broker, now)
    broker.entries.append(entry("alpha", "dev", "DB_URL", updated=ts(now)))    # DB_URL só em dev
    collect(conn, now)
    missing = conn.execute("SELECT env, required, present FROM secrets WHERE key = 'DB_URL' ORDER BY env").fetchall()
    assert [tuple(r) for r in missing] == [("dev", 1, 1), ("homol", 1, 0), ("prod", 1, 0)]
    assert conn.execute("SELECT required FROM secrets WHERE key = 'API_KEY' AND env = 'prod'").fetchone()[0] == 1
    # PORT está no .env.example mas em ambiente nenhum do cofre: pode ser só configuração, não vira "ausente"
    assert conn.execute("SELECT COUNT(*) FROM secrets WHERE key = 'PORT'").fetchone()[0] == 0
    assert "troque-isto" not in dump(conn) and "postgres://exemplo" not in dump(conn)
    alerts = client.get("/api/today").json()["secret_alerts"]
    assert {(a["env"], a["key"]) for a in alerts} == {("homol", "DB_URL"), ("prod", "DB_URL")}
    assert alerts[0]["href"] == "#/portfolio/alpha/segredos"
    sig = next(p for p in client.get("/api/projects").json()["projects"]
               if p["slug"] == "alpha")["rag_detail"]["operation"]["signals"]["secrets"]
    assert sig["level"] == "red" and "ausente no cofre" in sig["reason"]


def test_rotation_overdue_and_near_due(client, conn, token_file, broker):
    now = _now()
    seed_entries(broker, now, prod_age_days=120, homol_age_days=160)    # prod 133% (vencida), homol 89% (perto)
    collect(conn, now)
    body = client.get("/api/projects/alpha/secrets").json()
    by = {(i["env"], i["key"]): i for i in body["items"]}
    prod, homol = by[("prod", "API_KEY")], by[("homol", "API_KEY")]
    assert prod["level"] == "red" and prod["rotation"]["overdue"] and "rotação vencida" in prod["reason"]
    assert homol["level"] == "yellow" and "perto do prazo" in homol["reason"]
    assert by[("dev", "PUBLIC_URL")]["level"] == "green" and by[("dev", "PUBLIC_URL")]["rotation"] is None
    alerts = client.get("/api/today").json()["secret_alerts"]
    assert [(a["env"], a["key"]) for a in alerts] == [("prod", "API_KEY")]   # prod secret = crítico
    cofre = client.get("/api/infra").json()["cofre"]
    assert cofre["level"] == "red" and cofre["counts"]["overdue"] == 1 and cofre["counts"]["near_due"] == 1
    assert "rotação vencida" in cofre["reason"]


def test_rotation_thresholds_come_from_user_settings(client, conn, token_file, broker):
    now = _now()
    seed_entries(broker, now, homol_age_days=160)          # 89% do prazo
    collect(conn, now)
    r = client.put("/api/settings/thresholds", json={"secrets_rotation": {"warn_pct": 90, "danger_pct": 95}},
                   headers={"X-Actor": "hil"})
    assert r.status_code == 200, r.text
    homol = next(i for i in client.get("/api/projects/alpha/secrets").json()["items"] if i["env"] == "homol")
    assert homol["level"] == "green"


def test_locked_is_warning_and_keeps_last_reading(client, conn, token_file, broker):
    now = _now()
    seed_entries(broker, now)
    collect(conn, now)
    before = [tuple(r) for r in conn.execute("SELECT env, key, present, last_seen_at FROM secrets ORDER BY id")]
    broker.locked = True
    res = collect(conn, now + timedelta(minutes=15))
    assert res.ok and res.detail["vault"] == "locked"
    assert [tuple(r) for r in conn.execute("SELECT env, key, present, last_seen_at FROM secrets ORDER BY id")] == before
    items = {i["id"]: i for i in client.get("/api/infra/summary").json()["items"]}
    assert items["cofre"]["state"] == "ok" and items["cofre"]["level"] == "yellow"
    body = client.get("/api/projects/alpha/secrets").json()
    assert body["vault"]["vault"] == "locked" and body["signal"]["level"] == "yellow"
    assert body["signal"]["reason"].startswith("cofre trancado")


def test_secrets_tab_payload(client, conn, token_file, broker):
    now = _now()
    seed_entries(broker, now)
    collect(conn, now)
    r = client.get("/api/projects/alpha/secrets")
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    body = r.json()
    by = {(i["env"], i["key"]): i for i in body["items"]}
    assert [i["env"] for i in body["items"]] == ["dev", "dev", "homol", "prod"]
    assert by[("dev", "API_KEY")]["reveal"] == "yes" and by[("homol", "API_KEY")]["reveal"] == "confirm"
    assert by[("prod", "API_KEY")]["reveal"] == "cli" and by[("prod", "API_KEY")]["cli"] == "zvault get alpha prod API_KEY"
    assert body["can_reveal"] is False and "stub" in body["reveal_refusal"]   # testes rodam no modo stub
    for i in body["items"]:
        assert "value" not in i
    assert_no_secret(r.text)


def test_reveal_dev_for_hil_local(client, conn, token_file, broker, local_mode):
    add_user(conn)
    now = _now()
    seed_entries(broker, now)
    collect(conn, now)
    hdr = session_headers(client)
    assert client.get("/api/projects/alpha/secrets", headers=hdr).json()["can_reveal"] is True
    r = client.post(f"/api/projects/alpha/secrets/{secret_id(conn, 'dev')}/reveal", headers=hdr)
    assert r.status_code == 200, r.text
    assert r.json()["value"] == SYNTH_VALUES[("alpha", "dev", "API_KEY")]
    assert "no-store" in r.headers["cache-control"]
    acc = conn.execute("SELECT actor, action, result FROM secret_access").fetchall()
    assert [tuple(a) for a in acc] == [("human:hil", "reveal", "ok")]
    assert_no_secret(dump(conn))
    access = client.get("/api/projects/alpha/secrets", headers=hdr).json()["access"]
    assert access[0]["env"] == "dev" and access[0]["result"] == "ok" and "value" not in access[0]


def test_reveal_homol_needs_typed_confirmation(client, conn, token_file, broker, local_mode):
    add_user(conn)
    now = _now()
    seed_entries(broker, now)
    collect(conn, now)
    hdr = session_headers(client)
    url = f"/api/projects/alpha/secrets/{secret_id(conn, 'homol')}/reveal"
    assert client.post(url, headers=hdr).status_code == 409
    assert client.post(url, json={"confirm": "api_key"}, headers=hdr).status_code == 409
    assert broker.gets() == 0
    r = client.post(url, json={"confirm": "API_KEY"}, headers=hdr)
    assert r.status_code == 200 and r.json()["value"] == SYNTH_VALUES[("alpha", "homol", "API_KEY")]


def test_reveal_prod_is_403_with_cli_and_never_asks_broker(client, conn, token_file, broker, local_mode):
    add_user(conn)
    now = _now()
    seed_entries(broker, now)
    collect(conn, now)
    hdr = session_headers(client)
    r = client.post(f"/api/projects/alpha/secrets/{secret_id(conn, 'prod')}/reveal", json={"confirm": "API_KEY"},
                    headers=hdr)
    assert r.status_code == 403
    assert "zvault get alpha prod API_KEY" in r.json()["detail"]
    assert broker.gets() == 0
    assert [tuple(a) for a in conn.execute("SELECT action, result FROM secret_access")] == [("reveal", "denied")]
    assert_no_secret(r.text)


def test_locked_broker_reveal_is_423(client, conn, token_file, broker, local_mode):
    add_user(conn)
    now = _now()
    seed_entries(broker, now)
    collect(conn, now)
    broker.locked = True
    hdr = session_headers(client)
    r = client.post(f"/api/projects/alpha/secrets/{secret_id(conn, 'dev')}/reveal", headers=hdr)
    assert r.status_code == 423 and "zvault unlock" in r.json()["detail"]
    assert [tuple(a) for a in conn.execute("SELECT result FROM secret_access")] == [("error",)]


def test_removed_from_vault_becomes_absent(client, conn, token_file, broker):
    now = _now()
    seed_entries(broker, now)
    collect(conn, now)
    broker.entries = [e for e in broker.entries if not (e["env"] == "homol")]
    collect(conn, now)
    r = conn.execute("SELECT present, required FROM secrets WHERE env = 'homol'").fetchone()
    assert (r["present"], r["required"]) == (0, 0)
    item = next(i for i in client.get("/api/projects/alpha/secrets").json()["items"] if i["env"] == "homol")
    assert item["level"] == "unknown" and item["level"] != "green"


def test_collector_detail_json_has_no_secret(client, conn, token_file, broker):
    now = _now()
    seed_entries(broker, now)
    collect(conn, now)
    detail = conn.execute("SELECT detail, error FROM collector_runs WHERE collector = 'vault'").fetchone()
    assert json.loads(detail["detail"])["vault"] == "open"
    assert_no_secret(str(tuple(detail)))
