import { test } from "node:test";
import assert from "node:assert/strict";
import { rateText, niceScale, segments, pathD, chartModel, ifaceSummary, trafficCard, trafficError, readWindow, windowOf, bandText, mainIface } from "../lib/traffic.js";

const T0 = Date.parse("2026-12-04T12:00:00Z");
const pt = (s, rx, tx) => ({ ts: new Date(T0 + s * 1000).toISOString(), rx_bps: rx, tx_bps: tx });

test("rateText: bytes per second in readable units, never zero for missing", () => {
  assert.equal(rateText(0), "0 B/s");
  assert.equal(rateText(512), "512 B/s");
  assert.equal(rateText(1536), "1,50 KB/s");
  assert.equal(rateText(5 * 1024 * 1024), "5,00 MB/s");
  assert.equal(rateText(null), "sem dado");
  assert.equal(rateText(undefined), "sem dado");
  assert.equal(rateText(NaN), "sem dado");
  assert.equal(rateText(-1), "sem dado");
});

test("niceScale: round maximum above the value, 4 divisions, never 0", () => {
  for (const v of [0, null, 1, 700, 1500, 3000, 70000, 5e6, 3e9]) {
    const s = niceScale(v);
    assert.ok(s.max >= (v || 0), `${v}`);
    assert.ok(s.max > 0);
    assert.equal(s.ticks.length, 5);
    assert.equal(s.ticks[0], 0);
    assert.equal(s.ticks[4], s.max);
  }
  assert.equal(niceScale(1500).max, 2 * 1024);
  assert.equal(niceScale(900).max, 1024);
  assert.equal(niceScale(1023 * 1024).max, 1024 * 1024);
});

const geom = { w: 100, h: 50 };
test("segments: x/y in the box, high value at the top, clipped to max", () => {
  const s = segments([pt(0, 0, 0), pt(5, 10, 0), pt(10, 99, 0)], { field: "rx_bps", intervalS: 5, t0: T0, t1: T0 + 10000, max: 10, ...geom });
  assert.equal(s.length, 1);
  assert.deepEqual(s[0][0], [0, 50]);
  assert.deepEqual(s[0][1], [50, 0]);
  assert.deepEqual(s[0][2], [100, 0]); // clipped
});

test("segments: a gap above 3x the interval breaks the line", () => {
  const pts = [pt(0, 1, 1), pt(5, 1, 1), pt(10, 1, 1), pt(60, 1, 1), pt(65, 1, 1)];
  const s = segments(pts, { field: "rx_bps", intervalS: 5, t0: T0, t1: T0 + 65000, max: 2, ...geom });
  assert.deepEqual(s.map((x) => x.length), [3, 2]);
  const ok = segments([pt(0, 1, 1), pt(15, 1, 1)], { field: "rx_bps", intervalS: 5, t0: T0, t1: T0 + 15000, max: 2, ...geom });
  assert.equal(ok.length, 1); // exactly 3x still connects
});

test("segments: null/invalid values and out-of-window points break the line, never draw zero", () => {
  const pts = [pt(0, 1, 1), pt(5, null, 1), pt(10, 1, 1), { ts: "lixo", rx_bps: 1 }, pt(20, -3, 1), pt(25, 1, 1), pt(500, 1, 1)];
  const s = segments(pts, { field: "rx_bps", intervalS: 5, t0: T0, t1: T0 + 30000, max: 2, ...geom });
  assert.deepEqual(s.map((x) => x.length), [1, 1, 1]);
  assert.deepEqual(segments([], { field: "rx_bps", intervalS: 5, t0: T0, t1: T0 + 1, max: 1, ...geom }), []);
  assert.deepEqual(segments(null, { field: "rx_bps", intervalS: 5, t0: T0, t1: T0 + 1, max: 1, ...geom }), []);
});

test("pathD: separate subpaths per segment, lone point is a dot", () => {
  assert.equal(pathD([[[0, 1], [2, 3]], [[5, 5]]]), "M0 1L2 3M5 5h0.01");
  assert.equal(pathD([]), "");
});

test("chartModel: empty without points; axis from the data peak; window from the response", () => {
  const empty = chartModel({ points: [] }, { window: "15m", sampled_at: "2026-12-04T12:00:00Z", interval_s: 5 }, geom, T0);
  assert.equal(empty.empty, true);
  assert.deepEqual(empty.rx, []);
  const m = chartModel({ points: [pt(0, 3000, 100), pt(5, 1000, 200)] }, { window: "15m", sampled_at: new Date(T0 + 5000).toISOString(), interval_s: 5 }, geom, T0);
  assert.equal(m.empty, false);
  assert.ok(m.max >= 3000);
  assert.equal(m.t1 - m.t0, 15 * 60e3);
  assert.equal(m.rx.length, 1);
});

const iface = (over = {}) => ({ name: "enp2s0", label: "Física (enp2s0)", kind: "physical", state: "ok", points: [pt(0, 1, 1)], current: { rx_bps: 2048, tx_bps: 512, age_s: 2 }, peak: { rx_bps: 4096, tx_bps: 1024 }, ...over });

test("ifaceSummary: current and peak in text; unavailable/unknown never as zero", () => {
  assert.match(ifaceSummary(iface()), /agora entrada 2,00 KB\/s, saída 512 B\/s; pico entrada 4,00 KB\/s, saída 1,00 KB\/s/);
  const u = ifaceSummary(iface({ state: "unavailable", current: null, peak: { rx_bps: null, tx_bps: null } }));
  assert.match(u, /agora sem dado; pico sem dado \(leitura indisponível\)/);
  assert.equal(ifaceSummary(null), "sem dado");
});

test("trafficCard: arrows and values; error, 404 and no data say 'sem dado'", () => {
  const ok = trafficCard({ ok: true, data: { interfaces: [{ ...iface({ kind: "tailscale", name: "tailscale0", label: "Tailscale" }) }, iface()] } });
  assert.equal(ok.value, "↓ 2,00 KB/s · ↑ 512 B/s");
  assert.equal(ok.missing, false);
  assert.equal(ok.href, "#/infra/rede");
  assert.equal(trafficCard({ ok: false, error: { status: 404 } }).sub, "Tráfego ainda não disponível no servidor");
  const bad = trafficCard({ ok: false, error: { status: 500 } });
  assert.equal(bad.value, "sem dado");
  assert.equal(bad.missing, true);
  const unk = trafficCard({ ok: true, data: { interfaces: [iface({ state: "unknown", current: null })] } });
  assert.equal(unk.value, "sem dado");
  assert.equal(trafficCard({ ok: true, data: { interfaces: [] } }).value, "sem dado");
  assert.equal(trafficCard(null).missing, true);
});

test("trafficError, readWindow, bandText, mainIface", () => {
  assert.equal(trafficError({ error: { status: 404 } }), "Tráfego ainda não disponível no servidor");
  assert.equal(trafficError({ error: { status: 500 } }), "Tráfego indisponível");
  assert.equal(readWindow({ getItem: () => "7d" }), "7d");
  assert.equal(readWindow({ getItem: () => "../x" }), "15m");
  assert.equal(readWindow({ getItem: () => { throw new Error("x"); } }), "15m");
  assert.equal(readWindow(null), "15m");
  assert.equal(windowOf("zzz").id, "15m");
  assert.equal(bandText({ level: "unknown", reason: "sem faixa" }), "sem faixa");
  assert.equal(bandText(null), "sem faixa");
  assert.equal(bandText({ level: "red" }), "acima do perigo");
  assert.equal(mainIface([{ kind: "tailscale" }, { kind: "physical" }]).kind, "physical");
  assert.equal(mainIface([]), null);
});
