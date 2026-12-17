from server.router_admin import failure, classify, revision, inventory, RouterClient
from fastapi import HTTPException
import pytest


def test_contiguous_failure_days():
    day = 86400
    assert failure([(day * 3, "missing"), (day * 2, "missing")], day * 3)
    for status in ["quota", "unknown", "ok", "auth"]:
        assert not failure([(day * 3, status), (day * 2, "missing")], day * 3)
    assert not failure([(day * 3, "missing"), (day, "missing")], day * 3)
    assert not failure([(day * 3, "missing"), (day * 3 - 1, "missing")], day * 6)


def test_fail_closed():
    for status in [401, 403, 429, 500, 502, 503, 404]:
        assert classify({"status": status, "error": "bad gateway"}) != "missing"
    assert classify({"status": 404, "error": "model not found"}) == "missing"
    assert classify({"status": 429, "error": "model not found"}) == "quota"
    assert revision({"models": ["a", "b"]}) != revision({"models": ["b", "a"]})
    with pytest.raises(ValueError):
        RouterClient("https://example.com")


def test_inventory_no_token_or_ambiguous_account():
    account = dict(
        provider="openrouter", id="a", name="A", apiKey="SECRET", authType="apikey"
    )
    model = dict(routedModel="openrouter/vendor/a:free", provider="openrouter", model="vendor/a:free")
    catalog = {
        "offers": [
            dict(
                provider="OpenRouter", model="vendor/a:free", slug="a", missing=0, task="Texto"
            )
        ]
    }
    providers, models = inventory(
        [account, dict(account, id="b")], [model], catalog, {}, {}, 100
    )
    assert "SECRET" not in str(providers)
    assert providers[0]["can_check"]
    assert not providers[0]["checks"]
    assert not models[0]["eligible"]

    providers_ok, models_ok = inventory(
        [account, dict(account, id="b")], [model], catalog, {"a": ""}, {}, 100
    )
    assert providers_ok[0]["checks"]
    assert models_ok[0]["eligible"]


def test_owner_api_and_redaction(client, conn, monkeypatch):
    from server.router_service import manager
    from tests.authkit import add_user, session_headers

    monkeypatch.setenv("COCKPIT_AUTH_MODE", "local")
    monkeypatch.setattr(manager.client, "cookie", "")
    add_user(conn)
    base = "/api/9router"
    assert client.get(base).status_code == 401
    assert client.get("/api/scripts/source", params={"path": "alpha/scripts/run.sh"}).status_code == 401
    headers = session_headers(client)
    assert client.get(base, headers=headers).json()["connected"] is False
    assert (
        client.post(
            base + "/connect",
            json={"password": "x"},
            headers={
                "Cookie": headers["Cookie"],
                "Origin": "https://elsewhere.invalid",
            },
        ).status_code
        == 403
    )
    invalid = client.post(
        base + "/providers",
        json={"token": ["SECRET"], "provider": "groq", "name": "x"},
        headers=headers,
    )
    assert invalid.status_code == 422 and "SECRET" not in invalid.text
    monkeypatch.setenv("COCKPIT_READONLY", "1")
    assert (
        client.post(
            base + "/connect", json={"password": "x"}, headers=headers
        ).status_code
        == 403
    )


def test_probe_limits_and_combo_conflict(conn):
    from server.router_service import Management

    class Adapter:
        def call(self, path, *args):
            if path == "providers":
                return {"connections": [{"id": "p", "provider": "openrouter"}]}
            if path == "models/test":
                return {"status": 429, "error": "SECRET"}
            assert not args
            return {"id": "id", "models": ["changed"]}

    manager = Management(Adapter())
    result = manager.probe(conn, dict(id="a", account="p", provider="openrouter", eligible=True))
    assert not result["ok"] and "SECRET" not in str(result)
    with pytest.raises(HTTPException):
        manager.probe(conn, dict(id="b", account="p", provider="openrouter", eligible=True))
    with pytest.raises(HTTPException) as error:
        manager.save_combo(
            conn,
            dict(name="x", models=["m"], auto=True, task="coding", revision="old"),
            "id",
        )
    assert error.value.status_code == 409


def test_probe_limit_is_three_per_provider_across_accounts(conn, monkeypatch):
    from server.router_service import Management
    from server import router_service

    day = 20000
    monkeypatch.setattr(router_service.time, "time", lambda: day * 86400 + 100)

    class Adapter:
        def __init__(self):
            self.test_calls = 0

        def call(self, path, *args):
            if path == "providers":
                return {"connections": [
                    {"id": "account-a", "provider": "openrouter"},
                    {"id": "account-b", "provider": "openrouter"},
                    {"id": "account-c", "provider": "groq"},
                ]}
            if path == "models/test":
                self.test_calls += 1
                return {"ok": True}
            raise AssertionError(path)

    adapter = Adapter()
    manager = Management(adapter)
    conn.executemany(
        "INSERT INTO router_probes VALUES(?,?,?,?,?)",
        [
            ("account-a", "openrouter/a:free", day, day * 86400 + 1, "missing"),
            ("account-b", "openrouter/b:free", day, day * 86400 + 2, "missing"),
            ("account-a", "openrouter/c:free", day, day * 86400 + 3, "missing"),
        ],
    )
    conn.commit()

    with pytest.raises(HTTPException) as error:
        manager.probe(
            conn,
            dict(id="openrouter/d:free", account="account-b", provider="openrouter", eligible=True),
        )

    assert error.value.status_code == 409
    assert adapter.test_calls == 0

    result = manager.probe(
        conn,
        dict(id="groq/a", account="account-c", provider="groq", eligible=True),
    )
    assert result["ok"] and adapter.test_calls == 1


def test_radar_health_never_forwards_raw_data(tmp_path):
    import json
    from datetime import datetime, timezone
    from server.router_admin import radar_alerts

    path = tmp_path / "health"
    path.write_text(
        json.dumps(
            dict(
                at=datetime.now(timezone.utc).isoformat(),
                providers={
                    "Groq": "quota",
                    "OpenRouter": "attention",
                    "SECRET": "attention",
                    "Gemini": "SECRET",
                },
            )
        )
    )
    alerts = radar_alerts(path)
    assert len(alerts) == 2 and "SECRET" not in str(alerts)
    path.write_text("{}")
    assert radar_alerts(path)[0]["level"] == "warn"
