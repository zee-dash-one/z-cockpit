import { test } from "node:test";
import assert from "node:assert/strict";
import { livePercent, pickMetric, COLLECTOR_SUB, LIVE_SUB } from "../lib/live.js";
import { dashboardCards } from "../lib/infra-dash.js";

const ok = (cpu, mem) => ({ ok: true, data: { cpu: { percent: cpu, age_s: 2, window_s: 5 }, cpu_state: "ok", mem: { percent: mem }, mem_state: "ok" } });

test("live value wins when fresh; collector value (labelled) when the route is missing, failed or stale", () => {
  assert.deepEqual(pickMetric(ok(14, 50), "cpu", 92), { pct: 14, live: true, sub: LIVE_SUB });
  assert.deepEqual(pickMetric({ ok: false, error: { status: 404 } }, "cpu", 92), { pct: 92, live: false, sub: COLLECTOR_SUB });
  assert.deepEqual(pickMetric(undefined, "cpu", 92), { pct: 92, live: false, sub: COLLECTOR_SUB });
  const stale = { ok: true, data: { cpu: null, cpu_state: "stale" } };
  assert.equal(pickMetric(stale, "cpu", 92).live, false);
  assert.equal(pickMetric(stale, "cpu", null).pct, null);
});

test("never a zero for missing data; invalid percent is ignored", () => {
  assert.equal(livePercent({ ok: true, data: { cpu: { percent: 0 }, cpu_state: "unknown" } }, "cpu"), null);
  assert.equal(livePercent({ ok: true, data: { cpu: { percent: 150 }, cpu_state: "ok" } }, "cpu"), null);
  assert.equal(livePercent({ ok: true, data: { cpu: { percent: "9" }, cpu_state: "ok" } }, "cpu"), null);
  assert.equal(livePercent({ ok: true, data: { cpu: { percent: 0 }, cpu_state: "ok" } }, "cpu"), 0); // a real 0% reading is a reading
});

const infra = { ok: true, data: { host: { state: "ok", stale: false, cpu_percent: 92, mem_percent: 55, disks: {} }, services: {}, docker: {}, databases: null, quotas: [], certs: [], backups: [] } };
test("dashboard CPU card: live 5 s average, else collector with its label", () => {
  const withLive = dashboardCards({ infra, live: ok(14, 40) }).find((c) => c.id === "cpu");
  assert.equal(withLive.value, "14%");
  assert.equal(withLive.sub, LIVE_SUB);
  const fallback = dashboardCards({ infra, live: { ok: false, error: { status: 404 } } }).find((c) => c.id === "cpu");
  assert.equal(fallback.value, "92%");
  assert.equal(fallback.sub, COLLECTOR_SUB);
  const none = dashboardCards({ infra: { ok: true, data: { host: { state: "unknown" } } }, live: null }).find((c) => c.id === "cpu");
  assert.equal(none.value, "sem dado");
});
