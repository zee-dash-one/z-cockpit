// Traffic widgets (DOM): the line chart for the Rede tab and the sparkline for the dashboard card.
// Built with createElementNS and setAttribute/text nodes only: API data never goes through innerHTML.
// Entrada (↓) is a solid line, saida (↑) is dashed, and the legend repeats it in words: colour is never the only cue.
import { clean, h } from "./dom.js";
import { WINDOWS, WINDOW_KEY, chartModel, chartLabel, ifaceSummary, pathD, rateText, windowStartLabel, bandText } from "./traffic.js";
import { parseTs } from "./format.js";

const NS = "http://www.w3.org/2000/svg";
const GEOM = { w: 720, h: 240, pad: { l: 74, r: 12, t: 12, b: 26 } };

function s(tag, attrs, ...children) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined && v !== false) el.setAttribute(k, clean(v));
  for (const c of children.flat(Infinity)) if (c !== null && c !== undefined && c !== false) el.appendChild(typeof c === "object" ? c : document.createTextNode(clean(c)));
  return el;
}

const SERIES = [
  { key: "rx", field: "rx_bps", word: "Entrada", arrow: "↓", cls: "tr-rx", dash: null },
  { key: "tx", field: "tx_bps", word: "Saída", arrow: "↑", cls: "tr-tx", dash: "7 4" },
];

/** Legend: a short line sample per series (same dash as the chart) plus the words. */
export function legend() {
  return h("ul", { class: "tr-legend", "aria-label": "Legenda do gráfico" }, SERIES.map((x) => h("li", null,
    s("svg", { class: "tr-legend__sample", width: 28, height: 10, viewBox: "0 0 28 10", "aria-hidden": "true" },
      s("line", { x1: 1, y1: 5, x2: 27, y2: 5, class: x.cls, "stroke-dasharray": x.dash, "stroke-width": 2.5, "stroke-linecap": "round" })),
    `${x.arrow} ${x.word}${x.dash ? " (tracejada)" : " (contínua)"}`)));
}

/** Window picker: pressed state in aria-pressed, choice kept in sessionStorage, `onPick(id)` redraws/reloads. */
export function windowPicker(current, onPick, storage) {
  return h("div", { class: "tr-windows", role: "group", "aria-label": "Janela do gráfico de tráfego" },
    WINDOWS.map((w) => h("button", { type: "button", class: "z-btn z-btn--sm tr-win", "aria-pressed": w.id === current ? "true" : "false", "data-window": w.id,
      onclick: () => { try { storage && storage.setItem(WINDOW_KEY, w.id); } catch (_) { /* private mode */ } onPick(w.id); } }, w.label)));
}

function tickLabel(v) { return rateText(v); }

/** The full chart for one interface. `block` is the API response (window, sampled_at, interval_s). */
export function trafficChart(iface, block, now = Date.now()) {
  const m = chartModel(iface, block, GEOM, now);
  const { w, h: H, pad } = GEOM;
  const y = (v) => pad.t + (H - pad.t - pad.b) - (v / m.max) * (H - pad.t - pad.b);
  const grid = m.ticks.map((t) => s("g", null,
    s("line", { x1: pad.l, x2: w - pad.r, y1: y(t), y2: y(t), class: t === 0 ? "tr-axis" : "tr-grid" }),
    s("text", { x: pad.l - 6, y: y(t) + 4, "text-anchor": "end", class: "tr-tick" }, tickLabel(t))));
  const lines = SERIES.map((x) => (m[x.key].length ? s("path", { d: pathD(m[x.key]), class: `tr-line ${x.cls}`, fill: "none", "stroke-dasharray": x.dash, "data-series": x.key }) : null));
  const tip = h("div", { class: "tr-tip", "aria-hidden": "true" }, "Passe o mouse ou use as setas para ver os valores.");
  const svg = s("svg", { class: "tr-chart", viewBox: `0 0 ${w} ${H}`, role: "img", "aria-label": chartLabel(iface, block && block.window), tabindex: 0, focusable: "true", "data-empty": m.empty ? "1" : null },
    s("title", null, chartLabel(iface, block && block.window)),
    grid, lines,
    s("text", { x: pad.l, y: H - 6, class: "tr-tick" }, windowStartLabel(block && block.window)),
    s("text", { x: w - pad.r, y: H - 6, "text-anchor": "end", class: "tr-tick" }, "agora"),
    m.empty ? s("text", { x: (w + pad.l) / 2, y: H / 2, "text-anchor": "middle", class: "tr-empty" }, "sem dado nesta janela") : null);
  const pts = ((iface && iface.points) || []).filter((p) => parseTs(p.ts) !== null);
  const show = (i) => {
    const p = pts[Math.max(0, Math.min(pts.length - 1, i))];
    if (!p) return;
    const when = new Date(parseTs(p.ts)).toLocaleString("pt-BR", { hour12: false });
    tip.textContent = `${when} · ↓ ${rateText(p.rx_bps)} · ↑ ${rateText(p.tx_bps)}`;
  };
  let at = pts.length - 1;
  svg.addEventListener("mousemove", (ev) => {
    const r = svg.getBoundingClientRect();
    if (!r.width || !pts.length) return;
    const frac = Math.min(1, Math.max(0, ((ev.clientX - r.left) / r.width) * w - pad.l) / (w - pad.l - pad.r));
    const t = m.t0 + frac * (m.t1 - m.t0);
    let best = 0;
    pts.forEach((p, i) => { if (Math.abs(parseTs(p.ts) - t) < Math.abs(parseTs(pts[best].ts) - t)) best = i; });
    at = best; show(at);
  });
  svg.addEventListener("focus", () => show(at));
  svg.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowLeft") { at = Math.max(0, at - 1); show(at); ev.preventDefault(); }
    else if (ev.key === "ArrowRight") { at = Math.min(pts.length - 1, at + 1); show(at); ev.preventDefault(); }
  });
  return h("div", { class: "tr-wrap" }, svg, tip);
}

/** One interface block for the Rede tab: heading, values as text (also the screen-reader summary), chart. */
export function trafficPanel(iface, block) {
  return h("section", { class: "tr-iface", "data-iface": iface.name, "aria-label": `Tráfego de ${iface.label || iface.name}` },
    h("h3", { class: "tr-iface__title" }, iface.label || iface.name),
    h("p", { class: "tr-values" }, ifaceSummary(iface)),
    h("p", { class: "app-sub" }, `Faixa de saída: ${bandText(iface.band)}`),
    trafficChart(iface, block));
}

/** Dashboard sparkline: both lines over the last 15 minutes, no axes; decorative (the card text carries the values). */
export function sparkline(points, block, now = Date.now()) {
  const g = { w: 160, h: 36, pad: { l: 1, r: 1, t: 2, b: 2 } };
  const m = chartModel({ points }, { ...(block || {}), window: "15m" }, g, now);
  return s("svg", { class: "tr-spark", viewBox: `0 0 ${g.w} ${g.h}`, "aria-hidden": "true", preserveAspectRatio: "none" },
    SERIES.map((x) => (m[x.key].length ? s("path", { d: pathD(m[x.key]), class: `tr-line ${x.cls}`, fill: "none", "stroke-dasharray": x.dash, "vector-effect": "non-scaling-stroke" }) : null)));
}
