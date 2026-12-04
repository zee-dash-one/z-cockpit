// Network traffic (pure, no DOM): rate text, axis scale, chart geometry, gaps, the card and the accessible summary.
// `rx_bps` / `tx_bps` from the API are BYTES per second. Nothing here invents a zero: missing data stays "sem dado".
import { sizeText, parseTs } from "./format.js";

// `fetch` is the window asked from the API; 30 s and 5 min are cut on the client from the 15 min response (5 s points).
export const WINDOWS = Object.freeze([
  { id: "30s", label: "30 s", ms: 30e3, fetch: "15m", short: true },
  { id: "5m", label: "5 min", ms: 5 * 60e3, fetch: "15m", short: true },
  { id: "15m", label: "15 min", ms: 15 * 60e3, fetch: "15m", short: true },
  { id: "1h", label: "1 h", ms: 3600e3, fetch: "1h", short: true },
  { id: "24h", label: "24 h", ms: 24 * 3600e3, fetch: "24h" },
  { id: "7d", label: "7 d", ms: 7 * 86400e3, fetch: "7d" },
]);
export const GAP_FACTOR = 3; // a gap between two points above 3x the interval breaks the line (same rule as the server)
export const WINDOW_KEY = "cockpit.infra.traffic.window";

const isNum = (v) => typeof v === "number" && Number.isFinite(v);

export function windowOf(id) { return WINDOWS.find((w) => w.id === id) || WINDOWS.find((w) => w.id === "15m"); }

/** Window id from storage (or an injected storage), falling back to 15m for anything unknown. */
export function readWindow(storage) {
  try { return windowOf(storage && storage.getItem(WINDOW_KEY)).id; } catch (_) { return "15m"; }
}

/** 1536 -> "1,50 KB/s"; null/NaN/negative -> "sem dado". */
export function rateText(bytesPerS) {
  return isNum(bytesPerS) && bytesPerS >= 0 ? `${sizeText(bytesPerS)}/s` : "sem dado";
}

const STEPS = [1, 2, 5, 10, 20, 50, 100, 200, 500];

/** Axis maximum and ticks for a series maximum (bytes/s): { max, ticks } with 4 equal divisions, `max` >= value, never 0. */
export function niceScale(maxValue) {
  const v = isNum(maxValue) && maxValue > 0 ? maxValue : 1;
  let unit = 1;
  while (v / unit >= 1000 && unit < 1024 ** 4) unit *= 1024;
  const m = v / unit;
  const step = STEPS.find((s) => s >= m);
  const max = step === undefined ? unit * 1024 : step * unit;
  return { max, ticks: [0, 1, 2, 3, 4].map((i) => (max * i) / 4) };
}

/** Points -> polyline segments in pixels; a gap (> 3x interval), a missing/invalid value or a time outside [t0, t1] breaks the line.
 * opts: { field, intervalS, t0, t1 (epoch ms), w, h, max, pad: {l,r,t,b} } -> array of arrays of [x, y]. */
export function segments(points, opts) {
  const { field, intervalS, t0, t1, w, h, max } = opts;
  const pad = { l: 0, r: 0, t: 0, b: 0, ...(opts.pad || {}) };
  const iw = w - pad.l - pad.r, ih = h - pad.t - pad.b;
  const out = [];
  let cur = null, prevT = null;
  for (const p of points || []) {
    const t = parseTs(p && p.ts), v = p && p[field];
    if (t === null || !isNum(v) || v < 0 || t < t0 || t > t1) { cur = null; prevT = null; continue; }
    if (cur && prevT !== null && t - prevT > GAP_FACTOR * intervalS * 1000) cur = null;
    if (!cur) { cur = []; out.push(cur); }
    const frac = Math.min(v, max) / max;
    // mirror: zero line in the middle; "up" (entrada) grows toward the top, "down" (saida) toward the bottom
    const y = opts.mirror === "up" ? pad.t + ih / 2 - frac * (ih / 2) : opts.mirror === "down" ? pad.t + ih / 2 + frac * (ih / 2) : pad.t + ih - frac * ih;
    cur.push([pad.l + ((t - t0) / (t1 - t0)) * iw, y]);
    prevT = t;
  }
  return out;
}

/** x (viewBox units) -> instant (ms), with the SAME mapping `segments` uses to draw: g = { t0, t1, w, pad: {l, r} }. Clamped to the plot. */
export function xToTime(x, g) {
  const iw = g.w - g.pad.l - g.pad.r;
  return g.t0 + Math.min(1, Math.max(0, (x - g.pad.l) / iw)) * (g.t1 - g.t0);
}
/** Instant (ms) -> x in viewBox units (inverse of xToTime inside the plot). */
export function timeToX(t, g) {
  return g.pad.l + ((t - g.t0) / (g.t1 - g.t0)) * (g.w - g.pad.l - g.pad.r);
}
/** Left offset of a floating tooltip so it stays inside the card: follows the cursor, clamped to [0, wrapW - tipW]. */
export function clampTip(cursorPx, tipW, wrapW, gap = 12) {
  const right = cursorPx + gap;
  const left = right + tipW > wrapW ? cursorPx - gap - tipW : right;
  return Math.max(0, Math.min(Math.max(0, wrapW - tipW), left));
}

/** Closed filled shapes under each segment down/up to the baseline `y0` (the zero line). */
export function areaD(segs, y0) {
  const f = (n) => Math.round(n * 10) / 10;
  return segs.filter((g) => g.length > 1).map((g) => `M${f(g[0][0])} ${f(y0)}${g.map((p) => `L${f(p[0])} ${f(p[1])}`).join("")}L${f(g[g.length - 1][0])} ${f(y0)}Z`).join("");
}

/** Stable axis peak: rises at once, decays slowly (linear over `decayMs`). state {h, t} or null -> new state; the axis max is niceScale(state.h). */
export function heldPeak(state, needed, nowMs, decayMs = 30000) {
  const n = isNum(needed) && needed > 0 ? needed : 0;
  if (!state || n >= state.h) return { h: n, t: nowMs };
  const k = Math.min(1, Math.max(0, nowMs - state.t) / decayMs);
  return { h: state.h - (state.h - n) * k, t: nowMs };
}

/** Peak of each direction over the points: { rx, tx } (null when none). */
export function peaksOf(points) {
  const r = { rx: null, tx: null };
  for (const p of points || []) for (const [k, f] of [["rx", "rx_bps"], ["tx", "tx_bps"]]) if (isNum(p[f]) && p[f] >= 0 && (r[k] === null || p[f] > r[k])) r[k] = p[f];
  return r;
}

const mir = (geom, field) => (geom && geom.mirror ? (field === "rx_bps" ? "up" : "down") : undefined);

/** "M x y L x y ..." for the segments; a lone point becomes a dot-sized stroke. Numbers rounded to 1 decimal. */
export function pathD(segs) {
  const f = (n) => Math.round(n * 10) / 10;
  return segs.map((s) => (s.length === 1 ? `M${f(s[0][0])} ${f(s[0][1])}h0.01` : s.map((p, i) => `${i ? "L" : "M"}${f(p[0])} ${f(p[1])}`).join(""))).join("");
}

/** Everything the chart draws for one interface and window: { max, ticks, rx, tx, empty }. `block` = the response; `now` in ms. */
export function chartModel(iface, block, geom, now = Date.now()) {
  const win = windowOf(block && block.window);
  const t1 = parseTs(block && block.sampled_at) ?? now;
  const t0 = t1 - win.ms;
  const pts = (iface && iface.points) || [];
  const visible = pts.filter((p) => isNum(p.rx_bps) || isNum(p.tx_bps));
  const peak = Math.max(0, ...visible.map((p) => Math.max(isNum(p.rx_bps) ? p.rx_bps : 0, isNum(p.tx_bps) ? p.tx_bps : 0)));
  const { max, ticks } = geom && geom.maxOverride ? { max: geom.maxOverride, ticks: [] } : niceScale(peak);
  const o = { intervalS: (block && block.interval_s) || 5, t0, t1, max, ...geom };
  return { max, ticks, t0, t1, empty: visible.length === 0, peaks: peaksOf(visible), rx: segments(pts, { ...o, field: "rx_bps", mirror: mir(geom, "rx_bps") }), tx: segments(pts, { ...o, field: "tx_bps", mirror: mir(geom, "tx_bps") }) };
}

const fmtSpan = (ms) => (ms < 60e3 ? `${Math.round(ms / 1000)} s` : ms < 3600e3 ? `${Math.floor(ms / 60e3)} min${Math.round((ms % 60e3) / 1000) ? ` ${Math.round((ms % 60e3) / 1000)} s` : ""}` : ms <= 86400e3 ? `${Math.round(ms / 360e3) / 10} h`.replace(".", ",") : `${Math.round(ms / 8640e3) / 10} d`.replace(".", ","));

/** X axis labels (left, middle, right) for a window. Animated charts draw the instant `now - 15 s`, so their axis counts back from now:
 * 30 s -> "-45 s", "-30 s", "-15 s"; static ones end at "agora". -> [{ frac (0..1), text }] */
export function axisLabels(windowId, animated) {
  const ms = windowOf(windowId).ms, d = animated ? DELAY_MS : 0;
  const at = (back) => (back === 0 ? "agora" : `-${fmtSpan(back)}`);
  return [{ frac: 0, text: at(ms + d) }, { frac: 0.5, text: at(ms / 2 + d) }, { frac: 1, text: at(d) }];
}

/** Time label for the axis ends: "agora" at the right, "-15 min" at the left. */
export function windowStartLabel(windowId) { return `há ${windowOf(windowId).label}`; }

const STATE_WORD = { ok: "", stale: " (desatualizado)", unavailable: " (leitura indisponível)", unknown: " (sem dado ainda)" };

/** One interface as text for screen readers and the "values" line: current and peak, or "sem dado". */
export function ifaceSummary(iface) {
  if (!iface) return "sem dado";
  const live = iface.state === "ok" || iface.state === "stale";
  const cur = live && iface.current ? `agora entrada ${rateText(iface.current.rx_bps)}, saída ${rateText(iface.current.tx_bps)}` : "agora sem dado";
  const pk = iface.peak && isNum(iface.peak.rx_bps) ? `; pico entrada ${rateText(iface.peak.rx_bps)}, saída ${rateText(iface.peak.tx_bps)}` : "; pico sem dado";
  return `${iface.label || iface.name}: ${cur}${pk}${STATE_WORD[iface.state] || ""}`;
}

/** Chart description (aria-label): window plus every interface summary. */
export function chartLabel(iface, windowId) {
  return `Gráfico de tráfego, últimos ${windowOf(windowId).label}. ${ifaceSummary(iface)}.`;
}

/** Band text from `iface.band`: always says "sem faixa" when the user has none. */
export function bandText(band) {
  if (!band || band.level === "unknown") return band && band.reason && band.reason !== "sem faixa" ? band.reason : "sem faixa";
  return { green: "dentro da faixa", yellow: "acima do aviso", red: "acima do perigo" }[band.level] || "sem faixa";
}

/** First physical interface, else the first one. */
export function mainIface(list) {
  const l = Array.isArray(list) ? list : [];
  return l.find((i) => i.kind === "physical") || l[0] || null;
}

/** Dashboard card from the loadAll block of /api/infra/traffic. -> { id, label, value, sub, tone, href, missing, points, iface } */
export function trafficCard(block) {
  const base = { id: "traffic", label: "Tráfego", href: "#/infra/rede", tone: "neutral", missing: true, points: [], iface: null, value: "sem dado" };
  if (!block || !block.ok) {
    const notFound = block && block.error && block.error.status === 404;
    return { ...base, sub: notFound ? "Tráfego ainda não disponível no servidor" : "indisponível" };
  }
  const iface = mainIface(block.data && block.data.interfaces);
  if (!iface) return { ...base, sub: "nenhuma interface" };
  const live = (iface.state === "ok" || iface.state === "stale") && iface.current;
  if (!live) return { ...base, iface, points: iface.points || [], sub: iface.state === "unavailable" ? "leitura indisponível" : "sem dado ainda" };
  return { ...base, missing: false, iface, points: iface.points || [], value: `↓ ${rateText(iface.current.rx_bps)} · ↑ ${rateText(iface.current.tx_bps)}`,
    sub: `${iface.label || iface.name}${iface.state === "stale" ? " · desatualizado" : ""}` };
}

/** Message for the Rede section when the load failed: 404 means an API that was not restarted yet. */
export function trafficError(block) {
  if (block && block.error && block.error.status === 404) return "Tráfego ainda não disponível no servidor";
  return "Tráfego indisponível";
}

// ---------------------------------------------------------------- animation (pure)
// The browser still fetches every 5 s. The chart is drawn every 500 ms at a target time 15 s in the past, interpolating
// linearly between the real points, so real points always exist on both sides of the drawn instant.
export const DELAY_MS = 15000;
export const FRAME_MS = 500;
export const DELAY_NOTE = "exibindo com 15 s de atraso";

/** Only short windows are animated; 24 h and 7 d just redraw on each fetch. */
export function isAnimated(windowId) { return !!windowOf(windowId).short && WINDOWS.some((w) => w.id === windowId); }

/** The instant that is drawn: `nowMs` minus the delay. */
export function renderTime(nowMs, delayMs = DELAY_MS) { return nowMs - delayMs; }

/** Server clock estimate: `sampled_at` of the response plus the time elapsed in this browser since it arrived (no clock skew). */
export function serverNow(sampledAtMs, arrivedAtMs, nowMs) { return sampledAtMs + Math.max(0, nowMs - arrivedAtMs); }

const lerp = (a, b, f) => a + (b - a) * f;

/** Values at instant `t` (ms) by linear interpolation between the two real points around it: { rx_bps, tx_bps } (each number or null).
 * null when `t` is outside the data or the two points are further apart than 3x the interval (a gap is never bridged). */
export function interpolateAt(points, t, intervalS = 5) {
  let a = null;
  for (const p of points || []) {
    const tp = parseTs(p && p.ts);
    if (tp === null) continue;
    if (tp === t) return { rx_bps: isNum(p.rx_bps) ? p.rx_bps : null, tx_bps: isNum(p.tx_bps) ? p.tx_bps : null };
    if (tp < t) { a = { p, t: tp }; continue; }
    if (!a || tp - a.t > GAP_FACTOR * intervalS * 1000) return null;
    const f = (t - a.t) / (tp - a.t);
    const one = (k) => (isNum(a.p[k]) && isNum(p[k]) ? lerp(a.p[k], p[k], f) : null);
    return { rx_bps: one("rx_bps"), tx_bps: one("tx_bps") };
  }
  return null;
}

/** Points of the sliding window (t0, t1]: an interpolated edge at t0, the real points inside, an interpolated edge at t1. ISO `ts`. */
export function windowPoints(points, t0, t1, intervalS = 5) {
  const iso = (t) => new Date(t).toISOString();
  const out = [];
  const edge = (t) => { const v = interpolateAt(points, t, intervalS); if (v) out.push({ ts: iso(t), ...v }); };
  edge(t0);
  for (const p of points || []) { const t = parseTs(p && p.ts); if (t !== null && t > t0 && t < t1) out.push(p); }
  edge(t1);
  return out;
}

/** Chart model for the instant `t1` (the sliding window is [t1 - window, t1]). Scale from the peak of all points, so it does not jump per frame.
 * -> { max, ticks, t0, t1, empty, rx, tx, cur } where `cur` = interpolated values at t1 (or null). */
export function animModel(iface, block, geom, t1, scalePeak) {
  const win = windowOf(block && block.window);
  const intervalS = (block && block.interval_s) || 5;
  const t0 = t1 - win.ms;
  const pts = (iface && iface.points) || [];
  const inWin = pts.filter((p) => { const t = parseTs(p && p.ts); return t !== null && t >= t0 && t <= t1; });
  const peak = Math.max(0, ...inWin.map((p) => Math.max(isNum(p.rx_bps) ? p.rx_bps : 0, isNum(p.tx_bps) ? p.tx_bps : 0)));
  const { max, ticks } = niceScale(isNum(scalePeak) ? Math.max(scalePeak, peak) : peak);
  const wp = windowPoints(pts, t0, t1, intervalS);
  const o = { intervalS, t0, t1, max, ...geom };
  return { max, ticks, t0, t1, empty: !inWin.some((p) => isNum(p.rx_bps) || isNum(p.tx_bps)), peak, peaks: peaksOf(inWin), rx: segments(wp, { ...o, field: "rx_bps", mirror: mir(geom, "rx_bps") }), tx: segments(wp, { ...o, field: "tx_bps", mirror: mir(geom, "tx_bps") }), cur: interpolateAt(pts, t1, intervalS) };
}

/** Peak and average of each direction over the points (ignores missing values): { peak: {rx, tx}, avg: {rx, tx} } with nulls when there is no value. */
export function windowStats(points) {
  const r = { peak: { rx: null, tx: null }, avg: { rx: null, tx: null } };
  for (const [k, f] of [["rx", "rx_bps"], ["tx", "tx_bps"]]) {
    const v = (points || []).map((p) => p && p[f]).filter((x) => isNum(x) && x >= 0);
    if (v.length) { r.peak[k] = Math.max(...v); r.avg[k] = v.reduce((a, b) => a + b, 0) / v.length; }
  }
  return r;
}

const KIND_WORD = { now: "atual", peak: "pico", avg: "média" };
const DIR_WORD = { rx: "entrada", tx: "saída" };

/** The compact list beside the chart: current, peak and average for rx/tx. `cur` {rx_bps, tx_bps} or null; `peak`/`avg` {rx, tx}.
 * Each item: { key, kind, dir, arrow, word (accessible: "pico de entrada"), text ("1,50 KB/s" or "sem dado") }. */
export function statItems(cur, peak, avg) {
  const val = { now: { rx: cur && cur.rx_bps, tx: cur && cur.tx_bps }, peak: peak || {}, avg: avg || {} };
  const out = [];
  for (const kind of ["now", "peak", "avg"]) for (const dir of ["rx", "tx"]) {
    const word = kind === "now" ? `${DIR_WORD[dir]} atual` : `${KIND_WORD[kind]} de ${DIR_WORD[dir]}`;
    out.push({ key: `${kind}-${dir}`, kind, dir, arrow: dir === "rx" ? "↓" : "↑", word, text: rateText(val[kind][dir]) });
  }
  return out;
}

/** Icon shapes on a 14x14 box: a triangle for the direction (down = entrada, up = saída) plus a marker for peak (bar on top) or average (wave). */
export function iconShapes(kind, dir) {
  const tri = kind === "now" ? (dir === "rx" ? "M3 3h8L7 11z" : "M3 11h8L7 3z") : (dir === "rx" ? "M3.5 5.5h7L7 12z" : "M3.5 12h7L7 5.5z");
  const shapes = [{ d: tri, fill: true }];
  if (kind === "peak") shapes.push({ d: "M2 1.5h10", fill: false });
  if (kind === "avg") shapes.push({ d: "M1.5 3.5q1.4-1.6 2.8 0t2.8 0t2.8 0t2.8 0", fill: false });
  return shapes;
}

/** Shared timer for every animated chart: one interval, running only while there is an entry and the tab is visible.
 * env: { setInterval, clearInterval, isVisible }. Entry: { alive() -> bool, draw(), skip?() -> bool }. A dead entry is dropped on the next tick. */
export function createLoop(env, frameMs = FRAME_MS) {
  const entries = new Set();
  let id = null;
  const stop = () => { if (id !== null) { env.clearInterval(id); id = null; } };
  const tick = () => {
    if (!env.isVisible()) { stop(); return; }
    for (const e of [...entries]) {
      if (!e.alive()) { entries.delete(e); if (e.dispose) e.dispose(); continue; }
      if (e.skip && e.skip()) continue;
      try { e.draw(); } catch (_) { entries.delete(e); if (e.dispose) e.dispose(); }
    }
    if (!entries.size) stop();
  };
  const sync = () => {
    if (entries.size && env.isVisible()) { if (id === null) { id = env.setInterval(tick, frameMs); tick(); } } else stop();
  };
  return { add(e) { entries.add(e); sync(); }, sync, tick, size: () => entries.size, running: () => id !== null, clear() { entries.clear(); stop(); } };
}
