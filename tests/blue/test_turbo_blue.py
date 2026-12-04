"""Turbo Watcher: concessão, anel de 300 pontos, incremental por since, reset de contador e rota (azul)."""

from __future__ import annotations

import threading
import time

import pytest

from server import traffic, turbo
from tests.blue.test_traffic_blue import make_sys, set_counters


@pytest.fixture
def env(tmp_path, monkeypatch):
    net = make_sys(tmp_path / "net", enp2s0=(1000, 500, True), tailscale0=(10, 20, False))
    proc = tmp_path / "proc"
    proc.mkdir()
    monkeypatch.setenv("COCKPIT_PROC", str(proc))
    return net, proc


def put_proc(proc, busy, idle, avail=4000):
    (proc / "stat").write_text(f"cpu  {busy} 0 0 {idle} 0 0 0 0\n")
    (proc / "meminfo").write_text(f"MemTotal: 10000 kB\nMemAvailable: {avail} kB\n")


def make(env, **kw):
    net, proc = env
    t = [1000.0]
    put_proc(proc, 0, 0)
    s = turbo.TurboSampler(lambda: ["enp2s0", "tailscale0"], root=net, clock=lambda: t[0], **kw)
    return s, t, net, proc


def step(s, t, net, proc, i):
    t[0] += 1
    set_counters(net, "enp2s0", 1000 + 100 * i, 500 + 50 * i)
    put_proc(proc, 25 * i, 75 * i)
    s.tick()


def test_lease_on_and_expire(env):
    s, t, *_ = make(env)
    assert not s.leased()
    s.renew()
    assert s.leased()
    t[0] += 14.9
    assert s.leased()
    t[0] += 0.2
    assert not s.leased()
    s.renew()
    assert s.leased() and turbo.LEASE_S == 15


def test_points_are_real_one_second_rates(env):
    s, t, net, proc = make(env)
    s.tick()                                   # só prepara os contadores: a memória já é real, as taxas ainda não
    ts, ifs, cpu, mem = s.snapshot()["frames"][0]
    assert ifs == {"enp2s0": None, "tailscale0": None} and cpu is None and mem == pytest.approx(60.0)
    step(s, t, net, proc, 1)
    ts, ifs, cpu, mem = s.snapshot()["frames"][1]
    assert ifs["enp2s0"] == (100.0, 50.0)
    assert cpu == pytest.approx(25.0) and mem == pytest.approx(60.0)
    assert not s.snapshot()["warming"]


def test_ring_is_bounded(env):
    s, t, net, proc = make(env, size=300)
    s.tick()
    for i in range(1, 400):
        step(s, t, net, proc, i)
    fr = s.snapshot()["frames"]
    assert len(fr) == 300 and fr[-1][0] == t[0]


def test_incremental_since(env):
    s, t, net, proc = make(env)
    s.tick()
    for i in range(1, 6):
        step(s, t, net, proc, i)
    all_ts = [f[0] for f in s.snapshot()["frames"]]
    assert len(all_ts) == 6
    assert [f[0] for f in s.snapshot(round(all_ts[2] * 1000))["frames"]] == all_ts[3:]
    assert s.snapshot(round(all_ts[-1] * 1000))["frames"] == []


def test_counter_reset_is_gap_not_spike_or_zero(env):
    s, t, net, proc = make(env)
    s.tick()
    step(s, t, net, proc, 1)
    t[0] += 1
    set_counters(net, "enp2s0", 5, 5)          # reinício
    put_proc(proc, 50, 150)
    s.tick()
    ts, ifs, cpu, mem = s.snapshot()["frames"][-1]
    assert ifs["enp2s0"] is None and cpu is not None


def test_unavailable_is_none_with_state(env):
    s, t, net, proc = make(env)
    s.tick()
    step(s, t, net, proc, 1)
    (proc / "stat").unlink()
    t[0] += 1
    s.tick()
    ts, ifs, cpu, mem = s.snapshot()["frames"][-1]
    assert cpu is None and s.snapshot()["state"]["cpu"] == "unavailable"
    assert s.snapshot()["state"]["mem"] == "ok" and mem is not None


def test_thread_sleeps_without_lease_and_runs_with_it(env):
    net, proc = env
    put_proc(proc, 0, 0)
    reads = []
    s = turbo.TurboSampler(lambda: ["enp2s0"], root=net, interval_s=0.05, lease_s=0.3)
    orig = s.tick
    s.tick = lambda: (reads.append(1), orig())[1]
    s.start()
    try:
        time.sleep(0.3)
        assert reads == []                      # sem concessão: nenhuma leitura
        s.renew()
        time.sleep(0.25)
        assert len(reads) >= 2
        time.sleep(0.4)                         # concessão expirou
        n = len(reads)
        time.sleep(0.3)
        assert len(reads) == n
    finally:
        s.stop()
    assert not any(t.name == "traffic-turbo" for t in threading.enumerate())


def test_route_incremental_and_warming(client, env):
    net, proc = env
    t = [time.time()]
    put_proc(proc, 0, 0)
    s = turbo.TurboSampler(lambda: ["enp2s0", "tailscale0"], root=net, clock=lambda: t[0])
    turbo.SAMPLER = s
    try:
        r = client.get("/api/infra/turbo").json()
        assert r["status"] == "warming" and r["points"] == [] and r["interval_s"] == 1 and r["lease_s"] == 15
        assert s.leased()
        s.tick()
        for i in range(1, 4):
            step(s, t, net, proc, i)
        r = client.get("/api/infra/turbo").json()
        assert r["status"] == "ok" and len(r["points"]) == 4   # 1ª leitura: só memória
        p = r["points"][-1]
        assert p["ifaces"]["enp2s0"] == {"rx_bps": 100.0, "tx_bps": 50.0} and p["cpu_percent"] == 25.0
        assert p["mem_used_percent"] == 60.0 and isinstance(p["ts"], int)
        assert [i["name"] for i in r["interfaces"]] == ["enp2s0", "tailscale0"]
        r2 = client.get(f"/api/infra/turbo?since={r['points'][2]['ts']}").json()
        assert [x["ts"] for x in r2["points"]] == [p["ts"]]
        assert r["state"]["ifaces"]["enp2s0"] == "ok"
    finally:
        turbo.SAMPLER = None


def test_route_without_sampler(client):
    turbo.SAMPLER = None
    r = client.get("/api/infra/turbo").json()
    assert r["status"] == "off" and r["points"] == []
