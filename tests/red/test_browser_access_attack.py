from tests.authkit import add_user, session_headers, local_mode, add_agent, bearer, ALL  # noqa: F401

URL = "/api/browser-access"


def test_browser_only_hil_local_session(client, conn, local_mode):
    add_user(conn)
    add_user(conn, "visitor")
    for headers in [{}, session_headers(client, "visitor"), bearer(add_agent(conn, "probe", [("servidor", None, ALL)]))]:
        assert client.get(URL, headers=headers).status_code in (401, 403)
        assert client.post(URL, headers=headers, json={"action": "open"}).status_code in (401, 403)
    headers = session_headers(client)
    for body in [{"action": "open", "host": "other"}, {"action": "open", "seconds": 3601}, {"action": "cmd"}]:
        assert client.post(URL, headers=headers, json=body).status_code == 422
    headers["Origin"] = "https://elsewhere.invalid"
    assert client.post(URL, headers=headers, json={"action": "open"}).status_code == 403
    assert not conn.execute("SELECT id FROM jobs WHERE template_id='browser-access'").fetchall()
