// Central refresh scheduler (pure: every browser dependency is injected through `env`, so tests use fake clocks).
//
// One scheduler per active view. It runs `fetch` while the screen is on show (visible tab, online, active route),
// chains setTimeout (never setInterval, never two requests in flight), aborts a request when the screen stops
// being shown, drops late answers, backs off after errors and skips a cycle while the user is busy.
import { REFRESH } from "./config.js";

/** Interval actually used: never below the floor. */
export function effectiveInterval(ms, cfg = REFRESH) {
  const n = Number(ms);
  return Math.max(cfg.floorMs, Number.isFinite(n) && n > 0 ? n : cfg.slowMs);
}

/** Delay after `failures` consecutive failures: the backoff table (capped at its last entry), never below the interval. */
export function backoffDelay(failures, intervalMs, rand = Math.random, cfg = REFRESH) {
  const table = cfg.backoffMs;
  const base = table[Math.min(Math.max(failures, 1) - 1, table.length - 1)];
  const cap = table[table.length - 1];
  const wanted = Math.min(Math.max(base, intervalMs), Math.max(cap, intervalMs));
  const jitter = 1 + (rand() * 2 - 1) * cfg.jitter;
  return Math.max(cfg.floorMs, Math.round(wanted * jitter));
}

const isAbort = (err) => !!err && (err.name === "AbortError" || err.code === 20);

/**
 * opts: { intervalMs, fetch(signal) -> Promise<data>, onData(data, { force }), onError(err, { delayMs, failures }), onState(state), env }
 * env:  { now(), setTimeout(fn, ms), clearTimeout(id), isVisible(), isOnline(), isActive(), isBusy(), random(), AbortController }
 * state: { kind: "live"|"paused"|"error"|"idle", reason, nextAt, failures, lastOkAt }
 * onData may return false to say "not applied" (the user became busy while the answer was in flight): the result is dropped.
 */
export function createScheduler(opts) {
  const env = opts.env;
  const intervalMs = effectiveInterval(opts.intervalMs, opts.config);
  const cfg = opts.config || REFRESH;
  let timer = null;
  let nextAt = null;
  let ctrl = null;
  let seq = 0;
  let inflight = false;
  let failures = 0;
  let lastOkAt = null;
  let destroyed = false;
  let kind = "idle";
  let reason = "";

  const emit = (k, r = "") => {
    kind = k; reason = r;
    if (opts.onState) opts.onState(snapshot());
  };
  const snapshot = () => ({ kind, reason, nextAt, failures, lastOkAt, inflight, intervalMs });
  const pauseReason = () => (!env.isVisible() ? "aba oculta" : !env.isOnline() ? "sem rede" : "outra tela");
  const canRun = () => !destroyed && env.isVisible() && env.isOnline() && env.isActive();

  function clear() {
    if (timer !== null) env.clearTimeout(timer);
    timer = null;
    nextAt = null;
  }
  function schedule(delay) {
    clear();
    nextAt = env.now() + delay;
    timer = env.setTimeout(tick, delay);
  }
  function abort() {
    seq += 1; // an answer that arrives later belongs to an older sequence and is dropped
    if (ctrl) { try { ctrl.abort(); } catch (_) { /* already aborted */ } }
    ctrl = null;
    inflight = false;
  }
  function pause() {
    clear();
    abort();
    emit("paused", pauseReason());
  }

  function tick() {
    timer = null;
    nextAt = null;
    if (destroyed) return;
    if (!canRun()) { pause(); return; }
    if (env.isBusy()) { schedule(intervalMs); return; } // user is typing / a dialog is open: try again next time
    run(false);
  }

  function run(force) {
    abort();
    const my = ++seq;
    ctrl = new env.AbortController();
    inflight = true;
    clear();
    let p;
    try { p = Promise.resolve(opts.fetch(ctrl.signal)); } catch (err) { p = Promise.reject(err); }
    p.then((data) => {
      if (my !== seq || destroyed) return;
      inflight = false;
      ctrl = null;
      if (!canRun()) { pause(); return; }
      const applied = opts.onData ? opts.onData(data, { force }) : true;
      if (applied === false) { schedule(intervalMs); return; }
      failures = 0;
      lastOkAt = env.now();
      emit("live");
      schedule(intervalMs);
    }, (err) => {
      if (my !== seq || destroyed) return;
      inflight = false;
      ctrl = null;
      if (isAbort(err)) return;
      failures += 1;
      const delayMs = backoffDelay(failures, intervalMs, env.random, cfg);
      schedule(delayMs);
      if (opts.onError) opts.onError(err, { delayMs, failures });
      emit("error", String(err && err.message || err));
    });
  }

  return {
    /** The first load was just done by the caller: count it as fresh and start the cycle after one interval. */
    markFresh() {
      if (destroyed) return;
      failures = 0;
      lastOkAt = env.now();
      if (canRun()) { schedule(intervalMs); emit("live"); } else pause();
    },
    /** Visibility, online or route changed: stop at once when not on show; otherwise fetch now if the data is older than the interval. */
    notify() {
      if (destroyed) return;
      if (!canRun()) { pause(); return; }
      if (timer !== null || inflight) return; // already cycling
      const age = lastOkAt === null ? Infinity : env.now() - lastOkAt;
      if (age >= intervalMs) { if (env.isBusy()) schedule(intervalMs); else run(false); }
      else schedule(intervalMs - age);
    },
    /** Fetch now (after a write): replaces anything in flight and ignores "busy". */
    trigger() {
      if (destroyed) return;
      if (!canRun()) { pause(); return; }
      run(true);
    },
    stop() { clear(); abort(); emit("idle"); },
    destroy() { destroyed = true; clear(); abort(); },
    state: snapshot,
  };
}

/** Browser wiring of `env`, kept here so app.js stays small. */
export function browserEnv({ isActive, isBusy }) {
  return {
    now: () => Date.now(),
    setTimeout: (fn, ms) => window.setTimeout(fn, ms),
    clearTimeout: (id) => window.clearTimeout(id),
    isVisible: () => document.visibilityState === "visible",
    isOnline: () => navigator.onLine !== false,
    isActive,
    isBusy,
    random: Math.random,
    AbortController,
  };
}
