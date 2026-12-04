"""Tráfego de rede: ataques (nome malicioso, valor salvo corrompido, /sys hostil, vazamento, sem escrita) (vermelho)."""

from __future__ import annotations

import json
import os

import pytest

from server import traffic
from tests.blue.test_traffic_blue import make_sys, set_counters


def test_symlink_traversal_name_never_read(tmp_path):
    secret = tmp_path / "secret"
    (secret / "statistics").mkdir(parents=True)
    (secret / "statistics" / "rx_bytes").write_text("1")
    (secret / "statistics" / "tx_bytes").write_text("1")
    root = tmp_path / "net"
    root.mkdir()
    for bad in ("../secret", "..%2fsecret", "a/../../secret"):
        assert traffic.read_counters(bad, root) is None
        assert not traffic.exists(bad, root)


def test_corrupt_saved_list_falls_back_to_default(conn, tmp_path):
    root = make_sys(tmp_path / "net", enp2s0=(1, 1, True))
    for raw in ('{"interfaces": ["../x"]}', "not json", '{"interfaces": "enp2s0"}', '[]', '{"interfaces": ["a","a"]}'):
        conn.execute("INSERT OR REPLACE INTO ui_settings (key, value_json, updated_at) VALUES (?,?,datetime('now'))",
                     (traffic.SETTINGS_KEY, raw))
        conn.commit()
        assert traffic.configured_names(conn, root) == ["enp2s0"], raw


def test_hostile_counter_values(tmp_path):
    root = make_sys(tmp_path / "net", enp2s0=(1, 1, True))
    for bad in ("-5", "1e9", "99999999999999999999999", " ", "١٢٣", "12\x00"):
        set_counters(root, "enp2s0", bad, 1)
        assert traffic.read_counters("enp2s0", root) is None, bad


def test_response_has_only_aggregates(client, tmp_path, monkeypatch):
    root = make_sys(tmp_path / "net", enp2s0=(1, 1, True), tailscale0=(1, 1, False))
    monkeypatch.setenv("COCKPIT_SYS_NET", str(root))
    body = client.get("/api/infra/traffic").json()
    text = json.dumps(body)
    assert set(body) == {"interfaces", "window", "sampled_at", "interval_s", "sampler"}
    for i in body["interfaces"]:
        assert set(i) == {"name", "label", "kind", "points", "current", "peak", "state", "band"}
    import re
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", text)


def test_route_is_read_only_and_writes_need_owner(client, monkeypatch):
    assert client.post("/api/infra/traffic", json={}).status_code in (404, 405)
    monkeypatch.setenv("COCKPIT_READONLY", "1")
    assert client.put("/api/settings/traffic_interfaces", json={"interfaces": ["enp2s0"]}).status_code == 403


def test_put_rejects_extra_fields_and_types(client):
    for body in ({"interfaces": "enp2s0"}, {"interfaces": [1]}, {"interfaces": ["enp2s0"], "x": 1},
                 {"interfaces": [f"if{i}" for i in range(9)]}):
        assert client.put("/api/settings/traffic_interfaces", json=body).status_code == 422


def test_sampler_survives_failing_names_and_dead_root(tmp_path):
    def boom():
        raise RuntimeError("x")
    s = traffic.Sampler(boom, root=tmp_path / "inexistente")
    s.tick()
    assert s.snapshot() == {}


def test_lifespan_starts_and_stops_sampler(monkeypatch):
    from fastapi.testclient import TestClient
    from server.app import app
    monkeypatch.setenv("COCKPIT_TRAFFIC_SAMPLER", "1")
    with TestClient(app):
        assert traffic.SAMPLER is not None and traffic.SAMPLER._thread.is_alive()
        th = traffic.SAMPLER._thread
    assert traffic.SAMPLER is None and not th.is_alive()
