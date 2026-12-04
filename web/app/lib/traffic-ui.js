// Traffic widgets (DOM): the line chart for the Rede tab and the sparkline for the dashboard card.
// Built with createElementNS and setAttribute/text nodes only: API data never goes through innerHTML.
// Entrada (↓) is a solid line, saida (↑) is dashed, and the legend repeats it in words: colour is never the only cue.
import { clean, h } from "./dom.js";
import { WINDOWS, WINDOW_KEY, chartModel, chartLabel, ifaceSummary, pathD, rateText, windowStartLabel, bandText, axisLabels, areaD, heldPeak, interpolateAt, animModel, isAnimated, windowOf, renderTime, serverNow, windowStats, statItems, iconShapes, createLoop } from "./traffic.js";
import { parseTs } from "./format.js";

const NS = "http://www.w3.org/2000/svg";
const GEOM = { w: 320, h: 170, pad: { l: 58, r: 6, t: 8, b: 20 } };

function s(tag, attrs, ...children) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined && v !== false) el.setAttribute(k, clean(v));
  for (const c of children.flat(Infinity)) if (c !== null && c !== undefined && c !== false) el.appendChild(typeof c === "object" ? c : document.createTextNode(clean(c)));
  return el;
}

const SERIES = [
  { key: "rx", field: "rx_bps", word: "Entrada", arrow: "↓", cls: "tr-rx", dash: null },
  { key: "tx", field: "tx_bps", word: "Saída", arrow: "↑", cls: "tr-tx", dash: null },
];

/** Legend: a short line sample per series (same dash as the chart) plus the words. */
export function legend() {
  return h("ul", { class: "tr-legend", "aria-label": "Legenda do gráfico" }, SERIES.map((x) => h("li", null,
    s("svg", { class: "tr-legend__sample", width: 28, height: 10, viewBox: "0 0 28 10", "aria-hidden": "true" },
      s("line", { x1: 1, y1: 5, x2: 27, y2: 5, class: x.cls, "stroke-width": 1.4 })),
    `${x.arrow} ${x.word} (${x.key === "rx" ? "acima" : "abaixo"} do zero)`)));
}

/** Window picker: pressed state in aria-pressed, choice kept in sessionStorage, `onPick(id)` redraws/reloads. */
export function windowPicker(current, onPick, storage) {
  return h("div", { class: "tr-windows", role: "group", "aria-label": "Janela do gráfico de tráfego" },
    WINDOWS.map((w) => h("button", { type: "button", class: `z-btn z-btn--sm tr-win${w.id === "24h" ? " tr-win--sep" : ""}`, "aria-pressed": w.id === current ? "true" : "false", "data-window": w.id,
      onclick: () => { try { storage && storage.setItem(WINDOW_KEY, w.id); } catch (_) { /* private mode */ } onPick(w.id); } }, w.label)));
}

const held = new Map(); // per interface+window: the held axis peak, so a redraw after a fetch does not reset the scale

/** The mirrored chart for one interface: entrada (down arrow) above the zero line, saida (up arrow) below, thin lines over translucent areas.
 * `block` is the API response (window, sampled_at, interval_s). Animated: `wrap.trFrame(serverNowMs)` rewrites only attributes. */
export function trafficChart(iface, block, now = Date.now(), opts = {}) {
  const animate = !!opts.animate && isAnimated(block && block.window);
  const G = { ...GEOM, mirror: true };
  const { w, h: H, pad } = G;
  const ih = H - pad.t - pad.b, y0 = pad.t + ih / 2;
  const key = `${iface && iface.name}|${block && block.window}`;
  const model = (t) => {
    if (animate) {
      const first = animModel(iface, block, G, renderTime(t));
      const st = heldPeak(held.get(key) || null, first.peak, t);
      held.set(key, st);
      return st.h > first.peak ? animModel(iface, block, G, renderTime(t), st.h) : first;
    }
    return chartModel(iface, block, G, t);
  };
  let m = model(now);
  const yUp = (v) => y0 - (v / m.max) * (ih / 2), yDn = (v) => y0 + (v / m.max) * (ih / 2);
  const grid = s("g", { "data-part": "grid" });
  const ylabels = [];
  const yTicks = [[-1, "tx"], [-0.5, null], [0, "zero"], [0.5, null], [1, "rx"]];
  for (const [f, role] of yTicks) {
    grid.appendChild(s("line", { x1: pad.l, x2: w - pad.r, y1: y0 - f * (ih / 2), y2: y0 - f * (ih / 2), class: f === 0 ? "tr-axis" : "tr-grid" }));
    if (role) { const t = s("text", { x: pad.l - 5, y: y0 - f * (ih / 2) + 3.5, "text-anchor": "end", class: "tr-tick" }); ylabels.push([f, t]); grid.appendChild(t); }
  }
  const setScale = () => ylabels.forEach(([f, t]) => { const txt = f === 0 ? "0" : rateText(Math.abs(f) * m.max); if (t.textContent !== txt) t.textContent = txt; });
  setScale();
  const areas = SERIES.map((x) => s("path", { class: `tr-area ${x.cls}`, "data-area": x.key, "fill-opacity": 0.18, stroke: "none" }));
  const lines = SERIES.map((x) => s("path", { class: `tr-line ${x.cls}`, fill: "none", "vector-effect": "non-scaling-stroke", "data-series": x.key }));
  const peakLines = SERIES.map((x) => s("line", { class: `tr-peak ${x.cls}`, "vector-effect": "non-scaling-stroke", "data-peak": x.key, "stroke-dasharray": "1 3", visibility: "hidden" }));
  const peakText = SERIES.map((x) => s("text", { class: "tr-tick tr-peaktext", "text-anchor": "start", "data-peaktext": x.key }));
  const dots = SERIES.map((x) => s("circle", { r: 2.6, class: `tr-dot ${x.cls}`, "data-dot": x.key, visibility: "hidden" }));
  const nowText = SERIES.map((x) => s("text", { class: "tr-nowtext", "text-anchor": "end", "data-now": x.key }));
  const cursor = s("line", { class: "tr-cursor", y1: pad.t, y2: H - pad.b, visibility: "hidden", "vector-effect": "non-scaling-stroke" });
  const tip = h("div", { class: "tr-tip", "aria-hidden": "true" }, "Passe o mouse ou use as setas para ver os valores.");
  const label = chartLabel(iface, block && block.window);
  const svg = s("svg", { class: "tr-chart", viewBox: `0 0 ${w} ${H}`, role: "img", "aria-label": label, tabindex: 0, focusable: "true", "data-empty": m.empty ? "1" : null, "data-mirror": "1" },
    s("title", null, label), grid, areas, lines, peakLines, peakText, cursor, dots, nowText,
    s("text", { x: pad.l + 3, y: pad.t + 9, class: "tr-side tr-rx-fill" }, "▼"),
    s("text", { x: pad.l + 3, y: H - pad.b - 3, class: "tr-side tr-tx-fill" }, "▲"),
    axisLabels(block && block.window, animate).map((l) => s("text", { x: pad.l + l.frac * (w - pad.l - pad.r), y: H - 6, "text-anchor": l.frac === 0 ? "start" : l.frac === 1 ? "end" : "middle", class: "tr-tick", "data-axis": l.frac }, l.text)),
    m.empty ? s("text", { x: (w + pad.l) / 2, y: y0 - 6, "text-anchor": "middle", class: "tr-empty" }, "sem dado nesta janela") : null);

  const setText = (el, txt) => { if (el.textContent !== txt) el.textContent = txt; };
  const paint = (cur) => {
    SERIES.forEach((x, i) => {
      const dir = x.key === "rx" ? yUp : yDn;
      const d = pathD(m[x.key]);
      lines[i].setAttribute("d", d);
      areas[i].setAttribute("d", areaD(m[x.key], y0));
      const pk = m.peaks && m.peaks[x.key];
      if (pk > 0) {
        peakLines[i].setAttribute("x1", pad.l); peakLines[i].setAttribute("x2", w - pad.r);
        peakLines[i].setAttribute("y1", dir(pk)); peakLines[i].setAttribute("y2", dir(pk)); peakLines[i].setAttribute("visibility", "visible");
        peakText[i].setAttribute("x", pad.l + 14); peakText[i].setAttribute("y", dir(pk) + (x.key === "rx" ? -2.5 : 9));
        setText(peakText[i], `pico ${rateText(pk)}`);
      } else { peakLines[i].setAttribute("visibility", "hidden"); setText(peakText[i], ""); }
      const v = cur && cur[x.field];
      if (typeof v === "number" && Number.isFinite(v)) {
        dots[i].setAttribute("cx", w - pad.r); dots[i].setAttribute("cy", dir(Math.min(v, m.max))); dots[i].setAttribute("visibility", "visible");
        nowText[i].setAttribute("x", w - pad.r - 5); nowText[i].setAttribute("y", dir(Math.min(v, m.max)) + (x.key === "rx" ? -6 : 13));
        setText(nowText[i], rateText(v));
      } else { dots[i].setAttribute("visibility", "hidden"); setText(nowText[i], ""); }
    });
    setScale();
  };
  const last = ((iface && iface.points) || []).filter((p) => parseTs(p.ts) !== null).slice(-1)[0];
  paint(animate ? m.cur : (last ? { rx_bps: last.rx_bps, tx_bps: last.tx_bps } : null));

  // hover / keyboard: vertical line plus the interpolated values at that instant
  const pts = ((iface && iface.points) || []).filter((p) => parseTs(p.ts) !== null);
  let frac = 1;
  const showAt = (fr) => {
    frac = Math.min(1, Math.max(0, fr));
    const x = pad.l + frac * (w - pad.l - pad.r);
    cursor.setAttribute("x1", x); cursor.setAttribute("x2", x); cursor.setAttribute("visibility", "visible");
    const t = m.t0 + frac * (m.t1 - m.t0);
    const v = interpolateAt(pts, t, (block && block.interval_s) || 5);
    const when = new Date(t).toLocaleString("pt-BR", { hour12: false });
    tip.textContent = v ? `${when} · ↓ ${rateText(v.rx_bps)} · ↑ ${rateText(v.tx_bps)}` : `${when} · sem dado`;
  };
  svg.addEventListener("mousemove", (ev) => {
    const r = svg.getBoundingClientRect();
    if (r.width) showAt((((ev.clientX - r.left) / r.width) * w - pad.l) / (w - pad.l - pad.r));
  });
  svg.addEventListener("mouseleave", () => { cursor.setAttribute("visibility", "hidden"); });
  svg.addEventListener("focus", () => showAt(frac));
  svg.addEventListener("blur", () => cursor.setAttribute("visibility", "hidden"));
  svg.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowLeft") { showAt(frac - 0.05); ev.preventDefault(); }
    else if (ev.key === "ArrowRight") { showAt(frac + 0.05); ev.preventDefault(); }
  });
  const wrap = h("div", { class: "tr-wrap" }, svg, tip);
  // Animated frame: slides the window by rewriting attributes of the existing nodes (no new SVG nodes, so focus and hover stay).
  wrap.trFrame = (t) => { m = model(t); paint(m.cur); return m.cur; };
  wrap.trSvg = svg;
  return wrap;
}

const loop = createLoop({ setInterval: (f, ms) => setInterval(f, ms), clearInterval: (id) => clearInterval(id), isVisible: () => document.visibilityState === "visible" });
if (typeof document !== "undefined" && document.addEventListener) document.addEventListener("visibilitychange", () => loop.sync());
export const animationLoop = loop;

function icon(kind, dir) {
  return s("svg", { class: `tr-ico tr-ico--${dir}`, width: 14, height: 14, viewBox: "0 0 14 14", "aria-hidden": "true", focusable: "false" },
    iconShapes(kind, dir).map((p) => s("path", p.fill ? { d: p.d, fill: "currentColor" } : { d: p.d, fill: "none", stroke: "currentColor", "stroke-width": 1.5, "stroke-linecap": "round" })));
}

/** The compact list: icon + value per item; the words are in title/aria-label (and in the hidden summary of the panel). */
function statList(items) {
  const refs = new Map();
  const ul = h("ul", { class: "tr-stats", "aria-label": "Valores resumidos" }, items.map((it) => {
    const val = h("span", { class: "tr-stat__val" }, it.text);
    refs.set(it.key, val);
    return h("li", { class: "tr-stat", "data-stat": it.key, title: it.word, "aria-label": `${it.word}: ${it.text}` }, icon(it.kind, it.dir), val);
  }));
  return { ul, refs };
}

/** One interface block for the Rede tab: heading, chart with the compact list beside it. `opts.animate`: redraw the sliding window every 500 ms
 * (15 min and 1 h only). The "current" values follow the interpolated point of the drawn instant (15 s behind); without it, the last real point. */
export function trafficPanel(iface, block, opts = {}) {
  const arrivedAt = opts.now ?? Date.now();
  const sampled = parseTs(block && block.sampled_at) ?? arrivedAt;
  const animate = !!opts.animate && isAnimated(block && block.window);
  const chart = trafficChart(iface, block, sampled, { animate });
  const winMs = windowOf(block && block.window).ms;
  const inWin = (iface.points || []).filter((p) => { const t = parseTs(p.ts); return t !== null && t >= sampled - winMs; });
  const st = windowStats(inWin);
  const peak = winMs >= 15 * 60e3 && iface.peak && typeof iface.peak.rx_bps === "number" ? { rx: iface.peak.rx_bps, tx: iface.peak.tx_bps } : st.peak;
  const live = iface.state === "ok" || iface.state === "stale";
  const last = live && iface.current ? iface.current : null;
  const list = statList(statItems(animate ? (chart.trFrame(sampled)) || last : last, peak, st.avg));
  const setCur = (cur) => {
    const items = statItems(cur, peak, st.avg);
    for (const it of items) if (it.kind === "now") { const el = list.refs.get(it.key); if (el.textContent !== it.text) { el.textContent = it.text; el.parentNode.setAttribute("aria-label", `${it.word}: ${it.text}`); } }
  };
  if (animate) {
    let onScreen = true;
    if (typeof IntersectionObserver === "function") new IntersectionObserver((es) => { onScreen = es[es.length - 1].isIntersecting; }).observe(chart.trSvg);
    // The panel is built before it is mounted: it gets 2 s to appear in the document, after that a detached SVG means the view moved on.
    let seen = false;
    const alive = () => { if (chart.trSvg.isConnected) { seen = true; return true; } return !seen && Date.now() - arrivedAt < 2000; };
    loop.add({ alive, skip: () => !onScreen, draw: () => setCur(chart.trFrame(serverNow(sampled, arrivedAt, Date.now())) || last) });
  }
  return h("section", { class: "tr-iface", "data-iface": iface.name, "aria-label": `Tráfego de ${iface.label || iface.name}` },
    h("h3", { class: "tr-iface__title" }, iface.label || iface.name),
    h("p", { class: "tr-sr" }, ifaceSummary(iface)),
    h("p", { class: "app-sub" }, `Faixa de saída: ${bandText(iface.band)}`),
    h("div", { class: "tr-body" }, chart, list.ul));
}

/** Dashboard sparkline: both lines over the last 15 minutes, no axes; decorative (the card text carries the values). */
export function sparkline(points, block, now = Date.now()) {
  const g = { w: 160, h: 36, pad: { l: 1, r: 1, t: 2, b: 2 } };
  const m = chartModel({ points }, { ...(block || {}), window: "15m" }, g, now);
  return s("svg", { class: "tr-spark", viewBox: `0 0 ${g.w} ${g.h}`, "aria-hidden": "true", preserveAspectRatio: "none" },
    SERIES.map((x) => (m[x.key].length ? s("path", { d: pathD(m[x.key]), class: `tr-line ${x.cls}`, fill: "none", "stroke-dasharray": x.dash, "vector-effect": "non-scaling-stroke" }) : null)));
}
