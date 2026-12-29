import json
import time

from server.runner import claim
from tests.authkit import add_user, session_headers, local_mode  # noqa: F401

URL = "/api/browser-access"


def test_hil_queues_fixed_action_once(client, conn, local_mode, monkeypatch, tmp_path):
    add_user(conn)
    headers = session_headers(client)
    status = tmp_path / "status.json"
    monkeypatch.setattr("server.api_browser_access.STATUS", status)
    assert client.get(URL, headers=headers).json()["state"] == "unavailable"
    assert client.post(URL, headers=headers, json={"action": "open"}).status_code == 503
    now = int(time.time())
    status.write_text(json.dumps({"available": True, "checked": now, "until": 0}))
    assert client.get(URL, headers=headers).json()["state"] == "closed"
    assert client.post(URL, headers=headers, json={"action": "open"}).status_code == 202
    assert client.post(URL, headers=headers, json={"action": "open"}).status_code == 409
    assert client.get(URL, headers=headers).json()["pending"] == "open"
    assert claim(conn, ["script"]) is None
    row = conn.execute("SELECT * FROM jobs WHERE template_id='browser-access'").fetchone()
    assert row["state"] == "approved" and row["approved_by"] == row["requested_by"] == "hil"
    assert json.loads(row["payload_json"]) == {"action": "open"}
    conn.execute("UPDATE jobs SET state='done' WHERE id=?", (row["id"],))
    conn.commit()
    status.write_text(json.dumps({"available": True, "checked": now, "until": now + 3600}))
    data = client.get(URL, headers=headers).json()
    assert data["state"] == "open" and 3590 <= data["remaining_seconds"] <= 3600
    assert client.post(URL, headers=headers, json={"action": "close"}).status_code == 202


def test_stale_measurement_is_not_access(client, conn, local_mode, tmp_path, monkeypatch):
    add_user(conn)
    status = tmp_path / "status.json"
    monkeypatch.setattr("server.api_browser_access.STATUS", status)
    status.write_text(json.dumps({"available": True, "checked": 1, "until": int(time.time()) + 500}))
    assert client.get(URL, headers=session_headers(client)).json()["state"] == "unavailable"
