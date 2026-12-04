// Turbo Watcher (DOM): a native <dialog> with live 1 s traffic / CPU / memory, drawn on <canvas>.
// Only real points are drawn (see turbo.js). One rAF loop runs only while the dialog is open and the tab is visible; it slides the time
// axis at display rate and redraws only on events when paused or under prefers-reduced-motion. Closing the dialog, hiding the tab or
// leaving the route stops the rAF, the fetch and the timers and disconnects the ResizeObserver. API text goes through h()/textContent only.
import { h } from "./dom.js";
import {
  SCALES, DEFAULT_SCALE, scaleOf, createStore, applyPoints, createEdge, windowFor, visibleRange, timeToX, xToTime, joins, markerStride,
  nearest, stepIndex, niceCeil, holdCeil, peakOf, rateParts, rateLabel, pctParts, pctLabel, ifaceSummary, metricSummary, clockText, badgeState,
  nextDelay, INTERVAL_MS, interpolateAt, parseCols,
} from "./turbo.js";

const API = "/cockpit/api/infra/turbo";
const ARIA_EVERY_MS = 5000;
const STALE_MS = 2000;
const NUMBERS_EVERY_MS = 500;
const PAD = { l: 84, r: 14, t: 10, b: 22 };

let openSession = null;

/** The "Turbo" button for the Infra dashboard and the Rede tab. */
export function turboButton() {
  return h("button", { type: "button", class: "z-btn z-btn--primary tm-open", "data-turbo-open": "", "aria-haspopup": "dialog",
    onclick: (ev) => openTurbo(ev.currentTarget) }, "Turbo");
}

function readPalette(node) {
  const cs = getComputedStyle(node);
  const v = (name, fb) => (cs.getPropertyValue(name) || "").trim() || fb;
  return {
    rx: v("--z-chart-2", "#6fa8e8"), tx: v("--z-chart-5", "#c99a5b"), cpu: v("--z-chart-1", "#b6a4ec"), mem: v("--z-chart-4", "#a8bd6b"),
    text: v("--z-text", "#ece9f5"), text2: v("--z-text-2", "#b0adbf"), grid: v("--z-divider", "rgba(183,174,220,.13)"),
    axis: v("--z-border", "rgba(183,174,220,.35)"), cursor: v("--z-text-2", "#b0adbf"), mono: v("--z-font-mono", "monospace"),
  };
}

// ---------------------------------------------------------------- one canvas chart

/** spec: { id, title, mirror, series: [{ key, glyph, word, color, shape, get(point) }], fixed100 } */
function createChart(spec, sess) {
  const canvas = h("canvas", { class: "tm-canvas", tabindex: 0, role: "img", "aria-label": spec.title, "data-chart": spec.id });
  const readout = h("span", { class: "tm-readout" });
  const flag = h("span", { class: "tm-flag" });
  const box = h("section", { class: "tm-chart", "data-chart-box": spec.id },
    h("div", { class: "tm-chart__head" }, h("h3", { class: "tm-chart__title" }, spec.title), flag, h("span", { class: "app-grow" }), readout), h("div", { class: "tm-plot" }, canvas));
  const c = {
    spec, box, canvas, readout, flag, ctx: canvas.getContext("2d"), w: 0, h: 0, dpr: 1, ceil: { ceil: null, lowSince: null },
    geo: { t0: 0, t1: 1, x0: PAD.l, x1: 100 }, yTop: PAD.t, yBot: 100, mid: 50, half: 40,
    ceilKey: -1, labels: null, readKey: null, ariaAt: 0, ariaText: "", idx: -1,
  };
  const legendText = spec.series.map((s) => `${s.glyph} ${s.word}`).join("   ");
  c.legendText = legendText;
  readout.textContent = legendText;

  canvas.addEventListener("pointermove", (ev) => { const r = canvas.getBoundingClientRect(); sess.setHoverX(c, ev.clientX - r.left); });
  canvas.addEventListener("pointerleave", () => sess.setHover(null));
  canvas.addEventListener("focus", () => { readout.setAttribute("aria-live", "polite"); if (!sess.hover) sess.setHoverIdx(c, -1, 0); });
  canvas.addEventListener("blur", () => { readout.removeAttribute("aria-live"); sess.setHover(null); });
  canvas.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowLeft" || ev.key === "ArrowRight") { sess.setHoverIdx(c, c.idx, ev.key === "ArrowLeft" ? -1 : 1); ev.preventDefault(); }
    else if (ev.key === "Home" || ev.key === "End") { sess.setHoverEnd(c, ev.key === "Home"); ev.preventDefault(); }
  });
  return c;
}

function resizeChart(c, cssW, cssH, dpr) {
  const w = Math.max(0, Math.floor(cssW)), hh = Math.max(0, Math.floor(cssH));
  if (w === c.w && hh === c.h && dpr === c.dpr) return false;
  c.w = w; c.h = hh; c.dpr = dpr;
  c.canvas.width = Math.round(w * dpr); c.canvas.height = Math.round(hh * dpr); // backing store at device pixels: sharp on HiDPI
  c.geo.x0 = PAD.l; c.geo.x1 = Math.max(PAD.l + 10, w - PAD.r);
  c.yTop = PAD.t; c.yBot = Math.max(PAD.t + 10, hh - PAD.b);
  c.mid = (c.yTop + c.yBot) / 2; c.half = (c.yBot - c.yTop) / 2;
  return true;
}

function marker(ctx, shape, x, y, r) {
  if (shape === "square") { ctx.fillRect(x - r, y - r, 2 * r, 2 * r); return; }
  ctx.beginPath();
  if (shape === "diamond") { ctx.moveTo(x, y - r - 0.8); ctx.lineTo(x + r + 0.8, y); ctx.lineTo(x, y + r + 0.8); ctx.lineTo(x - r - 0.8, y); ctx.closePath(); }
  else ctx.arc(x, y, r, 0, 6.283185307179586);
  ctx.fill();
}

/** Draws one chart for the window `win` and the hover state; returns nothing. No allocation on the hot path. */
function drawChart(c, sess, win) {
  const { ctx, w, h: H, spec } = c;
  if (!w || !H) return;
  const pal = sess.pal, pts = sess.store.pts, g = c.geo;
  g.t0 = win.t0; g.t1 = win.t1;
  ctx.setTransform(c.dpr, 0, 0, c.dpr, 0, 0);
  ctx.clearRect(0, 0, w, H);
  ctx.font = `11px ${pal.mono}`;
  const [lo, hi] = visibleRange(pts, g.t0, g.t1);

  // Y scale: mirror charts use a held 1/2/5 ceiling; CPU and memory are fixed 0..100
  let ceil = 100;
  if (spec.mirror) {
    const a = peakOf(pts, g.t0, g.t1, spec.series[0].get), b = peakOf(pts, g.t0, g.t1, spec.series[1].get);
    ceil = holdCeil(c.ceil, niceCeil(Math.max(a || 0, b || 0)), sess.perf);
    if (ceil !== c.ceilKey) { c.ceilKey = ceil; c.labels = [rateLabel(ceil), rateLabel(ceil / 2)]; }
  }
  const yOf = spec.mirror ? null : (v) => c.yBot - (v / 100) * (c.yBot - c.yTop);

  // grid + Y labels
  ctx.lineWidth = 1; ctx.strokeStyle = pal.grid; ctx.fillStyle = pal.text2; ctx.textAlign = "right"; ctx.textBaseline = "middle";
  ctx.beginPath();
  if (spec.mirror) {
    for (const f of [-1, -0.5, 0.5, 1]) { const y = Math.round(c.mid - f * c.half) + 0.5; ctx.moveTo(g.x0, y); ctx.lineTo(g.x1, y); }
    ctx.stroke();
    ctx.fillText(c.labels[0], g.x0 - 6, c.yTop + 5); ctx.fillText(c.labels[1], g.x0 - 6, c.mid - c.half / 2);
    ctx.fillText("0", g.x0 - 6, c.mid);
    ctx.fillText(c.labels[1], g.x0 - 6, c.mid + c.half / 2); ctx.fillText(c.labels[0], g.x0 - 6, c.yBot - 5);
  } else {
    for (let i = 0; i <= 4; i++) { const y = Math.round(c.yBot - (i / 4) * (c.yBot - c.yTop)) + 0.5; ctx.moveTo(g.x0, y); ctx.lineTo(g.x1, y); }
    ctx.stroke();
    for (let i = 0; i <= 4; i++) ctx.fillText(`${i * 25}%`, g.x0 - 6, c.yBot - (i / 4) * (c.yBot - c.yTop) + (i === 4 ? 5 : i === 0 ? -5 : 0));
  }
  // X grid + labels (fixed positions relative to "now"; the data slides under them)
  ctx.textBaseline = "alphabetic"; ctx.beginPath();
  const ticks = sess.scale.ticks;
  for (let i = 0; i < ticks.length; i++) { const x = Math.round(g.x0 + ticks[i][0] * (g.x1 - g.x0)) + 0.5; ctx.moveTo(x, c.yTop); ctx.lineTo(x, c.yBot); }
  ctx.stroke();
  for (let i = 0; i < ticks.length; i++) {
    ctx.textAlign = i === 0 ? "left" : i === ticks.length - 1 ? "right" : "center";
    ctx.fillText(ticks[i][1], g.x0 + ticks[i][0] * (g.x1 - g.x0), H - 6);
  }
  if (spec.mirror) { ctx.strokeStyle = pal.axis; ctx.beginPath(); const y = Math.round(c.mid) + 0.5; ctx.moveTo(g.x0, y); ctx.lineTo(g.x1, y); ctx.stroke(); }

  // series, clipped to the plot
  ctx.save();
  ctx.beginPath(); ctx.rect(g.x0, c.yTop - 2, g.x1 - g.x0 + 1, c.yBot - c.yTop + 4); ctx.clip();
  const pxPer = (g.x1 - g.x0) / ((g.t1 - g.t0) / INTERVAL_MS);
  const stride = markerStride(pxPer);
  for (let si = 0; si < spec.series.length; si++) {
    const s = spec.series[si], color = pal[s.color], get = s.get;
    const sign = spec.mirror ? (si === 0 ? -1 : 1) : 0;           // mirror: rx above the zero line, tx below
    const base = spec.mirror ? c.mid : c.yBot, scale = spec.mirror ? c.half / ceil : 0;
    // area under each run of joined real points
    ctx.fillStyle = color; ctx.globalAlpha = 0.16; ctx.beginPath();
    let run = false, px = 0, pyv = 0, pts0 = 0, lastX = 0;
    for (let i = lo; i < hi; i++) {
      const v = get(pts[i]);
      if (v === null) { if (run) { ctx.lineTo(lastX, base); ctx.closePath(); run = false; } continue; }
      const x = timeToX(pts[i].ts, g), y = spec.mirror ? base + sign * Math.min(v, ceil) * scale : yOf(v);
      if (run && joins(pts0, pts[i].ts, pyv, v)) ctx.lineTo(x, y);
      else { if (run) { ctx.lineTo(lastX, base); ctx.closePath(); } ctx.moveTo(x, base); ctx.lineTo(x, y); run = true; }
      pts0 = pts[i].ts; pyv = v; lastX = x; px = x;
    }
    if (run) { ctx.lineTo(lastX, base); ctx.closePath(); }
    ctx.fill();
    // thin line (1.5 css px), broken at gaps
    ctx.globalAlpha = 1; ctx.strokeStyle = color; ctx.lineWidth = 1.5; ctx.lineJoin = "round"; ctx.lineCap = "round";
    ctx.setLineDash(si === 1 && spec.mirror ? [6, 3] : []);
    ctx.beginPath(); run = false; pyv = 0; pts0 = 0;
    for (let i = lo; i < hi; i++) {
      const v = get(pts[i]);
      if (v === null) { run = false; continue; }
      const x = timeToX(pts[i].ts, g), y = spec.mirror ? base + sign * Math.min(v, ceil) * scale : yOf(v);
      if (run && joins(pts0, pts[i].ts, pyv, v)) ctx.lineTo(x, y); else ctx.moveTo(x, y);
      run = true; pts0 = pts[i].ts; pyv = v;
    }
    ctx.stroke(); ctx.setLineDash(c.noDash || (c.noDash = []));
    // real points: small markers (circle = in/CPU, square = out, diamond = memory)
    ctx.fillStyle = color;
    for (let i = lo; i < hi; i += stride) {
      const v = get(pts[i]);
      if (v === null) continue;
      marker(ctx, s.shape, timeToX(pts[i].ts, g), spec.mirror ? base + sign * Math.min(v, ceil) * scale : yOf(v), 2.2);
    }
  }
  ctx.restore();
  if (spec.mirror) {
    ctx.fillStyle = pal.text2; ctx.textAlign = "left"; ctx.textBaseline = "top"; ctx.fillText(`${spec.series[0].glyph} ${spec.series[0].word}`, g.x0 + 6, c.yTop + 3);
    ctx.textBaseline = "bottom"; ctx.fillText(`${spec.series[1].glyph} ${spec.series[1].word}`, g.x0 + 6, c.yBot - 3);
  }

  // hover: snapped to the real point nearest to the instant under the pointer (same xToTime as above)
  c.idx = -1;
  const hv = sess.hover;
  if (hv) {
    const t = hv.ts !== undefined ? hv.ts : xToTime(g.x0 + hv.frac * (g.x1 - g.x0), g);
    const i = nearest(pts, t);
    c.idx = i;
    const x = i >= 0 ? timeToX(pts[i].ts, g) : timeToX(t, g);
    if (x >= g.x0 && x <= g.x1) {
      ctx.strokeStyle = pal.cursor; ctx.lineWidth = 1; ctx.setLineDash(c.dash || (c.dash = [3, 3])); ctx.beginPath(); ctx.moveTo(Math.round(x) + 0.5, c.yTop); ctx.lineTo(Math.round(x) + 0.5, c.yBot); ctx.stroke(); ctx.setLineDash(c.noDash || (c.noDash = []));
      if (i >= 0) for (let si = 0; si < spec.series.length; si++) {
        const s = spec.series[si], v = s.get(pts[i]);
        if (v === null) continue;
        const y = spec.mirror ? c.mid + (si === 0 ? -1 : 1) * Math.min(v, ceil) * (c.half / ceil) : yOf(v);
        ctx.fillStyle = pal.text; marker(ctx, s.shape, x, y, 4.2); ctx.fillStyle = pal[s.color]; marker(ctx, s.shape, x, y, 2.8);
      }
    }
    const key = i >= 0 ? pts[i].ts : -Math.floor(t / 1000);
    if (key !== c.readKey) {
      c.readKey = key;
      const text = i >= 0 ? `${clockText(pts[i].ts)} · ${spec.series.map((s) => `${s.glyph} ${spec.pct ? pctLabel(s.get(pts[i])) : rateLabel(s.get(pts[i]))}`).join(" · ")}` : `${clockText(t)} · sem dado neste instante`;
      c.readout.textContent = text;
    }
  } else if (c.readKey !== null) { c.readKey = null; c.readout.textContent = c.legendText; }
}

// ---------------------------------------------------------------- session

function openTurbo(opener, opts = {}) {
  if (openSession) return openSession;
  const fetchFn = opts.fetchFn || ((u, o) => fetch(u, o));
  const perfNow = opts.now || (() => performance.now());
  const mq = typeof matchMedia === "function" ? matchMedia("(prefers-reduced-motion: reduce)") : null;

  const sess = {
    store: createStore(), edge: createEdge(), scale: scaleOf(DEFAULT_SCALE), paused: false, frozenEdge: null, hover: null, pal: null, perf: 0,
    status: "warming", failures: 0, unsupported: false, lastNewPerf: 0, reduced: !!(mq && mq.matches), names: [], infos: {}, state: null, charts: [],
    stats: { n: 0, sum: 0, max: 0, ring: new Float64Array(240), at: 0 },
  };
  let raf = 0, timer = 0, ctrl = null, closed = false, ro = null, dprMq = null;

  const titleId = `tm-title-${Math.random().toString(36).slice(2, 8)}`;
  const badge = h("span", { class: "tm-badge", role: "status", "data-state": "warming" }, "aquecendo…");
  const pauseBtn = h("button", { type: "button", class: "z-btn", "aria-pressed": "false", "data-turbo-pause": "", onclick: () => setPaused(!sess.paused) }, "Pausar");
  const scaleBtns = SCALES.map((s) => h("button", { type: "button", class: "z-btn z-btn--sm", "data-scale": s.id, "aria-pressed": String(s.id === sess.scale.id), onclick: () => setScale(s.id) }, s.label));
  const closeBtn = h("button", { type: "button", class: "z-btn", "data-turbo-close": "", onclick: () => dlg.close() }, "Fechar");
  const numbers = h("div", { class: "tm-numbers", role: "group", "aria-label": "Valores atuais", "aria-live": "off" });
  const grid = h("div", { class: "tm-grid" });
  const notice = h("p", { class: "tm-notice app-sub", hidden: true });
  const dlg = h("dialog", { class: "tm-dialog", "aria-labelledby": titleId, "data-turbo": "" },
    h("div", { class: "tm-bar" }, h("h2", { id: titleId, class: "tm-title" }, "Turbo Watcher"), badge, h("span", { class: "app-grow" }),
      h("div", { class: "tm-scales", role: "group", "aria-label": "Escala de tempo" }, scaleBtns), pauseBtn, closeBtn),
    notice, numbers, grid);

  // ---- numbers (one card per interface + CPU + memory); text is rewritten only when it changes
  let cards = {};
  const setText = (node, t) => { if (node.textContent !== t) node.textContent = t; };
  function card(title, rows) {
    const refs = {};
    const body = rows.map((r) => {
      const val = h("span", { class: "tm-num__val" }, "—"), unit = h("span", { class: "tm-num__unit" }), peak = h("span", { class: "tm-num__peak" });
      refs[r.key] = { val, unit, peak, row: null };
      const row = h("div", { class: "tm-num", "data-num": r.key, style: { "--tm-c": `var(${r.cssVar})` } }, h("span", { class: "tm-num__glyph", "aria-hidden": "true" }, r.glyph), h("span", { class: "tm-sr" }, r.word), val, unit, peak);
      refs[r.key].row = row;
      return row;
    });
    const note = h("span", { class: "tm-card__note" });
    return { node: h("div", { class: "tm-card" }, h("h3", { class: "tm-card__title" }, title, note), body), refs, note };
  }
  function buildSpecs() {
    const specs = [];
    for (const n of sess.names) {
      const info = sess.infos[n] || {};
      specs.push({ id: `if-${n}`, name: n, title: info.label || n, mirror: true, pct: false, kind: "iface",
        series: [{ key: "rx", glyph: "↓", word: "entrada", color: "rx", cssVar: "--z-chart-2", shape: "circle", get: (p) => { const v = p.ifaces[n]; return v ? v.rx : null; } },
          { key: "tx", glyph: "↑", word: "saída", color: "tx", cssVar: "--z-chart-5", shape: "square", get: (p) => { const v = p.ifaces[n]; return v ? v.tx : null; } }] });
    }
    specs.push({ id: "cpu", title: "CPU", mirror: false, pct: true, kind: "cpu", series: [{ key: "v", glyph: "●", word: "CPU", color: "cpu", cssVar: "--z-chart-1", shape: "circle", get: (p) => p.cpu }] });
    specs.push({ id: "mem", title: "Memória", mirror: false, pct: true, kind: "mem", series: [{ key: "v", glyph: "◆", word: "memória usada", color: "mem", cssVar: "--z-chart-4", shape: "diamond", get: (p) => p.mem }] });
    return specs;
  }
  function build() {
    if (ro) ro.disconnect();
    sess.charts.length = 0; cards = {};
    const specs = buildSpecs();
    const cardNodes = [];
    for (const spec of specs) {
      const rows = spec.series.map((s) => ({ key: s.key, glyph: s.glyph, word: spec.kind === "iface" ? `${s.word} ${spec.title}` : s.word, cssVar: s.cssVar }));
      const cd = card(spec.title, rows);
      cards[spec.id] = cd; cardNodes.push(cd.node);
      sess.charts.push(createChart(spec, sess));
    }
    numbers.replaceChildren(...cardNodes);
    grid.replaceChildren(...sess.charts.map((c) => c.box));
    if (typeof ResizeObserver === "function") {
      ro = new ResizeObserver((entries) => {
        for (const e of entries) {
          const c = sess.charts.find((x) => x.canvas === e.target);
          if (c && resizeChart(c, e.contentRect.width, e.contentRect.height, window.devicePixelRatio || 1)) dirty();
        }
      });
      for (const c of sess.charts) ro.observe(c.canvas);
    }
  }

  function currentEdge() {
    if (sess.paused && sess.frozenEdge !== null) return sess.frozenEdge;
    return sess.edge.edge(sess.perf, sess.reduced);
  }
  function lastPoint() { const p = sess.store.pts; return p.length ? p[p.length - 1] : null; }
  const fresh = () => sess.lastNewPerf > 0 && sess.perf - sess.lastNewPerf <= STALE_MS;

  function updateNumbers() {
    if (sess.paused) return;
    const edge = currentEdge() ?? Date.now(), ok = fresh();
    const win = windowFor(edge, sess.scale.ms);
    for (const c of sess.charts) {
      const cd = cards[c.spec.id];
      if (!cd) continue;
      for (const s of c.spec.series) {
        // the number is the linear value at the drawn right edge (same instant as the line end); a gap or missing value says "sem dado"
        const r = cd.refs[s.key], v = ok ? interpolateAt(sess.store.pts, edge, s.get) : null;
        const parts = v === null ? null : c.spec.pct ? pctParts(v) : rateParts(v);
        setText(r.val, parts ? parts.value : "—"); setText(r.unit, parts ? parts.unit : "sem dado");
        r.row.setAttribute("data-empty", parts ? "0" : "1");
        const pk = peakOf(sess.store.pts, win.t0, win.t1, s.get);
        setText(r.peak, pk === null ? "" : `pico ${c.spec.pct ? pctLabel(pk) : rateLabel(pk)} em ${sess.scale.label}`);
      }
      const st = c.spec.kind === "iface" ? sess.state && sess.state.ifaces && sess.state.ifaces[c.spec.name] : c.spec.kind === "cpu" ? sess.state && sess.state.cpu : sess.state && sess.state.mem;
      const bad = st === "unavailable";
      setText(cd.note, bad ? "indisponível" : ""); setText(c.flag, bad ? "leitura indisponível: lacuna no gráfico" : "");
    }
  }
  function updateAria(force) {
    const now = sess.perf;
    const last = fresh() ? lastPoint() : null;
    for (const c of sess.charts) {
      if (!force && now - c.ariaAt < ARIA_EVERY_MS) continue;
      c.ariaAt = now;
      const s = c.spec.series;
      const text = c.spec.kind === "iface" ? ifaceSummary(c.spec.name, last && { rx: s[0].get(last), tx: s[1].get(last) }, sess.scale.label) : metricSummary(c.spec.title, last ? s[0].get(last) : null, sess.scale.label);
      if (text !== c.ariaText) { c.ariaText = text; c.canvas.setAttribute("aria-label", text); }
    }
  }
  function updateBadge() {
    const b = badgeState({ paused: sess.paused, unsupported: sess.unsupported, status: sess.status, lastTs: sess.lastNewPerf, now: sess.perf, failures: sess.failures });
    setText(badge, b.text); if (badge.getAttribute("data-state") !== b.id) badge.setAttribute("data-state", b.id);
    numbers.hidden = grid.hidden = sess.unsupported;
    notice.hidden = !sess.unsupported; setText(notice, sess.unsupported ? "Turbo ainda não disponível no servidor: a API em execução é anterior a esta função. Depois da atualização da API ele passa a funcionar." : "");
  }

  // ---- drawing loop
  function frame() {
    raf = 0;
    if (closed || document.visibilityState === "hidden") return;
    const t0 = performance.now();
    sess.perf = perfNow();
    const e = currentEdge() ?? Date.now();
    const win = windowFor(e, sess.scale.ms);
    for (const c of sess.charts) drawChart(c, sess, win);
    const st = sess.stats, dt = performance.now() - t0;
    st.ring[st.n % st.ring.length] = dt; st.n += 1; st.sum += dt; if (dt > st.max) st.max = dt;
    if (sess.perf - st.at > NUMBERS_EVERY_MS) { st.at = sess.perf; updateBadge(); updateNumbers(); }
    if (!sess.paused && !sess.reduced && sess.edge.offset !== null) schedule();
  }
  function schedule() { if (!raf && !closed && document.visibilityState !== "hidden") raf = requestAnimationFrame(frame); }
  const dirty = schedule;

  // ---- controls
  function setScale(id) {
    sess.scale = scaleOf(id);
    for (const b of scaleBtns) b.setAttribute("aria-pressed", String(b.getAttribute("data-scale") === id));
    for (const c of sess.charts) { c.ceil.ceil = null; c.ceil.lowSince = null; c.ariaAt = 0; }
    sess.perf = perfNow(); updateNumbers(); updateAria(true); dirty();
  }
  function setPaused(p) {
    sess.paused = p;
    sess.frozenEdge = p ? (sess.edge.edge(perfNow(), sess.reduced) ?? Date.now()) : null;
    pauseBtn.setAttribute("aria-pressed", String(p)); setText(pauseBtn, p ? "Continuar" : "Pausar");
    sess.perf = perfNow(); updateBadge(); if (!p) { updateNumbers(); updateAria(true); } dirty();
  }
  sess.setHover = (hv) => { sess.hover = hv; dirty(); };
  sess.setHoverX = (c, x) => { sess.hover = { frac: (x - c.geo.x0) / (c.geo.x1 - c.geo.x0) }; dirty(); };
  sess.setHoverIdx = (c, idx, dir) => {
    const pts = sess.store.pts, i = stepIndex(pts, idx, dir);
    sess.hover = i >= 0 ? { ts: pts[i].ts } : null; dirty();
  };
  sess.setHoverEnd = (c, first) => {
    const pts = sess.store.pts; if (!pts.length) return;
    const [lo, hi] = visibleRange(pts, c.geo.t0, c.geo.t1);
    sess.hover = { ts: pts[first ? Math.min(lo + 1, pts.length - 1) : Math.max(0, hi - 1)].ts }; dirty();
  };

  // ---- fetch loop: next request only after the previous one ended; abort on close/hide; backoff on error
  async function pull() {
    timer = 0;
    if (closed || document.visibilityState === "hidden" || sess.unsupported) return;
    const started = perfNow();
    ctrl = new AbortController();
    try {
      const url = sess.store.lastTs ? `${API}?since=${sess.store.lastTs}` : API;
      const res = await fetchFn(url, { credentials: "same-origin", headers: { Accept: "application/json" }, cache: "no-store", signal: ctrl.signal });
      if (res.status === 404) { sess.unsupported = true; sess.perf = perfNow(); updateBadge(); dirty(); return; }
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      ingest(await res.json());
      sess.failures = 0;
    } catch (e) {
      if (closed || (e && e.name === "AbortError")) return;
      sess.failures += 1;
    } finally { ctrl = null; }
    if (closed) return;
    sess.perf = perfNow(); updateBadge();
    timer = setTimeout(pull, nextDelay(sess.failures, perfNow() - started));
  }
  function ingest(data) {
    if (!data || typeof data !== "object") throw new Error("bad body");
    sess.status = typeof data.status === "string" ? data.status : "ok";
    sess.state = data.state && typeof data.state === "object" ? data.state : null;
    const list = Array.isArray(data.interfaces) ? data.interfaces.filter((i) => i && typeof i.name === "string") : [];
    const names = list.map((i) => i.name);
    sess.infos = Object.fromEntries(list.map((i) => [i.name, { label: typeof i.label === "string" ? i.label : i.name }]));
    const added = applyPoints(sess.store, parseCols(data));
    sess.perf = perfNow();
    if (added > 0) { sess.lastNewPerf = sess.perf; sess.edge.observe(sess.store.lastTs, sess.perf); }
    if (names.join("|") !== sess.names.join("|") || !sess.charts.length) { sess.names = names; build(); sess.pal = readPalette(dlg); updateAria(true); }
    updateBadge(); updateNumbers(); updateAria(false);
    dirty();
  }

  // ---- lifecycle
  function onVisibility() {
    if (closed) return;
    if (document.visibilityState === "hidden") {
      if (raf) { cancelAnimationFrame(raf); raf = 0; }
      if (timer) { clearTimeout(timer); timer = 0; }
      if (ctrl) ctrl.abort();
    } else { sess.failures = 0; if (!timer && !ctrl) pull(); dirty(); }
  }
  const onMotion = () => { sess.reduced = !!(mq && mq.matches); dirty(); };
  const onHash = () => dlg.close();
  function watchDpr() {
    if (typeof matchMedia !== "function") return;
    if (dprMq) dprMq.removeEventListener("change", onDpr);
    dprMq = matchMedia(`(resolution: ${window.devicePixelRatio || 1}dppx)`);
    dprMq.addEventListener("change", onDpr);
  }
  function onDpr() {
    for (const c of sess.charts) { const r = c.canvas.getBoundingClientRect(); c.dpr = 0; resizeChart(c, r.width, r.height, window.devicePixelRatio || 1); }
    watchDpr(); dirty();
  }
  function dispose() {
    if (closed) return;
    closed = true;
    if (raf) cancelAnimationFrame(raf); raf = 0;
    if (timer) clearTimeout(timer); timer = 0;
    if (ctrl) ctrl.abort();
    if (ro) ro.disconnect(); ro = null;
    document.removeEventListener("visibilitychange", onVisibility);
    window.removeEventListener("hashchange", onHash);
    if (mq) mq.removeEventListener("change", onMotion);
    if (dprMq) dprMq.removeEventListener("change", onDpr);
    dlg.remove();
    openSession = null;
    const back = opener && opener.isConnected ? opener : document.querySelector("[data-turbo-open]");
    if (back && typeof back.focus === "function") back.focus();
  }

  dlg.addEventListener("close", dispose);
  document.body.appendChild(dlg);
  build();
  sess.pal = readPalette(dlg);                                  // tokens are read again on every open
  document.addEventListener("visibilitychange", onVisibility);
  window.addEventListener("hashchange", onHash);
  if (mq) mq.addEventListener("change", onMotion);
  watchDpr();
  if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
  sess.perf = perfNow(); updateBadge(); updateNumbers(); dirty();
  pull();
  dlg.turbo = { sess, stats: () => { const s = sess.stats, n = Math.min(s.n, s.ring.length), a = Array.from(s.ring.subarray(0, n)).sort((x, y) => x - y); return { frames: s.n, mean: s.n ? s.sum / s.n : 0, max: s.max, p95: n ? a[Math.floor(n * 0.95)] : 0 }; }, close: () => dlg.close() };
  openSession = sess;
  return sess;
}
