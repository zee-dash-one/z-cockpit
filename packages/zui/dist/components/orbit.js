// orbit: the hero panel of the Today screen (see .docs/zui-orbit.md). Put data-z="orbit" on a .z-orbit host.
// Data comes in three ways, the newest wins:
//   update(el, data)                                   an object, from the page or from zui;
//   data-z-src="url.json" [data-z-refresh="60"]        fetched at init and then every N seconds; a failed fetch (network, http status,
//                                                      not JSON, not an object) keeps the last drawing and sets data-state="stale",
//                                                      the next good load clears it;
//   <script type="application/json" class="z-orbit__data">   inline, read at init.
// With no data at all the host is left as it is (static markup keeps working). With data the module owns the whole inside of the
// host (dial, list, rings, readout) and redraws it on every update. data-z-seed seeds the decorative and "random" positions.
// Everything from JSON goes in with textContent; URLs go through setAttribute and must be http:, https: or relative.
// Selection: a click on an item, or the arrow keys, Home and End on the list (radio-group pattern, wrapping), call select(); it
// fires z-orbit:select {id} and tells a polite live region the new focus (data updates never speak). An action without href is a
// button and fires z-orbit:action. Wires (header + one per active item) are redrawn after every paint, resize and selection;
// Changes animate: the bars `computeRings` returns are tweened from what is shown over --z-dur-slow (one rAF loop per host,
// cancelled by destroy); `paintWires` runs when it ends. A zero duration (reduced motion), a hidden document or the first paint
// draw the final state at once; an update mid-tween restarts from the interpolated state.
import { wireToHeader, wireToItem } from './_orbit-wires.js';
import { arcPath, clampPct, ease, infraState, layoutActive, layoutDecor, layoutInactive, layoutInfra, tween } from './_orbit-geom.js';

const SVG_NS = 'http://www.w3.org/2000/svg';
const RING_ACTIVE = 3; // the middle ring draws the first three actives; the list shows all of them
const states = new WeakMap(); // host -> { model, svg, parts, observer, timer, tick, onClick, ... }

// Ring radii are insets from the dial edge, the same numbers orbit.css gives its --z-orbit-inset-* tokens (a script cannot read a
// calc() custom property as pixels): outer space-2, middle space-6, inactive half space-8, core 12 * space-4 / 4.
const INSET = { outer: 8, middle: 24, inactive: 32, core: 48 };
const ANCHOR_IN = 12; // the convergence point sits this far inside the core edge, at 3 o'clock
const DIAL_FALLBACK = 480; // dial not laid out yet (hidden tab): draw at the reference size, the observer redraws when it shows

const ICONS = {
  box: [['path', 'M12 3l8 4.5v9L12 21l-8-4.5v-9z'], ['path', 'M12 12l8-4.5M12 12v9M12 12L4 7.5']],
  layers: [['path', 'M12 4l8 4-8 4-8-4z'], ['path', 'M4 12l8 4 8-4'], ['path', 'M4 16l8 4 8-4']],
  server: [['rect', { x: 4, y: 4, width: 16, height: 7, rx: 2 }], ['rect', { x: 4, y: 13, width: 16, height: 7, rx: 2 }]],
  globe: [['circle', { cx: 12, cy: 12, r: 9 }], ['path', 'M3 12h18'], ['path', 'M12 3c3 3.5 3 14.5 0 18'], ['path', 'M12 3c-3 3.5-3 14.5 0 18']],
  db: [['ellipse', { cx: 12, cy: 6, rx: 8, ry: 3 }], ['path', 'M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6'], ['path', 'M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3']],
};
const STATE_WORD = { ok: 'ok', warn: 'atenção', fail: 'crítico' };

// ---------------------------------------------------------------------------
// Data intake
// ---------------------------------------------------------------------------

const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const text = (v, fallback = '') => (typeof v === 'string' ? v : typeof v === 'number' && Number.isFinite(v) ? String(v) : fallback);

/** A finite number from a number or a numeric string; anything else (NaN, blank, boolean, object) gives null. */
function num(v) {
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  if (typeof v === 'string' && v.trim() !== '') {
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }
  return null;
}
const pct = clampPct;

/** `u` when it is http:, https: or relative; null otherwise. Whitespace and control characters (which browsers ignore) are stripped first. */
export function safeUrl(u) {
  if (typeof u !== 'string') return null;
  const clean = u.replace(/[\u0000- \u007f]/g, '');
  if (clean === '') return null;
  const scheme = /^([^/?#:]*):/.exec(clean);
  if (scheme && !/^https?$/i.test(scheme[1])) return null;
  return u.trim();
}

function normItem(raw) {
  const id = text(raw.id);
  const status = isObj(raw.status) && (text(raw.status.label) || text(raw.status.value))
    ? { label: text(raw.status.label), value: text(raw.status.value), state: ['ok', 'warn', 'fail'].includes(raw.status.state) ? raw.status.state : null }
    : null;
  const groups = (Array.isArray(raw.groups) ? raw.groups : []).filter(isObj).slice(0, 3).map((g) => {
    const label = text(g.label);
    if (g.unit === 'x/y') {
      const value = num(g.value);
      const max = num(g.max);
      const ok = value !== null && max !== null && max > 0 && value >= 0;
      return { label, unit: 'x/y', pct: ok ? Math.min(100, (value / max) * 100) : null, text: ok ? `${value}/${max}` : '—' };
    }
    const p = pct(g.value);
    return { label, unit: '%', pct: p, text: p === null ? '—' : `${Math.round(p)}%` };
  });
  const action = isObj(raw.action) && text(raw.action.label)
    ? { label: text(raw.action.label), href: safeUrl(raw.action.href), running: raw.action.running === true }
    : null;
  const t = typeof raw.updated === 'string' || typeof raw.updated === 'number' ? new Date(raw.updated).getTime() : NaN;
  return {
    id,
    name: text(raw.name, id),
    icon: text(raw.icon),
    active: raw.active !== false,
    progress: pct(raw.progress),
    image: safeUrl(raw.image),
    status,
    groups,
    action,
    summary: text(raw.summary),
    updated: Number.isFinite(t) ? t : null,
  };
}

/**
 * Turns whatever came in into a model the renderer can trust: { title, listTitle, selected (id or null), active, inactive,
 * infra }. Numbers are clamped to 0-100 (numeric strings coerced, NaN is missing), bad URLs are dropped, items without an id or
 * with a repeated id are skipped, and `selected` must be an active item (else the first active one, or null with none).
 */
export function normalize(data) {
  const d = isObj(data) ? data : {};
  const seen = new Set();
  const items = [];
  for (const raw of Array.isArray(d.items) ? d.items : []) {
    if (!isObj(raw)) continue;
    const it = normItem(raw);
    if (it.id === '' || seen.has(it.id)) continue;
    seen.add(it.id);
    items.push(it);
  }
  const active = items.filter((i) => i.active);
  const inactive = items.filter((i) => !i.active);
  const wanted = text(d.selected);
  const selected = active.find((i) => i.id === wanted)?.id ?? active[0]?.id ?? null;
  const infraSeen = new Set();
  const infra = [];
  for (const raw of Array.isArray(d.infra) ? d.infra : []) {
    if (!isObj(raw)) continue;
    const id = text(raw.id);
    const value = pct(raw.value);
    if (id === '' || value === null || infraSeen.has(id)) continue;
    infraSeen.add(id);
    infra.push({ id, label: text(raw.label, id), value });
  }
  return { title: text(d.title, 'Projeto (foco)'), listTitle: text(d.listTitle, 'Projetos ativos'), selected, active, inactive, infra };
}

// ---------------------------------------------------------------------------
// DOM helpers
// ---------------------------------------------------------------------------

function h(doc, tag, cls, attrs) {
  const n = doc.createElement(tag);
  if (cls) n.setAttribute('class', cls);
  for (const [k, v] of Object.entries(attrs ?? {})) n.setAttribute(k, v);
  return n;
}
function s(doc, tag, attrs, cls) {
  const n = doc.createElementNS(SVG_NS, tag);
  if (cls) n.setAttribute('class', cls);
  for (const [k, v] of Object.entries(attrs ?? {})) n.setAttribute(k, v);
  return n;
}
const clear = (node) => { node.textContent = ''; };

/** Two letters: the first two of a single word, or the first of each of the first two words (split on space, - and _). */
export function initials(name) {
  const words = String(name ?? '').trim().split(/[\s_-]+/).filter(Boolean).map((w) => Array.from(w));
  if (!words.length) return '?';
  if (words.length === 1) return words[0].slice(0, 2).join('');
  return words[0][0] + words[1][0];
}

function iconSvg(doc, name) {
  const svg = s(doc, 'svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true', 'data-z-builtin': '' });
  for (const [tag, spec] of ICONS[name]) svg.append(s(doc, tag, typeof spec === 'string' ? { d: spec } : spec));
  return svg;
}

/** Icons the page put in its own markup (an svg inside .z-orbit__icon), by item id and by name; built-in ones from an earlier init do not count. */
function harvestIcons(host) {
  const found = new Map();
  for (const item of host.querySelectorAll('.z-orbit__item')) {
    const svg = item.querySelector('.z-orbit__icon svg');
    if (!svg || svg.hasAttribute('data-z-builtin')) continue;
    const key = item.getAttribute('data-id') ?? item.querySelector('.z-orbit__name')?.textContent;
    if (key) found.set(key, svg);
  }
  return found;
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------

/** Builds the fixed parts once (and drops whatever the page had there, such as the hand-written static svg). */
function skeleton(host, st) {
  const doc = host.ownerDocument;
  st.icons = harvestIcons(host);
  for (const c of Array.from(host.children)) if (!c.matches('script.z-orbit__data')) c.remove();
  const dial = h(doc, 'div', 'z-orbit__dial');
  const core = h(doc, 'div', 'z-orbit__core');
  dial.append(core);
  const aside = h(doc, 'div', 'z-orbit__aside');
  const head = h(doc, 'div', 'z-orbit__head');
  const headTitle = h(doc, 'h3', 'z-orbit__head-title');
  const headName = h(doc, 'span', 'z-orbit__head-name');
  head.append(headTitle, headName);
  const rule = h(doc, 'span', 'z-orbit__rule', { 'aria-hidden': 'true' });
  const list = h(doc, 'div', 'z-orbit__list', { role: 'radiogroup' });
  aside.append(head, rule, list);
  const readout = h(doc, 'div', 'z-orbit__readout');
  const live = h(doc, 'div', 'z-orbit__readout z-orbit__live', { role: 'status', 'aria-live': 'polite', 'aria-atomic': 'true' });
  const svg = s(doc, 'svg', { 'aria-hidden': 'true', focusable: 'false' }, 'z-orbit__svg');
  // the whole text of a cut line (data-z-tip), shown on hover and on focus; the screen reader already reads the full text
  const tip = h(doc, 'div', 'z-orbit__tip', { role: 'tooltip', hidden: '', 'aria-hidden': 'true' });
  host.append(dial, aside, readout, live, svg, tip);
  st.parts = { dial, core, aside, rule, headTitle, headName, list, readout, live, svg, tip };
}

/** A cut text under `node` (itself, or a data-z-tip inside a focused control), or null. */
function cutText(node) {
  const t = node?.matches?.('[data-z-tip]') ? node : node?.querySelector?.('[data-z-tip]');
  return t && t.scrollWidth > t.clientWidth + 1 ? t : null;
}

function showTip(host, st, node) {
  const t = cutText(node);
  const { tip } = st.parts ?? {};
  if (!tip) return;
  if (!t) { tip.setAttribute('hidden', ''); return; }
  tip.textContent = t.textContent;
  tip.removeAttribute('hidden');
  const hr = host.getBoundingClientRect();
  const r = t.getBoundingClientRect();
  tip.style.setProperty('left', `${Math.max(0, r.left - hr.left)}px`);
  tip.style.setProperty('top', `${r.bottom - hr.top}px`);
}

function meterLine(doc, g) {
  const m = h(doc, 'div', 'z-meter z-meter--inline', { role: 'meter', 'aria-label': g.label, 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-valuetext': g.text });
  if (g.pct !== null) m.setAttribute('aria-valuenow', String(Math.round(g.pct)));
  m.style.setProperty('--z-value', String(g.pct ?? 0));
  const label = h(doc, 'span', 'z-meter__label', { 'data-z-tip': '' });
  label.textContent = `${g.label}:`;
  const bar = h(doc, 'div', 'z-meter__bar', { 'aria-hidden': 'true' });
  const value = h(doc, 'span', 'z-meter__state');
  value.textContent = g.text;
  m.append(label, bar, value);
  return m;
}

/** The dial: circle title, focused item, state line, up to three meters, the next action. */
function paintCore(host, st, model) {
  const doc = host.ownerDocument;
  const { core } = st.parts;
  const it = model.active.find((i) => i.id === model.selected) ?? null;
  // unchanged content keeps its elements, so focus and the screen-reader position survive a refresh
  const key = JSON.stringify([model.title, it]);
  if (st.coreKey === key) return;
  st.coreKey = key;
  const hadFocus = core.contains(doc.activeElement);
  clear(core);
  if (it) core.removeAttribute('data-empty'); else core.setAttribute('data-empty', '');
  if (it?.image) {
    core.append(h(doc, 'img', 'z-orbit__media', { src: it.image, alt: '' }), h(doc, 'span', 'z-orbit__scrim'));
  }
  // the text sits in the square inscribed in the circle, from its top, so it keeps one place and never leaves the circle
  const body = h(doc, 'div', 'z-orbit__body');
  core.append(body);
  const kicker = h(doc, 'p', 'z-orbit__kicker', { 'data-z-tip': '' });
  kicker.textContent = model.title;
  const title = h(doc, 'h3', 'z-orbit__title', { 'data-z-tip': '' });
  title.textContent = it ? it.name : 'sem foco';
  body.append(kicker, title);
  const status = h(doc, 'p', 'z-orbit__status');
  if (it?.status) {
    if (it.status.state) status.setAttribute('data-state', it.status.state);
    if (it.status.label) {
      const label = h(doc, 'span');
      label.textContent = `${it.status.label}:`;
      status.append(label, ' ');
    }
    const value = h(doc, 'strong', null, { 'data-z-tip': '' });
    value.textContent = it.status.value;
    status.append(value);
    body.append(status);
  } else if (!it) {
    const dash = h(doc, 'strong');
    dash.textContent = '—';
    status.append(dash);
    body.append(status);
  }
  if (it?.groups.length) {
    const groups = h(doc, 'div', 'z-orbit__groups');
    for (const g of it.groups) groups.append(meterLine(doc, g));
    body.append(groups);
  }
  if (it?.action) {
    const label = h(doc, 'p', 'z-orbit__action-label');
    label.textContent = 'Próxima ação:';
    const act = it.action.href
      ? h(doc, 'a', 'z-btn z-btn--sm z-orbit__action', { href: it.action.href })
      : h(doc, 'button', 'z-btn z-btn--sm z-orbit__action', { type: 'button' });
    if (it.action.running) act.setAttribute('aria-busy', 'true');
    const arrow = s(doc, 'svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }, 'z-btn__icon');
    arrow.append(s(doc, 'path', { d: 'M5 12h14M13 6l6 6-6 6' }));
    const span = h(doc, 'span', null, { 'data-z-tip': '' });
    span.textContent = it.action.label;
    act.append(arrow, span);
    body.append(label, act);
    if (hadFocus) act.focus();
  }
}

/** What the icon box shows for an item: a built-in name, the page's own svg, or initials. */
function iconKey(st, it) {
  if (Object.hasOwn(ICONS, it.icon)) return `b:${it.icon}`;
  if (st.icons.has(it.id) || st.icons.has(it.name)) return 'own';
  return `i:${initials(it.name)}`;
}
function fillIcon(doc, st, box, it) {
  box.textContent = '';
  if (Object.hasOwn(ICONS, it.icon)) box.append(iconSvg(doc, it.icon));
  else if (st.icons.has(it.id) || st.icons.has(it.name)) box.append(st.icons.get(it.id) ?? st.icons.get(it.name));
  else box.textContent = initials(it.name);
}

function newItem(doc) {
  const item = h(doc, 'button', 'z-orbit__item', { type: 'button', role: 'radio' });
  const meter = h(doc, 'span', 'z-orbit__meter z-meter z-meter--inline', { 'aria-hidden': 'true' });
  meter.append(h(doc, 'span', 'z-meter__bar'));
  item.append(h(doc, 'span', 'z-orbit__icon', { 'aria-hidden': 'true' }), h(doc, 'span', 'z-orbit__name', { 'data-z-tip': '' }), meter, h(doc, 'span', 'z-orbit__summary'));
  return item;
}

/** The list column, reconciled in place by data-id so a focused item keeps focus across updates. */
function paintList(host, st, model) {
  const doc = host.ownerDocument;
  const { headTitle, headName, list } = st.parts;
  const sel = model.active.find((i) => i.id === model.selected) ?? null;
  // actives over all the projects kept (active and inactive)
  headTitle.textContent = `${model.listTitle} (${model.active.length}/${model.active.length + model.inactive.length})`;
  headName.textContent = sel ? sel.name : '';
  list.setAttribute('aria-label', model.listTitle);
  const existing = new Map(Array.from(list.children).map((c) => [c.getAttribute('data-id'), c]));
  const used = new Set();
  model.active.forEach((it, i) => {
    let item = existing.get(it.id);
    if (!item) item = newItem(doc);
    used.add(item);
    const on = it.id === model.selected;
    item.setAttribute('data-id', it.id);
    item.setAttribute('aria-checked', on ? 'true' : 'false');
    item.setAttribute('tabindex', on ? '0' : '-1');
    const key = iconKey(st, it);
    if (st.iconKeys.get(item) !== key) {
      fillIcon(doc, st, item.querySelector('.z-orbit__icon'), it);
      st.iconKeys.set(item, key);
    }
    item.querySelector('.z-orbit__name').textContent = it.name;
    const meter = item.querySelector('.z-orbit__meter');
    if (it.progress === null) { meter.style.removeProperty('--z-value'); meter.setAttribute('data-empty', ''); } else { meter.style.setProperty('--z-value', String(it.progress)); meter.removeAttribute('data-empty'); }
    item.querySelector('.z-orbit__summary').textContent = it.summary || (it.progress === null ? '' : `prog ${Math.round(it.progress)}%`);
    if (list.children[i] !== item) list.insertBefore(item, list.children[i] ?? null);
  });
  for (const c of existing.values()) if (!used.has(c)) c.remove();
}

/** The text of the real data for screen readers. Decorative bars are never in it. */
function paintReadout(st, model) {
  const parts = [];
  if (model.active.length) {
    parts.push(`Projetos ativos: ${model.active.map((i) => (i.progress === null ? i.name : `${i.name}, progresso ${Math.round(i.progress)}%`)).join('; ')}.`);
  }
  if (model.inactive.length) parts.push(`Projetos inativos: ${model.inactive.map((i) => i.name).join(', ')}.`);
  if (model.infra.length) parts.push(`Infra: ${model.infra.map((i) => `${i.label} ${Math.round(i.value)}% ${STATE_WORD[infraState(i.value)]}`).join('; ')}.`);
  st.parts.readout.textContent = parts.join(' ');
}

function cssNumber(host, name, fallback) {
  try {
    const n = parseFloat(globalThis.getComputedStyle?.(host).getPropertyValue(name));
    return Number.isFinite(n) ? n : fallback;
  } catch {
    return fallback;
  }
}

/** Host and dial size in px; the svg uses them as its viewBox, so one unit is one css pixel. */
function measure(host, st) {
  const hr = host.getBoundingClientRect();
  const dr = st.parts.dial.getBoundingClientRect();
  const dial = dr.width > 0 ? dr.width : DIAL_FALLBACK;
  const w = hr.width > 0 ? hr.width : dial;
  const hh = hr.height > 0 ? hr.height : dial;
  return { w, h: hh, dial, cx: dr.left - hr.left + dial / 2, cy: dr.top - hr.top + dial / 2 };
}

/**
 * The final bars of the three rings, in degrees (no DOM). Each bar: { key, a0, a1, state?, decor? }. A half or a ring without the
 * data that sizes it is decoration from the seed.
 */
export function computeRings(model, seed, { min = 4, gap = 6 } = {}) {
  const ring = model.active.slice(0, RING_ACTIVE);
  const left = ring.some((i) => i.progress !== null)
    ? layoutActive(ring, { min, gap }).map((b) => ({ key: `active:${b.id}`, a0: b.a0, a1: b.a1, ...(ring.find((i) => i.id === b.id)?.progress === null ? { decor: true } : {}) }))
    : layoutDecor('active', seed, { gap }).map((b) => ({ key: b.id, a0: b.a0, a1: b.a1, decor: true }));
  const right = model.inactive.some((i) => i.updated !== null)
    ? layoutInactive(model.inactive, seed, { gap }).map((b) => ({ key: `inactive:${b.id}`, a0: b.a0, a1: b.a1 }))
    : layoutDecor('inactive', seed, { gap }).map((b) => ({ key: b.id, a0: b.a0, a1: b.a1, decor: true }));
  const outer = model.infra.length
    ? layoutInfra(model.infra, seed, { min, gap }).map((b) => ({ key: `infra:${b.id}`, a0: b.a0, a1: b.a1, state: b.state }))
    : layoutDecor('infra', seed, { gap }).map((b) => ({ key: b.id, a0: b.a0, a1: b.a1, decor: true }));
  return { left, right, outer };
}

/** Bars for the current model and the css min and gap (the final state, no animation). */
function currentBars(host, st) {
  return computeRings(st.model, host.dataset.zSeed ?? 'orbit', { min: cssNumber(host, '--z-orbit-min', 4), gap: cssNumber(host, '--z-orbit-gap', 6) });
}

/** Builds the ring groups and the tracks once; later calls only move things. */
function ringsDom(host, st) {
  if (st.rings) return st.rings;
  const doc = host.ownerDocument;
  const outer = s(doc, 'g', null, 'z-orbit__ring z-orbit__ring--outer');
  const outerTrack = s(doc, 'circle', null, 'z-orbit__track');
  outer.append(outerTrack);
  const middle = s(doc, 'g', null, 'z-orbit__ring z-orbit__ring--middle');
  const trackA = s(doc, 'path', null, 'z-orbit__track');
  const trackB = s(doc, 'path', null, 'z-orbit__track');
  middle.append(trackA, trackB);
  // (6) the convergence point, on the core edge at 3 o'clock; the wires start here and go in this group, under the dot
  const wires = s(doc, 'g', null, 'z-orbit__ring z-orbit__ring--wires');
  const point = s(doc, 'circle', { r: 3.5 }, 'z-orbit__point');
  wires.append(point);
  st.parts.svg.append(outer, middle, wires);
  st.rings = { outer, middle, wires, outerTrack, trackA, trackB, point, header: null, itemWires: new Map(), paths: { outer: new Map(), left: new Map(), right: new Map() } };
  return st.rings;
}

/** Keeps one path per bar key in `group`: creates the new ones, updates the old ones, removes the gone ones. */
function syncBars(doc, group, map, list, cx, cy, r, extra) {
  const seen = new Set();
  for (const b of list) {
    seen.add(b.key);
    let p = map.get(b.key);
    if (!p) {
      p = s(doc, 'path', { 'data-bar': b.key, ...extra }, 'z-orbit__bar');
      map.set(b.key, p);
      group.append(p);
    }
    p.setAttribute('d', arcPath(cx, cy, r, b.a0, b.a1));
    if (b.state) p.setAttribute('data-state', b.state); else p.removeAttribute('data-state');
    if (b.decor) { p.setAttribute('data-decor', ''); p.setAttribute('aria-hidden', 'true'); } else { p.removeAttribute('data-decor'); p.removeAttribute('aria-hidden'); }
  }
  for (const [key, p] of map) if (!seen.has(key)) { p.remove(); map.delete(key); }
}

function drawRings(host, st, bars) {
  const doc = host.ownerDocument;
  const dom = ringsDom(host, st);
  const m = measure(host, st);
  const half = m.dial / 2;
  const r = { outer: Math.max(1, half - INSET.outer), middle: Math.max(1, half - INSET.middle), inactive: Math.max(1, half - INSET.inactive), core: Math.max(1, half - INSET.core) };
  st.size = `${m.w}x${m.h}x${m.dial}`;
  const { svg } = st.parts;
  svg.setAttribute('viewBox', `0 0 ${m.w} ${m.h}`);
  svg.setAttribute('preserveAspectRatio', 'none');
  for (const [k, v] of Object.entries({ cx: m.cx, cy: m.cy, r: r.outer })) dom.outerTrack.setAttribute(k, v);
  dom.trackA.setAttribute('d', arcPath(m.cx, m.cy, r.middle, 183, 357));
  dom.trackB.setAttribute('d', arcPath(m.cx, m.cy, r.middle, 3, 177));
  dom.point.setAttribute('cx', m.cx + r.core - ANCHOR_IN);
  dom.point.setAttribute('cy', m.cy);
  syncBars(doc, dom.outer, dom.paths.outer, bars.outer ?? [], m.cx, m.cy, r.outer, null);
  syncBars(doc, dom.middle, dom.paths.left, bars.left ?? [], m.cx, m.cy, r.middle, { 'data-half': 'left' });
  syncBars(doc, dom.middle, dom.paths.right, bars.right ?? [], m.cx, m.cy, r.inactive, { 'data-half': 'right' });
  st.geometry = { ...m, r };
}

/**
 * Draws a computed bar list ({ left, right, outer }, as computeRings returns) on the host's rings, in place: a path is created,
 * updated (its d) or removed only when its data-bar key appears, changes or goes. Task 8 calls this on every frame with tweened bars.
 */
export function paintRings(host, bars) {
  const st = states.get(host);
  if (st?.parts) drawRings(host, st, bars);
}

/** Rect of `node` relative to the host's box. */
function relRect(host, node) {
  const hr = host.getBoundingClientRect();
  const r = node.getBoundingClientRect();
  return { left: r.left - hr.left, right: r.right - hr.left, top: r.top - hr.top, height: r.height };
}

/**
 * The connectors: one from the convergence point to the head rule, one per active item to its left-middle point; only the
 * header's and the selected item's carry data-active. Reads the layout, so it runs after paints, resizes and selections.
 */
export function paintWires(host) {
  const st = states.get(host);
  if (!st?.parts || !st.geometry || !st.model) return;
  const doc = host.ownerDocument;
  const dom = ringsDom(host, st);
  const from = { x: st.geometry.cx + st.geometry.r.core - ANCHOR_IN, y: st.geometry.cy };
  const wire = () => s(doc, 'path', null, 'z-orbit__wire');
  if (!dom.header) {
    dom.header = wire();
    dom.header.setAttribute('data-header', '');
    dom.header.setAttribute('data-active', 'true');
    dom.wires.insertBefore(dom.header, dom.point);
  }
  const rule = relRect(host, st.parts.rule);
  const y = rule.top + rule.height / 2;
  dom.header.setAttribute('d', wireToHeader(from, { x: rule.left, y }, { x: rule.right, y }));
  const seen = new Set();
  for (const item of st.parts.list.children) {
    const id = item.getAttribute('data-id');
    seen.add(id);
    let w = dom.itemWires.get(id);
    if (!w) {
      w = wire();
      w.setAttribute('data-wire', id);
      dom.itemWires.set(id, w);
      dom.wires.insertBefore(w, dom.point);
    }
    const r = relRect(host, item);
    w.setAttribute('d', wireToItem(from, { x: r.left, y: r.top + r.height / 2 }));
    if (id === st.model.selected) w.setAttribute('data-active', 'true'); else w.removeAttribute('data-active');
  }
  for (const [id, w] of dom.itemWires) if (!seen.has(id)) { w.remove(); dom.itemWires.delete(id); }
}

// ---------------------------------------------------------------------------
// Animation: one rAF loop per host tweens the displayed bars (st.shown) to the target (st.target) over --z-dur-slow.
// ---------------------------------------------------------------------------

/** `--z-dur-slow` of the host in ms; 0 when it is missing, unparsable or zero (reduced motion zeroes the token). */
function cssDuration(host, name) {
  try {
    const m = /^\s*(-?[\d.]+)\s*(ms|s)\s*$/.exec(globalThis.getComputedStyle?.(host).getPropertyValue(name) ?? '');
    const n = m ? parseFloat(m[1]) * (m[2] === 's' ? 1000 : 1) : 0;
    return Number.isFinite(n) && n > 0 ? n : 0;
  } catch {
    return 0;
  }
}

const RING_KEYS = ['left', 'right', 'outer'];
const keyed = (list) => (list ?? []).map((b) => ({ ...b, id: b.key }));
function tweenRings(from, to, t) {
  const out = {};
  for (const k of RING_KEYS) out[k] = tween(keyed(from[k]), keyed(to[k]), t);
  return out;
}

function stopAnim(st) {
  if (st.raf !== null) globalThis.cancelAnimationFrame?.(st.raf);
  if (st.watchdog !== null) clearTimeout(st.watchdog);
  st.raf = null;
  st.watchdog = null;
  st.anim = null;
}

function frame(host, st, ts) {
  const a = st.anim;
  st.raf = null;
  if (!a || states.get(host) !== st) return;
  if (a.t0 === null) a.t0 = ts;
  const k = Math.min(1, (ts - a.t0) / a.dur);
  if (k >= 1) {
    stopAnim(st);
    st.shown = a.to;
    drawRings(host, st, a.to);
    paintWires(host);
    return;
  }
  st.shown = tweenRings(a.from, a.to, ease(k));
  drawRings(host, st, st.shown);
  st.raf = globalThis.requestAnimationFrame((t) => frame(host, st, t));
}

/** Brings the rings to the bars of the current model: directly (first paint, reduced motion, hidden tab) or by a tween from what is shown. */
function moveRings(host, st) {
  const to = currentBars(host, st);
  const same = st.target && JSON.stringify(st.target) === JSON.stringify(to);
  if (same && st.anim) return; // already heading there
  const dur = cssDuration(host, '--z-dur-slow');
  const from = st.shown;
  stopAnim(st);
  st.target = to;
  if (same || !from || dur <= 0 || host.ownerDocument.hidden || typeof globalThis.requestAnimationFrame !== 'function') {
    st.shown = to;
    drawRings(host, st, to);
    return;
  }
  const anim = { from, to, dur, t0: null };
  st.anim = anim;
  st.raf = globalThis.requestAnimationFrame((t) => frame(host, st, t));
  // rAF can stall while the page still reports visible (webviews, throttled frames): finish the tween anyway
  st.watchdog = setTimeout(() => {
    if (states.get(host) !== st || st.anim !== anim) return;
    stopAnim(st);
    st.shown = to;
    drawRings(host, st, to);
    paintWires(host);
  }, dur + 250);
}

function paint(host, st) {
  if (!st.parts) skeleton(host, st);
  paintCore(host, st, st.model);
  paintList(host, st, st.model);
  paintReadout(st, st.model);
  moveRings(host, st);
  paintWires(host);
}

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------

function apply(host, st, data) {
  if (!isObj(data)) {
    host.setAttribute('data-state', 'stale');
    return false;
  }
  st.tick++;
  const model = normalize(data);
  // The user's choice outlives a refresh: data.selected only applies on first load or when its value differs from the last
  // payload's; a selection that is no longer an active id falls back to normalize's pick.
  const incoming = text(data.selected);
  if (st.model && incoming === st.lastSel && model.active.some((i) => i.id === st.selected)) model.selected = st.selected;
  st.lastSel = incoming;
  st.selected = model.selected;
  st.model = model;
  paint(host, st);
  host.removeAttribute('data-state');
  return true;
}

const MAX_LOAD_MS = 30000;

function abortLoad(st) {
  if (st.loadTimer !== null) clearTimeout(st.loadTimer);
  st.loadTimer = null;
  st.abort?.abort();
  st.abort = null;
}

async function load(host, st) {
  const tick = ++st.tick;
  const url = safeUrl(host.getAttribute('data-z-src'));
  abortLoad(st);
  const ctl = typeof AbortController === 'function' ? new AbortController() : null;
  st.abort = ctl;
  const secs = Number(host.getAttribute('data-z-refresh'));
  st.loadTimer = ctl ? setTimeout(() => { if (st.abort === ctl && states.get(host) === st) host.setAttribute('data-state', 'stale'); ctl.abort(); }, Math.min(secs > 0 ? secs * 1000 : MAX_LOAD_MS, MAX_LOAD_MS)) : null;
  try {
    if (!url) throw new Error('unsafe or missing url');
    const res = await globalThis.fetch(url, ctl ? { signal: ctl.signal } : undefined);
    if (!res.ok) throw new Error(`http ${res.status}`);
    const data = await res.json();
    if (states.get(host) !== st || tick !== st.tick) return; // destroyed, or newer data (an update or a later fetch) won
    if (!isObj(data)) throw new Error('not an object');
    apply(host, st, data);
  } catch {
    if (states.get(host) === st && tick === st.tick) host.setAttribute('data-state', 'stale');
  } finally {
    if (st.abort === ctl) { clearTimeout(st.loadTimer); st.loadTimer = null; st.abort = null; }
  }
}

function inlineData(host) {
  const tag = host.querySelector('script.z-orbit__data[type="application/json"]');
  if (!tag) return null;
  try {
    const data = JSON.parse(tag.textContent);
    return isObj(data) ? data : null;
  } catch {
    return null;
  }
}

export function init(host) {
  if (states.has(host)) return;
  const st = { model: null, parts: null, geometry: null, size: '', observer: null, timer: null, tick: 0, icons: new Map(), iconKeys: new WeakMap(), rings: null, shown: null, target: null, anim: null, raf: null, watchdog: null, abort: null, loadTimer: null, coreKey: null, selected: null, lastSel: null, onClick: null, onKey: null, onTip: null, offTip: null };
  states.set(host, st);

  // Clicks: an item selects, the action button of the core fires z-orbit:action.
  st.onClick = (e) => {
    const item = e.target?.closest?.('.z-orbit__item');
    if (item?.getAttribute('data-id')) {
      select(host, item.getAttribute('data-id'));
      return;
    }
    const act = e.target?.closest?.('.z-orbit__action');
    if (!act || !act.matches('button') || act.getAttribute('aria-busy') === 'true') return;
    const it = st.model?.active.find((i) => i.id === st.model.selected);
    host.dispatchEvent(new CustomEvent('z-orbit:action', { bubbles: true, detail: { id: it?.id ?? null, action: it?.action?.label ?? '' } }));
  };
  host.addEventListener('click', st.onClick);

  // Radio-group keys on the list; focus follows the selection.
  st.onKey = (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey) return; // browser and OS shortcuts (Alt+Arrow is back)
    const item = e.target?.closest?.('.z-orbit__item');
    const ids = st.model?.active.map((i) => i.id) ?? [];
    if (!item || !ids.length) return;
    const at = ids.indexOf(item.getAttribute('data-id'));
    const n = ids.length;
    const to = { ArrowDown: at + 1, ArrowRight: at + 1, ArrowUp: at - 1, ArrowLeft: at - 1, Home: 0, End: n - 1 }[e.key];
    if (to === undefined || at < 0) return;
    e.preventDefault?.();
    const id = ids[((to % n) + n) % n];
    select(host, id);
    Array.from(st.parts.list.children).find((c) => c.getAttribute('data-id') === id)?.focus();
  };
  host.addEventListener('keydown', st.onKey);

  // the full-text tip: hover or focus on a cut line opens it, leaving closes it
  st.onTip = (e) => showTip(host, st, e.target?.closest?.('[data-z-tip], .z-orbit__action, .z-orbit__item') ?? null);
  st.offTip = () => st.parts?.tip.setAttribute('hidden', '');
  for (const t of ['pointerover', 'focusin']) host.addEventListener(t, st.onTip);
  for (const t of ['pointerout', 'focusout']) host.addEventListener(t, st.offTip);

  if (typeof globalThis.ResizeObserver === 'function') {
    st.observer = new globalThis.ResizeObserver(() => {
      if (!st.parts) return;
      const m = measure(host, st);
      // a running tween redraws every frame with the new size; never jump to its end from here
      if (!st.anim && `${m.w}x${m.h}x${m.dial}` !== st.size) drawRings(host, st, st.shown ?? currentBars(host, st));
      paintWires(host);
    });
    st.observer.observe(host);
  }

  const inline = inlineData(host);
  if (inline) apply(host, st, inline);

  if (host.hasAttribute('data-z-src')) {
    load(host, st);
    const secs = Number(host.getAttribute('data-z-refresh'));
    if (secs > 0) st.timer = setInterval(() => load(host, st), secs * 1000);
  }
}

/** Draws `data` (the same shape as the JSON). Binds the host first when it was not bound. A non-object keeps the drawing and marks it stale. */
export function update(host, data) {
  if (!states.has(host)) init(host);
  apply(host, states.get(host), data);
}

/**
 * Focuses an active item by id (what the click and the keys call). An id that is not an active item, or is already selected, is
 * ignored. Fires z-orbit:select {id} and puts the new name in the live region.
 */
export function select(host, id) {
  const st = states.get(host);
  if (!st?.model || st.model.selected === id || !st.model.active.some((i) => i.id === id)) return;
  st.model.selected = id;
  st.selected = id;
  paintCore(host, st, st.model);
  paintList(host, st, st.model);
  paintWires(host);
  st.parts.live.textContent = `Foco: ${st.model.active.find((i) => i.id === id).name}`;
  host.dispatchEvent(new CustomEvent('z-orbit:select', { bubbles: true, detail: { id } }));
}

/** Stops everything init started and removes what it generated; init may run again. */
export function destroy(host) {
  const st = states.get(host);
  if (!st) return;
  states.delete(host);
  stopAnim(st);
  abortLoad(st);
  if (st.timer !== null) clearInterval(st.timer);
  st.observer?.disconnect();
  host.removeEventListener('click', st.onClick);
  host.removeEventListener('keydown', st.onKey);
  for (const t of ['pointerover', 'focusin']) host.removeEventListener(t, st.onTip);
  for (const t of ['pointerout', 'focusout']) host.removeEventListener(t, st.offTip);
  if (st.parts) for (const n of [st.parts.dial, st.parts.aside, st.parts.readout, st.parts.live, st.parts.svg, st.parts.tip]) n.remove();
  host.removeAttribute('data-state');
}
