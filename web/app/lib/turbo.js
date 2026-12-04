// Turbo Watcher: pure helpers (no DOM, no timers, no fetch), covered by web/app/test/turbo.test.js.
// The server sends real 200 ms points; nothing here invents data: lines only join consecutive real points, a gap (missing second or a
// null value) breaks the line, and "no data" is never drawn as zero.
import { sizeText } from "./format.js";

export const INTERVAL_MS = 200;      // real points are 200 ms apart
export const GAP_MS = 600;           // 3 intervals: further apart than this, no line and no interpolation across
export const DELAY_MS = 800;         // fixed display delay: real points always exist on both sides of the drawn right edge
export const CAP = 1500;             // the server ring holds 5 min at 200 ms
export const SCALES = [
  { id: "30s", label: "30 s", ms: 30000, ticks: [[0, "-30 s"], [1 / 3, "-20 s"], [2 / 3, "-10 s"], [1, "agora"]] },
  { id: "2m", label: "2 min", ms: 120000, ticks: [[0, "-2 min"], [0.25, "-90 s"], [0.5, "-1 min"], [0.75, "-30 s"], [1, "agora"]] },
  { id: "5m", label: "5 min", ms: 300000, ticks: [[0, "-5 min"], [0.2, "-4 min"], [0.4, "-3 min"], [0.6, "-2 min"], [0.8, "-1 min"], [1, "agora"]] },
];
export const DEFAULT_SCALE = "30s";
export const scaleOf = (id) => SCALES.find((s) => s.id === id) || SCALES[0];

const num = (v) => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null);

/** One API point -> { ts, ifaces: { name: {rx, tx} | null }, cpu, mem } or null when the timestamp is unusable. */
export function normPoint(p) {
  if (!p || typeof p.ts !== "number" || !Number.isFinite(p.ts) || p.ts <= 0) return null;
  const ifaces = Object.create(null); // interface names are keys: a hostile name like __proto__ stays plain data
  const src = p.ifaces && typeof p.ifaces === "object" ? p.ifaces : {};
  for (const name of Object.keys(src)) {
    const v = src[name];
    const rx = v ? num(v.rx_bps) : null, tx = v ? num(v.tx_bps) : null;
    ifaces[name] = rx === null && tx === null ? null : { rx, tx };
  }
  return { ts: p.ts, ifaces, cpu: p.cpu_percent === undefined ? null : pct(p.cpu_percent), mem: p.mem_used_percent === undefined ? null : pct(p.mem_used_percent) };
}
const pct = (v) => (typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 100 ? v : null);

export function createStore(cap = CAP) { return { pts: [], cap, lastTs: 0 }; }

/** Merges API points into the store: ordered by ts, one point per ts (a repeated ts is dropped), at most `cap` kept (oldest go first).
 * Returns how many were added. `lastTs` is the `since` for the next request. */
export function applyPoints(store, incoming) {
  let added = 0;
  const list = (Array.isArray(incoming) ? incoming : []).map(normPoint).filter(Boolean).sort((a, b) => a.ts - b.ts);
  for (const p of list) {
    const pts = store.pts, n = pts.length;
    if (n === 0 || p.ts > pts[n - 1].ts) { pts.push(p); added += 1; continue; }
    const i = lowerBound(pts, p.ts);
    if (pts[i] && pts[i].ts === p.ts) continue;
    pts.splice(i, 0, p);
    added += 1;
  }
  if (store.pts.length > store.cap) store.pts.splice(0, store.pts.length - store.cap);
  store.lastTs = store.pts.length ? store.pts[store.pts.length - 1].ts : store.lastTs;
  return added;
}

/** First index whose ts >= t. */
export function lowerBound(pts, t) {
  let lo = 0, hi = pts.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (pts[mid].ts < t) lo = mid + 1; else hi = mid; }
  return lo;
}

// ---------------------------------------------------------------- time <-> x (the same mapping for drawing and for the pointer)

/** geo = { t0, t1, x0, x1 }: the instant t0 sits at x0 and t1 at x1 (CSS px inside the canvas). */
export function timeToX(t, geo) { return geo.x0 + ((t - geo.t0) / (geo.t1 - geo.t0)) * (geo.x1 - geo.x0); }
export function xToTime(x, geo) { return geo.t0 + ((x - geo.x0) / (geo.x1 - geo.x0)) * (geo.t1 - geo.t0); }

/** Sliding window ending at `edge`. */
export const windowFor = (edge, scaleMs) => ({ t0: edge - scaleMs, t1: edge });

/** [lo, hi) of the points that touch [t0, t1], plus one neighbour on each side so a line enters and leaves the plot. */
export function visibleRange(pts, t0, t1) {
  const lo = Math.max(0, lowerBound(pts, t0) - 1);
  const hi = Math.min(pts.length, lowerBound(pts, t1) + 1);
  return [lo, Math.max(lo, hi)];
}

/** Do two consecutive real points get a line between them? Only when close in time and both carry a value. */
export function joins(prevTs, ts, a, b) {
  return a !== null && b !== null && ts - prevTs <= GAP_MS;
}

/** Marker stride: draw a marker on every k-th real point so markers never touch (px between points -> k). */
export function markerStride(pxPerPoint, minGap = 6) {
  if (!(pxPerPoint > 0)) return 1;
  return Math.max(1, Math.ceil(minGap / pxPerPoint));
}

/** Linear value at instant t between the two real neighbours; null when t is outside the data or the neighbours are a gap apart (>3 intervals)
 * or one of them has no value: nothing is interpolated across a gap. `get(point)` picks the number (or null). */
export function interpolateAt(pts, t, get) {
  const i = lowerBound(pts, t);
  if (pts[i] && pts[i].ts === t) return get(pts[i]);
  const a = pts[i - 1], b = pts[i];
  if (!a || !b || b.ts - a.ts > GAP_MS) return null;
  const va = get(a), vb = get(b);
  if (va === null || vb === null) return null;
  return va + ((vb - va) * (t - a.ts)) / (b.ts - a.ts);
}

/** The compact server body ({ cols: { ts[], rx{name[]}, tx{name[]}, cpu[], mem[] } }) -> point objects for applyPoints. Ragged or hostile columns are cut to the ts length. */
export function parseCols(data) {
  const c = data && typeof data === "object" ? data.cols : null;
  if (!c || !Array.isArray(c.ts)) return [];
  const names = new Set([...Object.keys(c.rx && typeof c.rx === "object" ? c.rx : {}), ...Object.keys(c.tx && typeof c.tx === "object" ? c.tx : {})]);
  const at = (arr, i) => (Array.isArray(arr) ? (arr[i] === undefined ? null : arr[i]) : null);
  const out = [];
  for (let i = 0; i < c.ts.length; i++) {
    const ifaces = Object.create(null);
    for (const n of names) ifaces[n] = { rx_bps: at(c.rx && c.rx[n], i), tx_bps: at(c.tx && c.tx[n], i) };
    out.push({ ts: c.ts[i], ifaces, cpu_percent: at(c.cpu, i), mem_used_percent: at(c.mem, i) });
  }
  return out;
}

/** Nearest real point to instant t, within `maxMs`; -1 when there is none (a gap is not filled in). */
export function nearest(pts, t, maxMs = INTERVAL_MS * 0.6) {
  if (!pts.length) return -1;
  const i = lowerBound(pts, t);
  let best = -1, bd = Infinity;
  for (const j of [i - 1, i]) if (pts[j] && Math.abs(pts[j].ts - t) < bd) { bd = Math.abs(pts[j].ts - t); best = j; }
  return bd <= maxMs ? best : -1;
}

/** Arrow-key move: previous/next real point from index i (clamped); -1 start means "newest". */
export function stepIndex(pts, i, dir) {
  if (!pts.length) return -1;
  if (i < 0) return pts.length - 1;
  return Math.min(pts.length - 1, Math.max(0, i + dir));
}

// ---------------------------------------------------------------- right edge of the window: continuous, no jump on new points

/** The edge advances with the local monotonic clock; each new point only nudges the offset (smoothed), so the line never jumps back. */
export function createEdge(smooth = 0.2) {
  return {
    offset: null, lastTs: 0,
    observe(ts, perfNow) {
      if (ts <= this.lastTs) return;
      this.lastTs = ts;
      const target = ts - perfNow;
      this.offset = this.offset === null || Math.abs(target - this.offset) > 5000 ? target : this.offset + (target - this.offset) * smooth;
    },
    /** Drawn right edge at local time `perfNow`: the estimated newest instant minus the fixed display delay, so the line is plain linear
     * interpolation between real points on both sides. Stale data stops scrolling (newest + 2 gaps). Reduced motion: the newest real point. */
    edge(perfNow, reduced = false, delay = DELAY_MS) {
      if (this.offset === null) return null;
      if (reduced) return this.lastTs;
      return Math.min(perfNow + this.offset, this.lastTs + GAP_MS * 2) - delay;
    },
  };
}

// ---------------------------------------------------------------- Y scale

const NICE = [1, 2, 5, 10];
/** Smallest 1/2/5 x 10^n that is >= m (m > 0). */
export function nice125(m) {
  if (!(m > 0)) return 1;
  const p = 10 ** Math.floor(Math.log10(m));
  for (const k of NICE) if (k * p >= m * (1 - 1e-12)) return k * p;
  return 10 * p;
}
export const MIN_CEIL = 100; // bytes/s: below this the axis would only show noise
/** Axis ceiling for a byte rate: 1/2/5 x 10^n in the unit the label will use (B, KB, MB...), never below MIN_CEIL. */
export function niceCeil(v) {
  if (!(v > MIN_CEIL)) return MIN_CEIL;
  let u = 1;
  while (v / u > 1000 && u < 1024 ** 4) u *= 1024;
  return nice125(v / u) * u;
}
/** Ceiling that rises at once and falls only after the lower target held for `holdMs`. Mutates `st` = { ceil, lowSince }. */
export function holdCeil(st, target, now, holdMs = 8000) {
  if (st.ceil === null || st.ceil === undefined || target >= st.ceil) { st.ceil = target; st.lowSince = null; return st.ceil; }
  if (st.lowSince === null || st.lowSince === undefined) st.lowSince = now;
  else if (now - st.lowSince >= holdMs) { st.ceil = target; st.lowSince = null; }
  return st.ceil;
}

// ---------------------------------------------------------------- text

const comma = (n, digits) => n.toFixed(digits).replace(".", ",");
/** { value: "4,6", unit: "KB/s" } for the big numbers; null when there is no number. */
export function rateParts(bps) {
  if (typeof bps !== "number" || !Number.isFinite(bps) || bps < 0) return null;
  if (bps < 1024) return { value: String(Math.round(bps)), unit: "B/s" };
  const units = ["KB", "MB", "GB", "TB"];
  let v = bps / 1024, i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i += 1; }
  return { value: comma(v, v >= 100 ? 0 : v >= 10 ? 1 : 2), unit: `${units[i]}/s` };
}
export function rateLabel(bps) { const p = rateParts(bps); return p ? `${p.value} ${p.unit}` : "sem dado"; }
export function pctParts(v) { return typeof v === "number" && Number.isFinite(v) ? { value: comma(v, v >= 99.95 ? 0 : 1), unit: "%" } : null; }
export function pctLabel(v) { const p = pctParts(v); return p ? `${p.value}${p.unit}` : "sem dado"; }
export const byteLabel = sizeText;

/** Peak of a series over [t0, t1] (null when no value). `get(point)` picks the number. */
export function peakOf(pts, t0, t1, get) {
  let m = null;
  for (let i = lowerBound(pts, t0); i < pts.length && pts[i].ts <= t1; i++) { const v = get(pts[i]); if (v !== null && (m === null || v > m)) m = v; }
  return m;
}

/** Short spoken summary for the canvas aria-label ("enp2s0: entrada 4,6 KB/s, saída 3,5 KB/s"); missing values say "sem dado". */
export function ifaceSummary(name, cur, scaleLabel) {
  const tail = scaleLabel ? `, últimos ${scaleLabel}` : "";
  return `${name}: entrada ${rateLabel(cur && cur.rx)}, saída ${rateLabel(cur && cur.tx)}${tail}`;
}
export const metricSummary = (word, v, scaleLabel) => `${word}: ${pctLabel(v)}${scaleLabel ? `, últimos ${scaleLabel}` : ""}`;

/** Clock text (24 h, local) for the tooltip. */
export function clockText(ts) {
  const d = new Date(ts);
  const p = (n) => String(n).padStart(2, "0");
  return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

// ---------------------------------------------------------------- state badge and fetch pacing

/** The seal at the top: 'live' | 'paused' | 'nodata' | 'warming' | 'unsupported'. */
export function badgeState({ paused, unsupported, status, lastTs, now, failures }) {
  if (unsupported) return { id: "unsupported", text: "Turbo ainda não disponível no servidor" };
  if (paused) return { id: "paused", text: "pausado" };
  const fresh = lastTs > 0 && now - lastTs <= 2000;
  if (fresh && !failures) return { id: "live", text: "ao vivo · 0,2 s · atraso 0,8 s" };
  if (!lastTs && !failures && status !== "off") return { id: "warming", text: "aquecendo…" };
  return { id: "nodata", text: "sem dado" };
}

/** Delay before the next request: 200 ms after the previous started (never overlapping, at least 10 ms of rest), doubling from 1 s up to 10 s after errors. */
export function nextDelay(failures, elapsedMs) {
  if (failures > 0) return Math.min(10000, 1000 * 2 ** (failures - 1));
  return Math.max(10, INTERVAL_MS - elapsedMs);
}
