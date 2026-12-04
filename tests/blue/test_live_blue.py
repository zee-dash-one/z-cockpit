"""CPU e memória ao vivo pelo amostrador (média real de 5 s): cálculo, delta zero, wrap, rota (azul)."""

from __future__ import annotations

import time

import pytest

from server import traffic


def stat(user=0, nice=0, system=0, idle=0, iowait=0, irq=0, softirq=0, steal=0):
    return f"cpu  {user} {nice} {system} {idle} {iowait} {irq} {softirq} {steal} 0 0\ncpu0 1 1 1 1 1 1 1 1 0 0\nintr 5\n"


def test_parse_cpu_stat():
    assert traffic.parse_cpu_stat(stat(user=10, idle=80, iowait=10)) == (100, 90)
    assert traffic.parse_cpu_stat("cpu  1 2 3 4 5\n") == (15, 9)
    for bad in ("", "cpu0 1 2 3 4 5\n", "cpu  a b c d e\n", "cpu  1 2 3\n", "cpu  -1 2 3 4 5\n"):
        assert traffic.parse_cpu_stat(bad) is None


def test_cpu_rate_is_the_real_window_average():
    prev, cur = (0, 1000, 900), (5, 1500, 1250)       # 500 de total, 350 ociosos
    assert traffic.cpu_rate(prev, cur, 5) == (pytest.approx(30.0), 5)


def test_cpu_rate_drops_zero_delta_wrap_gap_and_clock():
    assert traffic.cpu_rate((0, 100, 50), (5, 100, 50), 5) is None      # delta 0
    assert traffic.cpu_rate((0, 100, 50), (5, 90, 40), 5) is None       # contador diminuiu
    assert traffic.cpu_rate((0, 100, 50), (5, 200, 40), 5) is None      # idle diminuiu
    assert traffic.cpu_rate((0, 100, 50), (5, 120, 90), 5) is None      # idle > total
    assert traffic.cpu_rate((0, 100, 50), (16, 200, 80), 5) is None     # dt > 3x
    assert traffic.cpu_rate((10, 100, 50), (10, 200, 80), 5) is None    # dt 0
    assert traffic.cpu_rate((0, 100, 50), (15, 200, 100), 5)[0] == pytest.approx(50.0)


def test_parse_meminfo():
    assert traffic.parse_meminfo("MemTotal:  1000 kB\nMemFree: 5 kB\nMemAvailable:  250 kB\n") == (1024000, 256000)
    for bad in ("", "MemTotal: 1000 kB\n", "MemTotal: 10 kB\nMemAvailable: 99 kB\n", "MemTotal: x kB\nMemAvailable: 1 kB\n"):
        assert traffic.parse_meminfo(bad) is None


@pytest.fixture
def proc(tmp_path, monkeypatch):
    monkeypatch.setenv("COCKPIT_PROC", str(tmp_path))
    def write(s, m="MemTotal: 1000 kB\nMemAvailable: 400 kB\n"):
        (tmp_path / "stat").write_text(s)
        (tmp_path / "meminfo").write_text(m)
    return write


def test_sampler_cpu_needs_two_reads_and_never_invents_zero(proc, tmp_path):
    t = [100.0]
    s = traffic.Sampler(lambda: [], root=tmp_path / "net", clock=lambda: t[0])
    proc(stat(user=100, idle=900))
    s.tick()
    assert s.live()["cpu"] is None and s.live()["mem"][1] == pytest.approx(60.0)
    proc(stat(user=300, idle=1100)); t[0] += 5; s.tick()
    assert s.live()["cpu"][1] == pytest.approx(50.0)
    proc(stat(user=300, idle=1100)); t[0] += 5; s.tick()            # delta 0: sem ponto novo
    assert len(s.cpu_points) == 1
    (tmp_path / "stat").unlink(); t[0] += 5; s.tick()
    assert s.live()["cpu_unavailable"] is True and s.cpu_last is None


def test_live_route_ok_fallbacks(client, proc, tmp_path):
    body = client.get("/api/infra/live").json()
    assert body["sampler"] is False and body["cpu"] is None and body["cpu_state"] == "unknown"
    t = [time.time() - 5]
    s = traffic.Sampler(lambda: [], root=tmp_path / "net", clock=lambda: t[0])
    traffic.SAMPLER = s
    try:
        proc(stat(user=100, idle=900)); s.tick()
        proc(stat(user=200, idle=1700)); t[0] += 5; s.tick()
        body = client.get("/api/infra/live").json()
        assert body["cpu_state"] == "ok" and body["cpu"]["percent"] == pytest.approx(11.1, abs=0.1)
        assert body["cpu"]["window_s"] == 5.0 and body["mem"]["percent"] == 60.0
        t[0] -= 100                                   # amostra velha: stale, nunca valor velho como atual
        s.cpu_points[-1] = (time.time() - 60, 11.1, 5.0)
        assert client.get("/api/infra/live").json()["cpu_state"] == "stale"
        assert client.get("/api/infra/live").json()["cpu"] is None
    finally:
        traffic.SAMPLER = None
