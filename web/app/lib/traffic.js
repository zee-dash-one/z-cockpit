// Network traffic (pure, no DOM): rate text, axis scale, chart geometry, gaps, the card and the accessible summary.
// `rx_bps` / `tx_bps` from the API are BYTES per second. Nothing here invents a zero: missing data stays "sem dado".
import { sizeText, parseTs } from "./format.js";

export const WINDOWS = Object.freeze([
  { id: "15m", label: "15 min", ms: 15 * 60e3 },
  { id: "1h", label: "1 h", ms: 3600e3 },
  { id: "24h", label: "24 h", ms: 24 * 3600e3 },
  { id: "7d", label: "7 d", ms: 7 * 86400e3 },
]);
export const GAP_FACTOR = 3; // a gap between two points above 3x the interval breaks the line (same rule as the server)
export const WINDOW_KEY = "cockpit.infra.traffic.window";

const isNum = (v) => typeof v === "number" && Number.isFinite(v);

export function windowOf(id) { return WINDOWS.find((w) => w.id === id) || WINDOWS[0]; }

/** Window id from storage (or an injected storage), falling back to 15m for anything unknown. */
export function readWindow(storage) {
  try { return windowOf(storage && storage.getItem(WINDOW_KEY)).id; } catch (_) { return WINDOWS[0].id; }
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
    cur.push([pad.l + ((t - t0) / (t1 - t0)) * iw, pad.t + ih - (Math.min(v, max) / max) * ih]);
    prevT = t;
  }
  return out;
}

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
  const { max, ticks } = niceScale(peak);
  const o = { intervalS: (block && block.interval_s) || 5, t0, t1, max, ...geom };
  return { max, ticks, t0, t1, empty: visible.length === 0, rx: segments(pts, { ...o, field: "rx_bps" }), tx: segments(pts, { ...o, field: "tx_bps" }) };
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
