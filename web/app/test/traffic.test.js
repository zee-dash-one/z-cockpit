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

import * as T from "../lib/traffic.js";
const B0 = Date.parse("2026-12-04T12:00:00Z");
const P = (s, rx, tx) => ({ ts: new Date(B0 + s * 1000).toISOString(), rx_bps: rx, tx_bps: tx });

test("renderTime lags 15 s; serverNow follows the server clock", () => {
  assert.equal(T.renderTime(100000), 85000);
  assert.equal(T.serverNow(1000, 5000, 7500), 3500);
  assert.equal(T.serverNow(1000, 5000, 4000), 1000);
});

test("interpolateAt: linear between points, exact on a point, null outside and across a gap", () => {
  const pts = [P(0, 100, 10), P(5, 200, 20), P(60, 300, 30)];
  assert.deepEqual(T.interpolateAt(pts, B0 + 2500), { rx_bps: 150, tx_bps: 15 });
  assert.deepEqual(T.interpolateAt(pts, B0 + 5000), { rx_bps: 200, tx_bps: 20 });
  assert.equal(T.interpolateAt(pts, B0 + 30000), null);
  assert.equal(T.interpolateAt(pts, B0 - 1), null);
  assert.equal(T.interpolateAt(pts, B0 + 61000), null);
  assert.equal(T.interpolateAt([P(0, null, 10), P(5, 20, 20)], B0 + 2500).rx_bps, null);
});

test("windowPoints/animModel: sliding window with interpolated edges, gap still breaks the line", () => {
  const pts = [P(0, 0, 0), P(5, 50, 5), P(10, 100, 10), P(100, 100, 10), P(105, 100, 10)];
  const wp = T.windowPoints(pts, B0 + 2500, B0 + 7500, 5);
  assert.deepEqual(wp.map((p) => p.rx_bps), [25, 50, 75]);
  const g = { w: 100, h: 50 };
  const m = T.animModel({ points: pts }, { window: "30s", interval_s: 5 }, g, B0 + 105000);
  assert.equal(m.rx.length, 1); // only the points after the gap are inside the 30 s window
  const m2 = T.animModel({ points: pts }, { window: "15m", interval_s: 5 }, g, B0 + 105000);
  assert.equal(m2.rx.length, 2);
  assert.equal(m2.cur.rx_bps, 100);
});

test("windows: 30 s and 5 min are cut from the 15 min fetch; animated only the short ones; labels per scale", () => {
  assert.equal(T.windowOf("30s").fetch, "15m");
  assert.equal(T.windowOf("5m").fetch, "15m");
  assert.equal(T.windowOf("1h").fetch, "1h");
  assert.deepEqual(["30s", "5m", "15m", "1h", "24h", "7d"].map(T.isAnimated), [true, true, true, true, false, false]);
  assert.deepEqual(T.axisLabels("30s", true).map((l) => l.text), ["-45 s", "-30 s", "-15 s"]);
  assert.deepEqual(T.axisLabels("5m", true).map((l) => l.text), ["-5 min 15 s", "-2 min 45 s", "-15 s"]);
  assert.deepEqual(T.axisLabels("24h", false).map((l) => l.text), ["-24 h", "-12 h", "agora"]);
  const pts = [P(0, 1, 1), P(10, 3, 5), P(20, 5, 9)];
  assert.deepEqual(T.windowStats(pts.slice(1)).avg, { rx: 4, tx: 7 });
});

test("statItems: icons list with spoken words and 'sem dado'", () => {
  const it = T.statItems({ rx_bps: 1536, tx_bps: 0 }, { rx: 2048, tx: null }, { rx: 1, tx: 2 });
  assert.equal(it.length, 6);
  assert.equal(it[0].word, "entrada atual");
  assert.equal(it[0].text, "1,50 KB/s");
  assert.equal(it[3].word, "pico de saída");
  assert.equal(it[3].text, "sem dado");
  assert.equal(it[5].word, "média de saída");
  assert.ok(T.iconShapes("peak", "rx").length === 2 && T.iconShapes("now", "tx").length === 1);
});

test("createLoop: one interval, only while visible and with live entries; dead entries are dropped", () => {
  let vis = true, ids = 0; const live = new Set();
  const env = { setInterval: () => { live.add(++ids); return ids; }, clearInterval: (i) => live.delete(i), isVisible: () => vis };
  const loop = T.createLoop(env);
  let alive = true, draws = 0;
  loop.add({ alive: () => alive, draw: () => { draws++; } });
  loop.add({ alive: () => true, draw: () => {} });
  assert.equal(live.size, 1);
  assert.equal(draws, 1);
  vis = false; loop.tick();
  assert.equal(live.size, 0);
  vis = true; loop.sync();
  assert.equal(live.size, 1);
  alive = false; loop.tick();
  assert.equal(loop.size(), 1);
  loop.clear();
  assert.equal(live.size, 0);
});

test("segments mirror: up grows toward the top, down toward the bottom of the zero line", () => {
  const o = { field: "rx_bps", intervalS: 5, t0: B0, t1: B0 + 10000, w: 100, h: 100, max: 100, pad: { t: 0, b: 0 } };
  const pts = [P(0, 0, 0), P(10, 100, 100)];
  assert.deepEqual(T.segments(pts, { ...o, mirror: "up" })[0].map((p) => p[1]), [50, 0]);
  assert.deepEqual(T.segments(pts, { ...o, mirror: "down" })[0].map((p) => p[1]), [50, 100]);
});

test("areaD closes each segment on the baseline; single points make no area", () => {
  assert.equal(T.areaD([[[0, 10], [5, 20]], [[9, 9]]], 30), "M0 30L0 10L5 20L5 30Z");
});

test("niceScale ceiling follows 1/2/5 x 10^n", () => {
  for (const [v, m] of [[0.9, 1], [1.1, 2], [3, 5], [6, 10], [12, 20], [30, 50], [70, 100], [4000, 5000]]) {
    const r = T.niceScale(v);
    if (v < 1000) assert.equal(r.max, m, String(v));
  }
  assert.equal(T.niceScale(1500).max, 2048);
});

test("heldPeak: rises at once, decays slowly, never below the need", () => {
  let st = T.heldPeak(null, 100, 0);
  assert.equal(st.h, 100);
  st = T.heldPeak(st, 10, 15000);
  assert.equal(st.h, 55);
  assert.equal(T.heldPeak(st, 10, 15000 + 40000).h, 10);
  assert.equal(T.heldPeak(st, 500, 16000).h, 500);
});

test("peaksOf: highest per direction, null without data", () => {
  assert.deepEqual(T.peaksOf([P(0, 5, 9), P(5, 7, null)]), { rx: 7, tx: 9 });
  assert.deepEqual(T.peaksOf([]), { rx: null, tx: null });
});
