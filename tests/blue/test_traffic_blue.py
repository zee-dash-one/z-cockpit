"""Tráfego de rede: parser dos contadores, anel, taxas, coletor, rota e faixa (azul)."""

from __future__ import annotations

import time
from datetime import timedelta

import pytest

from server import thresholds, traffic
from server.collectors import iso, trafego


def make_sys(root, **ifaces):
    """ifaces: nome=(rx, tx, fisica)."""
    for name, (rx, tx, phys) in ifaces.items():
        d = root / name
        (d / "statistics").mkdir(parents=True)
        (d / "statistics" / "rx_bytes").write_text(f"{rx}\n")
        (d / "statistics" / "tx_bytes").write_text(f"{tx}\n")
        if phys:
            (d / "device").mkdir()
    return root


def set_counters(root, name, rx, tx):
    (root / name / "statistics" / "rx_bytes").write_text(f"{rx}\n")
    (root / name / "statistics" / "tx_bytes").write_text(f"{tx}\n")


@pytest.fixture
def sysroot(tmp_path):
    return make_sys(tmp_path / "net", lo=(1, 1, False), enp2s0=(1000, 500, True), tailscale0=(10, 20, False),
                    docker0=(5, 5, False), **{"br-abc": (1, 1, False), "veth1": (1, 1, False)})


def test_read_counters_and_defaults(sysroot):
    assert traffic.read_counters("enp2s0", sysroot) == (1000, 500)
    assert traffic.default_names(sysroot) == ["enp2s0", "tailscale0"]
    assert traffic.kind_of("enp2s0", sysroot) == "physical"
    assert traffic.kind_of("tailscale0", sysroot) == "tailscale"


def test_missing_or_garbage_counter_is_none(sysroot):
    (sysroot / "enp2s0" / "statistics" / "rx_bytes").write_text("abc")
    assert traffic.read_counters("enp2s0", sysroot) is None
    assert traffic.read_counters("nope", sysroot) is None


def test_rate_normal_reset_gap_and_clock():
    assert traffic.rate((0, 0, 0), (5, 500, 100), 5) == (100.0, 20.0)
    assert traffic.rate((0, 100, 100), (5, 50, 500), 5) is None        # contador diminuiu
    assert traffic.rate((0, 0, 0), (16, 10, 10), 5) is None            # dt > 3x
    assert traffic.rate((0, 0, 0), (15, 10, 10), 5) is not None        # dt == 3x ainda vale
    assert traffic.rate((10, 0, 0), (10, 5, 5), 5) is None             # dt == 0
    assert traffic.rate((10, 0, 0), (5, 5, 5), 5) is None              # relógio voltou


def test_ring_drops_reset_without_spike_and_failure_is_not_zero():
    r = traffic.Ring(5)
    r.ingest(0, 0, 0)
    r.ingest(5, 500, 500)
    r.ingest(10, 10, 10)                       # reinício
    r.ingest(15, 60, 60)
    assert [p[0] for p in r.points] == [5, 15]
    assert r.points[1][1] == 10.0              # sem pico falso
    r.fail()
    assert r.unavailable and r.last is None
    r.ingest(20, 100, 100)
    assert not r.unavailable and len(r.points) == 2   # nada de ponto zero


def test_ring_limit():
    r = traffic.Ring(5, size=720)
    for i in range(800):
        r.ingest(i * 5, i * 100, i * 100)
    assert len(r.points) == 720
    assert r.points[-1][0] == 799 * 5


def test_name_validation_rejects_traversal():
    for bad in ("../etc", "a/b", "..", ".", "", "A", "x" * 16, "lo", "docker0", "br-1", "veth9", "a b", None, 5):
        assert not traffic.valid_name(bad), bad
    assert traffic.valid_name("enp2s0") and traffic.valid_name("tailscale0")


def test_sampler_tick_gap_and_unavailable(sysroot):
    t = [1000.0]
    s = traffic.Sampler(lambda: ["enp2s0", "tailscale0"], root=sysroot, clock=lambda: t[0])
    s.tick()
    set_counters(sysroot, "enp2s0", 6000, 1500)
    t[0] += 5
    s.tick()
    snap = s.snapshot()
    assert snap["enp2s0"]["points"][0][1:] == (1000.0, 200.0)
    assert snap["tailscale0"]["points"] == [] or snap["tailscale0"]["points"][0][1] == 0.0
    t[0] += 60                                  # processo parado: lacuna
    set_counters(sysroot, "enp2s0", 9000, 2500)
    s.tick()
    assert len(s.snapshot()["enp2s0"]["points"]) == 1
    (sysroot / "enp2s0" / "statistics" / "rx_bytes").unlink()
    t[0] += 5
    s.tick()
    assert s.snapshot()["enp2s0"]["unavailable"] is True


def test_series_from_rows_buckets_and_skips_reset():
    rows = [(0, 0, 0), (60, 6000, 600), (120, 12000, 1200), (180, 5, 5), (240, 605, 65)]
    pts = traffic.series_from_rows(rows, 120)
    assert pts[0] == (120, 100.0, 10.0)        # balde 0..120: pares 60 e 120 mas 120 cai no balde seguinte
    assert all(p[1] < 1000 for p in pts)        # o reset não virou pico


def test_collector_writes_and_skips_missing(conn, sysroot, now):
    res = trafego.run(conn, now=now, sources={"net_sys_root": sysroot})
    assert res.ok and res.items == 2
    assert conn.execute("SELECT COUNT(*) FROM net_traffic").fetchone()[0] == 2
    res = trafego.run(conn, now=now, sources={"net_sys_root": sysroot})     # mesmo ts: sem duplicar
    assert conn.execute("SELECT COUNT(*) FROM net_traffic").fetchone()[0] == 2


def test_collector_unavailable_without_interfaces(conn, tmp_path, now):
    assert trafego.run(conn, now=now, sources={"net_sys_root": tmp_path / "vazio"}).status == "unavailable"


def test_retention_drops_old_rows(conn, now):
    from server import collect
    conn.execute("INSERT INTO net_traffic VALUES ('enp2s0', ?, 1, 1)", (iso(now - timedelta(days=40)),))
    conn.execute("INSERT INTO net_traffic VALUES ('enp2s0', ?, 1, 1)", (iso(now - timedelta(days=1)),))
    conn.commit()
    collect.apply_retention(conn, now)
    assert conn.execute("SELECT COUNT(*) FROM net_traffic").fetchone()[0] == 1


def test_route_live_window(client, sysroot):
    t = [time.time() - 20]
    s = traffic.Sampler(lambda: ["enp2s0", "tailscale0"], root=sysroot, clock=lambda: t[0])
    traffic.SAMPLER = s
    try:
        s.tick()
        for i in range(1, 4):
            set_counters(sysroot, "enp2s0", 1000 + i * 5000, 500 + i * 500)
            t[0] += 5
            s.tick()
        r = client.get("/api/infra/traffic")
        assert r.status_code == 200
        body = r.json()
        enp = body["interfaces"][0]
        assert enp["kind"] == "physical" and enp["state"] == "ok" and len(enp["points"]) == 3
        assert enp["current"]["rx_bps"] == 1000.0 and enp["peak"]["tx_bps"] == 100.0
        assert enp["band"]["reason"] == "sem faixa" and enp["band"]["level"] == "unknown"
        assert body["interval_s"] == 5
        assert client.get("/api/infra/traffic?window=5y").status_code == 422
    finally:
        traffic.SAMPLER = None


def test_route_without_sampler_says_unknown_not_zero(client, conn, sysroot, monkeypatch):
    monkeypatch.setenv("COCKPIT_SYS_NET", str(sysroot))
    body = client.get("/api/infra/traffic").json()
    assert body["sampler"] is False
    for i in body["interfaces"]:
        assert i["state"] == "unknown" and i["points"] == [] and i["current"] is None and i["peak"]["rx_bps"] is None


def test_route_long_window_from_db(client, conn, sysroot, now, monkeypatch):
    monkeypatch.setenv("COCKPIT_SYS_NET", str(sysroot))
    base = time.time() - 600
    for i in range(6):
        ts = iso(__import__("datetime").datetime.fromtimestamp(base + i * 60, __import__("datetime").timezone.utc))
        conn.execute("INSERT INTO net_traffic VALUES ('enp2s0', ?, ?, ?)", (ts, i * 6000, i * 600))
    conn.commit()
    for w in ("24h", "7d"):
        body = client.get(f"/api/infra/traffic?window={w}").json()
        enp = [i for i in body["interfaces"] if i["name"] == "enp2s0"][0]
        assert enp["points"] and enp["peak"]["rx_bps"] == pytest.approx(100.0, rel=0.01)


def test_traffic_band_levels(client):
    traffic.SAMPLER = None
    from server.api_traffic import _band
    th = thresholds.Traffic(out_warn_mbps=10, out_danger_mbps=50)
    mb = lambda m: {"tx_bps": m * 1e6 / 8}
    assert _band("physical", mb(5), th)["level"] == "green"
    assert _band("physical", mb(20), th)["level"] == "yellow"
    assert _band("physical", mb(80), th)["level"] == "red"
    assert _band("physical", None, th)["level"] == "unknown"
    assert _band("tailscale", mb(80), th)["reason"] == "sem faixa"
    assert _band("physical", mb(80), thresholds.Traffic())["reason"] == "sem faixa"


def test_threshold_traffic_default_absent_and_validation(client):
    eff = client.get("/api/settings/thresholds").json()["effective"]["traffic"]
    assert eff["out_warn_mbps"] is None and eff["out_danger_mbps"] is None
    r = client.put("/api/settings/thresholds", json={"traffic": {"out_warn_mbps": 100, "out_danger_mbps": 50}})
    assert r.status_code == 422
    r = client.put("/api/settings/thresholds", json={"traffic": {"out_warn_mbps": 50, "out_danger_mbps": 100}})
    assert r.status_code == 200, r.text
    assert client.get("/api/settings/thresholds").json()["effective"]["traffic"]["out_warn_mbps"] == 50


def test_interfaces_setting(client, sysroot, monkeypatch):
    monkeypatch.setenv("COCKPIT_SYS_NET", str(sysroot))
    assert client.get("/api/settings/traffic_interfaces").json()["interfaces"] == ["enp2s0", "tailscale0"]
    h = {}
    assert client.put("/api/settings/traffic_interfaces", json={"interfaces": ["../etc"]}, headers=h).status_code == 422
    assert client.put("/api/settings/traffic_interfaces", json={"interfaces": ["lo"]}, headers=h).status_code == 422
    r = client.put("/api/settings/traffic_interfaces", json={"interfaces": ["tailscale0", "ghost0"]}, headers=h)
    assert r.status_code == 200 and r.json()["interfaces"] == ["tailscale0"]
