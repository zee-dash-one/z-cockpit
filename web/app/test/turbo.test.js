import { test } from "node:test";
import assert from "node:assert/strict";
import { createStore, applyPoints, normPoint, timeToX, xToTime, windowFor, visibleRange, joins, markerStride, nearest, stepIndex, createEdge, nice125, niceCeil, holdCeil, MIN_CEIL, rateParts, rateLabel, pctLabel, ifaceSummary, badgeState, nextDelay, peakOf, clockText, GAP_MS, scaleOf } from "../lib/turbo.js";

const P = (ts, rx = 10, tx = 5, cpu = 1, mem = 2) => ({ ts, ifaces: { enp2s0: { rx_bps: rx, tx_bps: tx } }, cpu_percent: cpu, mem_used_percent: mem });

test("time <-> x round trip, both directions, across scales", () => {
  for (const ms of [30000, 120000, 300000]) {
    const geo = { ...windowFor(1_700_000_000_000, ms), x0: 52.5, x1: 913.25 };
    for (const x of [52.5, 100, 333.3, 913.25]) assert.ok(Math.abs(timeToX(xToTime(x, geo), geo) - x) < 1e-3);
    for (const t of [geo.t0, geo.t0 + 1234, geo.t1]) assert.ok(Math.abs(xToTime(timeToX(t, geo), geo) - t) < 1e-3);
    assert.equal(timeToX(geo.t1, geo), 913.25);
    assert.equal(timeToX(geo.t0, geo), 52.5);
  }
});

test("sliding window and visible range keep one neighbour on each side", () => {
  const store = createStore();
  applyPoints(store, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((s) => P(s * 1000)));
  const w = windowFor(8000, 3000); // 5000..8000
  assert.deepEqual(visibleRange(store.pts, w.t0, w.t1), [3, 8]); // idx 4..7 + neighbours 3 and 8
  assert.deepEqual(visibleRange([], 0, 1), [0, 0]);
});

test("incremental apply: dedupe by ts, ordering, cap, since", () => {
  const s = createStore(5);
  assert.equal(applyPoints(s, [P(3000), P(1000), P(2000), P(2000)]), 3);
  assert.deepEqual(s.pts.map((p) => p.ts), [1000, 2000, 3000]);
  assert.equal(applyPoints(s, [P(3000), P(1500)]), 1);       // 3000 is a repeat; 1500 arrives late and is slotted in order
  assert.deepEqual(s.pts.map((p) => p.ts), [1000, 1500, 2000, 3000]);
  applyPoints(s, [P(4000), P(5000), P(6000)]);
  assert.deepEqual(s.pts.map((p) => p.ts), [1500, 2000, 3000, 4000, 5000, 6000].slice(1));
  assert.equal(s.lastTs, 6000);
  assert.equal(applyPoints(s, null), 0);
  assert.equal(applyPoints(s, [{ ts: "x" }, { ts: -1 }, null, {}]), 0);
});

test("normPoint: bad numbers become null (gap), never zero; hostile names are plain keys", () => {
  const p = normPoint({ ts: 5, ifaces: { a: { rx_bps: -1, tx_bps: "x" }, b: null, c: { rx_bps: 3, tx_bps: null } }, cpu_percent: 140, mem_used_percent: null });
  assert.equal(p.ifaces.a, null); assert.equal(p.ifaces.b, null); assert.deepEqual(p.ifaces.c, { rx: 3, tx: null });
  assert.equal(p.cpu, null); assert.equal(p.mem, null);
  assert.equal(normPoint({ ts: NaN }), null);
});

test("lines join only real neighbours: gap in time or null value breaks the line", () => {
  assert.equal(joins(1000, 2000, 1, 2), true);
  assert.equal(joins(1000, 1000 + GAP_MS, 1, 2), true);
  assert.equal(joins(1000, 1000 + GAP_MS + 1, 1, 2), false);
  assert.equal(joins(1000, 2000, null, 2), false);
  assert.equal(joins(1000, 2000, 0, 2), true); // a real zero is a value
});

test("markers: stride so they do not touch; nearest only within a real point", () => {
  assert.equal(markerStride(30), 1); assert.equal(markerStride(3), 2); assert.equal(markerStride(1), 6); assert.equal(markerStride(0), 1);
  const pts = [1000, 2000, 3000, 6000].map((t) => normPoint(P(t)));
  assert.equal(nearest(pts, 2100), 1);
  assert.equal(nearest(pts, 2600), 2);
  assert.equal(nearest(pts, 4500), -1);                 // inside a gap: no value invented
  assert.equal(nearest([], 1), -1);
  assert.equal(stepIndex(pts, -1, -1), 3); assert.equal(stepIndex(pts, 0, -1), 0); assert.equal(stepIndex(pts, 3, 1), 3); assert.equal(stepIndex(pts, 1, 1), 2);
});

test("edge advances continuously and a new point only nudges it", () => {
  const e = createEdge();
  assert.equal(e.edge(0), null);
  e.observe(10_000, 100);
  assert.equal(e.edge(100), 10_000);
  assert.equal(e.edge(600), 10_500);
  e.observe(11_000, 1_150);                // arrived 50 ms late: the edge gives back 10 ms, not 50
  assert.ok(Math.abs(e.edge(1_150) - 11_040) < 1);
  assert.equal(e.edge(99_999), 11_000 + GAP_MS * 2);   // stale: stops scrolling
  assert.equal(e.edge(5, true), 11_000);               // reduced motion: edge sits on the newest point
  e.observe(11_000, 9999); assert.equal(e.lastTs, 11_000);
});

test("nice ceiling 1/2/5 x 10^n in the label unit", () => {
  assert.equal(nice125(0.7), 1); assert.equal(nice125(1.1), 2); assert.equal(nice125(2.1), 5); assert.equal(nice125(5.1), 10); assert.equal(nice125(37), 50); assert.equal(nice125(200), 200);
  assert.equal(niceCeil(0), MIN_CEIL); assert.equal(niceCeil(99), MIN_CEIL);
  assert.equal(niceCeil(150), 200);
  assert.equal(niceCeil(1500), 2 * 1024);               // 1,46 KB -> 2 KB
  assert.equal(niceCeil(4.6 * 1024), 5 * 1024);
  assert.equal(niceCeil(30 * 1024 * 1024), 50 * 1024 * 1024);
  assert.ok(niceCeil(123456) >= 123456);
});

test("ceiling holds: up at once, down only after the hold", () => {
  const st = { ceil: null, lowSince: null };
  assert.equal(holdCeil(st, 200, 0), 200);
  assert.equal(holdCeil(st, 1000, 100), 1000);          // up at once
  assert.equal(holdCeil(st, 200, 200), 1000);           // down: waits
  assert.equal(holdCeil(st, 200, 7000), 1000);
  assert.equal(holdCeil(st, 500, 7500), 1000);          // still lower, still waiting (timer kept)
  assert.equal(holdCeil(st, 200, 8300), 200);           // held 8 s: falls
  holdCeil(st, 5000, 9000); holdCeil(st, 200, 9100); holdCeil(st, 5000, 9200);
  assert.equal(st.lowSince, null);                      // back up: timer cleared
});

test("formatting", () => {
  assert.deepEqual(rateParts(0), { value: "0", unit: "B/s" });
  assert.deepEqual(rateParts(4.6 * 1024), { value: "4,60", unit: "KB/s" });
  assert.deepEqual(rateParts(250 * 1024 * 1024), { value: "250", unit: "MB/s" });
  assert.equal(rateParts(null), null); assert.equal(rateParts(-1), null); assert.equal(rateLabel(undefined), "sem dado");
  assert.equal(pctLabel(14.26), "14,3%"); assert.equal(pctLabel(100), "100%"); assert.equal(pctLabel(null), "sem dado");
  assert.equal(ifaceSummary("enp2s0", { rx: 4710, tx: 3584 }, "30 s"), "enp2s0: entrada 4,60 KB/s, saída 3,50 KB/s, últimos 30 s");
  assert.match(ifaceSummary("x", null), /entrada sem dado, saída sem dado/);
  assert.match(clockText(0), /^\d\d:\d\d:\d\d$/);
});

test("peak over the window ignores gaps", () => {
  const pts = [P(1000, 5), P(2000, 50), P(3000, 7)].map(normPoint);
  assert.equal(peakOf(pts, 0, 2500, (p) => p.ifaces.enp2s0 && p.ifaces.enp2s0.rx), 50);
  assert.equal(peakOf(pts, 5000, 6000, (p) => p.cpu), null);
});

test("badge and pacing", () => {
  assert.equal(badgeState({ paused: false, unsupported: true }).id, "unsupported");
  assert.equal(badgeState({ paused: true, lastTs: 1, now: 2 }).text, "pausado");
  assert.equal(badgeState({ paused: false, lastTs: 9000, now: 10000, failures: 0 }).text, "ao vivo · 1 s");
  assert.equal(badgeState({ paused: false, lastTs: 0, now: 10000, failures: 0, status: "warming" }).text, "aquecendo…");
  assert.equal(badgeState({ paused: false, lastTs: 1000, now: 10000, failures: 0 }).id, "nodata");
  assert.equal(badgeState({ paused: false, lastTs: 9900, now: 10000, failures: 2 }).id, "nodata");
  assert.equal(nextDelay(0, 200), 800); assert.equal(nextDelay(0, 5000), 50);
  assert.equal(nextDelay(1, 0), 1000); assert.equal(nextDelay(3, 0), 4000); assert.equal(nextDelay(9, 0), 10000);
  assert.equal(scaleOf("zzz").id, "30s"); assert.equal(scaleOf("5m").ms, 300000);
});
