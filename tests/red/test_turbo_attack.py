"""Turbo Watcher: nome hostil, since hostil, nenhuma leitura sem concessão (vermelho)."""

from __future__ import annotations

import pytest

from server import turbo
from tests.blue.test_traffic_blue import make_sys


def test_hostile_interface_names_never_read(tmp_path, monkeypatch):
    net = make_sys(tmp_path / "net", enp2s0=(1, 1, True))
    secret = tmp_path / "secret" / "statistics"
    secret.mkdir(parents=True)
    (secret / "rx_bytes").write_text("999")
    (secret / "tx_bytes").write_text("999")
    proc = tmp_path / "proc"
    proc.mkdir()
    monkeypatch.setenv("COCKPIT_PROC", str(proc))
    s = turbo.TurboSampler(lambda: ["../secret", "a/b", "lo", "docker0", "veth1", "..", "x" * 40, "enp2s0"], root=net,
                           clock=lambda: 5.0)
    s.tick()
    assert s.names == ["enp2s0"]


def test_no_lease_no_read(tmp_path, monkeypatch):
    net = make_sys(tmp_path / "net", enp2s0=(1, 1, True))
    calls = []
    monkeypatch.setattr(turbo.traffic, "read_counters", lambda *a, **k: calls.append(a))
    s = turbo.TurboSampler(lambda: ["enp2s0"], root=net)
    s.start()
    try:
        import time
        time.sleep(0.2)
        assert calls == [] and not s.leased() and s.ticks == 0
    finally:
        s.stop()


@pytest.mark.parametrize("bad", ["nan", "inf", "-1", "abc", "1e999"])
def test_hostile_since_is_422(client, bad):
    assert client.get(f"/api/infra/turbo?since={bad}").status_code == 422


def test_huge_since_is_empty(client, tmp_path):
    turbo.SAMPLER = turbo.TurboSampler(lambda: [], root=tmp_path)
    try:
        r = client.get("/api/infra/turbo?since=1e15")
        assert r.status_code == 200 and r.json()["cols"]["ts"] == []
    finally:
        turbo.SAMPLER = None


def test_rate_gate_limits_one_client_not_the_others():
    t = [0.0]
    g = turbo.RateGate(rate_per_s=5, burst=10, clock=lambda: t[0])
    assert sum(g.allow("a") for _ in range(50)) == 10          # rajada esgotada
    assert g.allow("b")                                         # outro cliente não é afetado
    t[0] += 1.0
    assert sum(g.allow("a") for _ in range(50)) == 5            # recarrega à taxa
    for i in range(2000):
        g.allow(f"k{i}")
    assert len(g.buckets) <= g.max_keys + 1


def test_route_429_when_hammered(client, tmp_path):
    turbo.SAMPLER = turbo.TurboSampler(lambda: [], root=tmp_path)
    turbo.GATE = turbo.RateGate(rate_per_s=1, burst=3)
    try:
        codes = [client.get("/api/infra/turbo").status_code for _ in range(8)]
        assert codes[:3] == [200, 200, 200] and 429 in codes
        r = client.get("/api/infra/turbo")
        assert r.status_code == 429 and r.headers["retry-after"] == "1"
    finally:
        turbo.SAMPLER = None
        turbo.GATE = turbo.RateGate()
