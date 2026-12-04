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
    """Um tick de 200 ms: 100 B/s de entrada, 50 B/s de saída, CPU em 25 % (busy 5 de cada 20 jiffies)."""
    t[0] += 0.2
    set_counters(net, "enp2s0", 1000 + 20 * i, 500 + 10 * i)
    put_proc(proc, 5 * i, 15 * i)
    s.tick()


def run(s, t, net, proc, n):
    s.tick()
    for i in range(1, n + 1):
        step(s, t, net, proc, i)


def test_defaults_are_200ms_and_5min():
    assert turbo.INTERVAL_S == 0.2 and turbo.RING_POINTS == 1500 and turbo.LEASE_S == 15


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
    assert s.leased()


def test_points_are_real_200ms_rates_and_cpu_is_1s_sliding_window(env):
    s, t, net, proc = make(env)
    s.tick()                                   # só prepara: memória real, taxas ainda não
    ts, ifs, cpu, mem = s.snapshot()["frames"][0]
    assert ifs == {"enp2s0": None, "tailscale0": None} and cpu is None and mem == pytest.approx(60.0)
    for i in range(1, 4):
        step(s, t, net, proc, i)
    fr = s.snapshot()["frames"]
    assert fr[-1][1]["enp2s0"] == pytest.approx((100.0, 50.0))   # taxa entre duas leituras de 200 ms
    assert all(f[2] is None for f in fr)                           # janela de CPU ainda < 0,75 s: sem ponto, sem ruído
    for i in range(4, 8):
        step(s, t, net, proc, i)
    assert s.snapshot()["frames"][-1][2] == pytest.approx(25.0)    # janela cheia (~1 s)
    assert s.snapshot()["frames"][-1][3] == pytest.approx(60.0)


def test_cpu_window_ignores_200ms_burst_noise(env):
    """Um tick de 200 ms todo ocupado não vira 100 %: a janela de 1 s dilui (o defeito 92 % vs 14 % do btop)."""
    s, t, net, proc = make(env)
    s.tick()
    busy = idle = 0
    for i in range(1, 12):
        t[0] += 0.2
        if i == 8:
            busy += 20          # 200 ms inteiros ocupados
        else:
            idle += 20
        put_proc(proc, busy, idle)
        s.tick()
    cpus = [f[2] for f in s.snapshot()["frames"] if f[2] is not None]
    assert cpus and max(cpus) <= 25.0 + 1e-6


def test_cpu_zero_delta_and_wrap_are_gaps(env):
    s, t, net, proc = make(env)
    s.tick()
    for i in range(1, 7):
        t[0] += 0.2
        put_proc(proc, 0, 0)                  # /proc/stat parado: delta zero
        s.tick()
    assert all(f[2] is None for f in s.snapshot()["frames"])
    for i in range(1, 8):
        t[0] += 0.2
        put_proc(proc, 100 * i, 300 * i)
        s.tick()
    assert s.snapshot()["frames"][-1][2] is not None
    t[0] += 0.2
    put_proc(proc, 1, 2)                      # contador diminuiu (wrap/reinício)
    s.tick()
    assert s.snapshot()["frames"][-1][2] is None


def test_ring_is_bounded(env):
    s, t, net, proc = make(env)
    run(s, t, net, proc, 1700)
    fr = s.snapshot()["frames"]
    assert len(fr) == 1500 and fr[-1][0] == pytest.approx(t[0])


def test_incremental_since(env):
    s, t, net, proc = make(env)
    run(s, t, net, proc, 5)
    all_ts = [f[0] for f in s.snapshot()["frames"]]
    assert len(all_ts) == 6
    assert [f[0] for f in s.snapshot(round(all_ts[2] * 1000))["frames"]] == all_ts[3:]
    assert s.snapshot(round(all_ts[-1] * 1000))["frames"] == []


def test_counter_reset_is_gap_not_spike_or_zero(env):
    s, t, net, proc = make(env)
    run(s, t, net, proc, 2)
    t[0] += 0.2
    set_counters(net, "enp2s0", 5, 5)          # reinício
    s.tick()
    ts, ifs, cpu, mem = s.snapshot()["frames"][-1]
    assert ifs["enp2s0"] is None


def test_unavailable_is_none_with_state(env):
    s, t, net, proc = make(env)
    run(s, t, net, proc, 2)
    (proc / "stat").unlink()
    t[0] += 0.2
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


def test_route_compact_columns_incremental_and_warming(client, env):
    net, proc = env
    t = [time.time()]
    put_proc(proc, 0, 0)
    s = turbo.TurboSampler(lambda: ["enp2s0", "tailscale0"], root=net, clock=lambda: t[0])
    turbo.SAMPLER = s
    try:
        r = client.get("/api/infra/turbo").json()
        assert r["status"] == "warming" and r["cols"]["ts"] == [] and r["interval_s"] == 0.2 and r["lease_s"] == 15
        assert s.leased()
        run(s, t, net, proc, 8)
        r = client.get("/api/infra/turbo").json()
        c = r["cols"]
        assert r["status"] == "ok" and len(c["ts"]) == 9 and isinstance(c["ts"][0], int)
        assert c["rx"]["enp2s0"][-1] == 100.0 and c["tx"]["enp2s0"][-1] == 50.0 and c["cpu"][-1] == 25.0
        assert c["cpu"][0] is None and c["rx"]["enp2s0"][0] is None and c["mem"][-1] == 60.0
        assert all(len(c[k]) == 9 for k in ("cpu", "mem")) and all(len(v) == 9 for v in c["rx"].values())
        assert [i["name"] for i in r["interfaces"]] == ["enp2s0", "tailscale0"]
        r2 = client.get(f"/api/infra/turbo?since={c['ts'][6]}").json()
        assert r2["cols"]["ts"] == c["ts"][7:]
        assert r["state"]["ifaces"]["enp2s0"] == "ok"
    finally:
        turbo.SAMPLER = None


def test_route_without_sampler(client):
    turbo.SAMPLER = None
    r = client.get("/api/infra/turbo").json()
    assert r["status"] == "off" and r["cols"]["ts"] == []
