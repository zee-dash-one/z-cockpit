import { test } from "node:test";
import assert from "node:assert/strict";
import { createScheduler, effectiveInterval, backoffDelay } from "../lib/refresh.js";
import { REFRESH } from "../lib/config.js";

// Fake clock + timers + environment.
function world(over = {}) {
  const w = {
    t: 0, timers: [], visible: true, online: true, active: true, busy: false, fetches: [], states: [], datas: [], errors: [],
    rand: 0.5,
  };
  w.env = {
    now: () => w.t,
    setTimeout: (fn, ms) => { const id = { fn, at: w.t + ms }; w.timers.push(id); return id; },
    clearTimeout: (id) => { w.timers = w.timers.filter((x) => x !== id); },
    isVisible: () => w.visible, isOnline: () => w.online, isActive: () => w.active, isBusy: () => w.busy,
    random: () => w.rand, AbortController,
  };
  // fetch: controllable promises
  w.fetch = (signal) => new Promise((resolve, reject) => {
    const call = { signal, resolve, reject, aborted: false };
    signal.addEventListener("abort", () => { call.aborted = true; reject(Object.assign(new Error("aborted"), { name: "AbortError" })); });
    w.fetches.push(call);
  });
  w.advance = async (ms) => {
    const end = w.t + ms;
    for (;;) {
      const next = w.timers.filter((x) => x.at <= end).sort((a, b) => a.at - b.at)[0];
      if (!next) break;
      w.timers = w.timers.filter((x) => x !== next);
      w.t = next.at;
      next.fn();
      await flush();
    }
    w.t = end;
  };
  w.make = (opts = {}) => createScheduler({ intervalMs: 5000, fetch: w.fetch, env: w.env,
    onData: (d, m) => { w.datas.push([d, m]); return opts.onData ? opts.onData(d, m) : true; },
    onError: (e, m) => w.errors.push([e.message, m]), onState: (s) => w.states.push(s.kind), ...opts });
  Object.assign(w, over);
  return w;
}
const flush = async () => { for (let i = 0; i < 5; i += 1) await Promise.resolve(); };
const ok = async (w, i, data = i) => { w.fetches[i].resolve(data); await flush(); };

test("effectiveInterval enforces the 2 s floor and defaults", () => {
  assert.equal(effectiveInterval(500), 2000);
  assert.equal(effectiveInterval(5000), 5000);
  assert.equal(effectiveInterval(undefined), REFRESH.slowMs);
  assert.equal(effectiveInterval(-3), REFRESH.slowMs);
  assert.equal(effectiveInterval(1999), 2000);
});

test("runs every 5 s while visible, one request per cycle", async () => {
  const w = world(); const s = w.make(); s.markFresh();
  await w.advance(4999); assert.equal(w.fetches.length, 0);
  await w.advance(1); assert.equal(w.fetches.length, 1);
  await ok(w, 0);
  await w.advance(5000); assert.equal(w.fetches.length, 2);
  await ok(w, 1);
  await w.advance(20000); assert.equal(w.fetches.length, 3, "the third is not answered, so no fourth stacks up");
  s.destroy();
});

test("measured cadence: about 4 cycles in 20 s", async () => {
  const w = world(); const s = w.make(); s.markFresh();
  for (let i = 0; i < 20; i += 1) { await w.advance(1000); if (w.fetches.length > w.datas.length) await ok(w, w.fetches.length - 1); }
  assert.equal(w.fetches.length, 4);
  s.destroy();
});

test("hidden tab: zero calls and no timers; coming back fetches at once when data is old", async () => {
  const w = world(); const s = w.make(); s.markFresh();
  w.visible = false; s.notify();
  assert.equal(w.timers.length, 0);
  await w.advance(60000); assert.equal(w.fetches.length, 0);
  assert.equal(w.states.at(-1), "paused");
  w.visible = true; s.notify();
  assert.equal(w.fetches.length, 1, "immediate fetch on return");
  await ok(w, 0);
  await w.advance(5000); assert.equal(w.fetches.length, 2, "then the normal cycle resumes (no burst)");
  s.destroy();
});

test("coming back when the data is still fresh waits for the rest of the interval", async () => {
  const w = world(); const s = w.make(); s.markFresh();
  await w.advance(2000);
  w.visible = false; s.notify(); w.visible = true; s.notify();
  assert.equal(w.fetches.length, 0);
  await w.advance(2999); assert.equal(w.fetches.length, 0);
  await w.advance(1); assert.equal(w.fetches.length, 1);
  s.destroy();
});

test("offline pauses like a hidden tab; online resumes with an immediate fetch", async () => {
  const w = world(); const s = w.make(); s.markFresh();
  w.online = false; s.notify(); await w.advance(30000);
  assert.equal(w.fetches.length, 0);
  w.online = true; s.notify(); assert.equal(w.fetches.length, 1);
  s.destroy();
});

test("hiding aborts the request in flight and drops its late answer", async () => {
  const w = world(); const s = w.make(); s.markFresh();
  await w.advance(5000); assert.equal(w.fetches.length, 1);
  w.visible = false; s.notify();
  assert.equal(w.fetches[0].aborted, true);
  w.fetches[0].resolve("late"); await flush();
  assert.equal(w.datas.length, 0);
  s.destroy();
});

test("route change: inactive route stops, destroy aborts, late answer is discarded", async () => {
  const w = world(); const s = w.make(); s.markFresh();
  await w.advance(5000);
  w.active = false; s.notify();
  assert.equal(w.fetches[0].aborted, true);
  s.destroy();
  w.fetches[0].resolve("late"); await flush();
  assert.equal(w.datas.length, 0);
  assert.equal(w.timers.length, 0, "destroy leaves no timers");
});

test("a slow fetch never stacks: no new request until it ends", async () => {
  const w = world(); const s = w.make(); s.markFresh();
  await w.advance(5000);
  await w.advance(60000);
  assert.equal(w.fetches.length, 1);
  await ok(w, 0);
  await w.advance(5000); assert.equal(w.fetches.length, 2);
  s.destroy();
});

test("errors back off 5, 10, 20, 40, 60, 60 s (±10%) and recover on the first success", async () => {
  const w = world({ rand: 0.5 }); const s = w.make(); s.markFresh();
  await w.advance(5000);
  const delays = [];
  for (let i = 0; i < 6; i += 1) {
    w.fetches[i].reject(new Error("down")); await flush();
    delays.push(w.errors.at(-1)[1].delayMs);
    await w.advance(delays.at(-1));
  }
  assert.deepEqual(delays, [5000, 10000, 20000, 40000, 60000, 60000]);
  assert.equal(w.states.at(-1), "error");
  await ok(w, 6);
  assert.equal(s.state().failures, 0);
  assert.equal(w.states.at(-1), "live");
  await w.advance(5000); assert.equal(w.fetches.length, 8, "back to the normal interval");
  s.destroy();
});

test("backoff jitter stays within ±10%", () => {
  for (const r of [0, 0.25, 0.5, 0.75, 0.999]) {
    const d = backoffDelay(3, 5000, () => r);
    assert.ok(d >= 18000 && d <= 22000, `${r} -> ${d}`);
  }
  assert.ok(backoffDelay(99, 5000, () => 1) <= 66000);
});

test("a slow view (30 s) never retries sooner than its interval", () => {
  assert.equal(backoffDelay(1, 30000, () => 0.5), 30000);
  assert.equal(backoffDelay(5, 30000, () => 0.5), 60000 > 30000 ? 60000 : 30000);
});

test("an open dialog or a dirty field skips the cycle and tries again one interval later", async () => {
  const w = world(); const s = w.make(); s.markFresh();
  w.busy = true;
  await w.advance(5000); assert.equal(w.fetches.length, 0);
  await w.advance(5000); assert.equal(w.fetches.length, 0);
  w.busy = false;
  await w.advance(5000); assert.equal(w.fetches.length, 1);
  s.destroy();
});

test("user becoming busy while the answer is in flight: result dropped (onData returns false)", async () => {
  const w = world(); const s = w.make({ onData: () => false }); s.markFresh();
  await w.advance(5000); await ok(w, 0);
  assert.equal(s.state().lastOkAt, 0, "not counted as a successful refresh");
  await w.advance(5000); assert.equal(w.fetches.length, 2);
  s.destroy();
});

test("trigger fetches now, even when busy, replacing anything in flight", async () => {
  const w = world(); const s = w.make(); s.markFresh();
  await w.advance(5000);
  w.busy = true;
  s.trigger();
  assert.equal(w.fetches.length, 2);
  assert.equal(w.fetches[0].aborted, true);
  await ok(w, 1, "fresh");
  assert.deepEqual(w.datas.at(-1), ["fresh", { force: true }]);
  s.destroy();
});

test("an interval below the floor is raised to 2 s", async () => {
  const w = world(); const s = w.make({ intervalMs: 100 }); s.markFresh();
  await w.advance(1999); assert.equal(w.fetches.length, 0);
  await w.advance(1); assert.equal(w.fetches.length, 1);
  s.destroy();
});

test("each view keeps its own interval", async () => {
  const w = world(); const fast = w.make({ intervalMs: 5000 }); fast.markFresh();
  const slow = createScheduler({ intervalMs: 30000, fetch: w.fetch, env: w.env, onData: () => true }); slow.markFresh();
  await w.advance(5000); assert.equal(w.fetches.length, 1);
  await w.advance(25000); assert.equal(w.fetches.length, 2, "fast awaiting an answer, slow fired at 30 s");
  fast.destroy(); slow.destroy();
});

test("destroy clears timers and stops everything", async () => {
  const w = world(); const s = w.make(); s.markFresh();
  assert.equal(w.timers.length, 1);
  s.destroy();
  assert.equal(w.timers.length, 0);
  s.notify(); s.trigger();
  assert.equal(w.fetches.length, 0);
});
