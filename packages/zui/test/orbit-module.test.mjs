import { test, mock, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { el, root } from './dom.mjs';
import * as orbit from '../src/js/orbit.js';

const DATA = {
  title: 'Projeto (foco)',
  listTitle: 'Projetos ativos',
  selected: 'uzstore',
  items: [
    { id: 'uzstore', name: 'UZStore', icon: 'box', active: true, progress: 68,
      status: { label: 'Estágio', value: 'Em movimento', state: 'ok' },
      groups: [{ label: 'Operacional', value: 100, unit: '%' }, { label: 'Progresso', value: 68, unit: '%' }],
      action: { label: 'definir melhoria', href: '#x', running: false }, summary: 'op 100% | prog 68%' },
    { id: 'z-cockpit', name: 'z-cockpit', active: true, progress: 42 },
    { id: 'homelab', name: 'Homelab', active: true, progress: 61 },
    { id: 'z-arquivo', name: 'z-arquivo', active: false, updated: '2026-10-14T09:30:00-03:00' },
    { id: 'legado', name: 'legado', active: false, updated: '2026-02-10T09:30:00-03:00' },
  ],
  infra: [
    { id: 'cpu', label: 'CPU', value: 34 },
    { id: 'mem', label: 'Memória', value: 71 },
    { id: 'wan', label: 'Internet', value: 95 },
  ],
};
const clone = (o) => JSON.parse(JSON.stringify(o));

const made = [];
function host(data, attrs = {}, children = []) {
  const kids = [...children];
  if (data) kids.push(el('script', { class: 'z-orbit__data', type: 'application/json' }, [JSON.stringify(data)]));
  const h = el('div', { class: 'z-orbit', 'data-z': 'orbit', 'data-z-seed': 'seed', ...attrs }, kids);
  root([h]);
  made.push(h);
  return h;
}
const q = (h, sel) => h.querySelector(sel);
const all = (h, sel) => Array.from(h.querySelectorAll(sel));
const bars = (h, prefix) => all(h, '.z-orbit__bar').filter((b) => (b.getAttribute('data-bar') ?? '').startsWith(prefix));
const sig = (h) => all(h, '.z-orbit__bar').map((b) => `${b.getAttribute('data-bar')}|${b.getAttribute('d')}`).join('\n');

afterEach(() => {
  for (const h of made.splice(0)) orbit.destroy(h);
  mock.timers.reset();
  delete globalThis.fetch;
  delete globalThis.ResizeObserver;
});

test('normalize clamps, coerces and picks a valid selection', () => {
  const m = orbit.normalize({
    selected: 'ghost',
    items: [
      { id: 'a', name: 'A', progress: 140 },
      { id: 'b', name: 'B', progress: -5 },
      { id: 'c', name: 'C', progress: '68' },
      { id: 'd', name: 'D', progress: NaN },
      { id: 'e', name: 'E', progress: 'abc' },
    ],
    infra: [{ id: 'cpu', label: 'CPU', value: 250 }, { id: 'x', label: 'X', value: 'nope' }],
  });
  assert.deepEqual(m.active.map((i) => i.progress), [100, 0, 68, null, null]);
  assert.equal(m.selected, 'a', 'a selected id that does not exist falls back to the first active item');
  assert.deepEqual(m.infra.map((i) => [i.id, i.value]), [['cpu', 100]], 'infra clamps and drops entries without a number');
  const inactive = orbit.normalize({ selected: 'z', items: [{ id: 'z', name: 'Z', active: false }, { id: 'a', name: 'A' }] });
  assert.equal(inactive.selected, 'a', 'an inactive item cannot be the focus');
  assert.deepEqual(inactive.inactive.map((i) => i.id), ['z']);
});

test('normalize with no active items selects nothing; bad input gives an empty model', () => {
  const m = orbit.normalize({ selected: 'z', items: [{ id: 'z', name: 'Z', active: false }] });
  assert.equal(m.selected, null);
  for (const bad of [null, undefined, 5, 'x', [], { items: 'no' }]) {
    const e = orbit.normalize(bad);
    assert.equal(e.selected, null);
    assert.deepEqual([e.active.length, e.inactive.length, e.infra.length], [0, 0, 0]);
  }
});

test('normalize drops unsafe urls and keeps http, https and relative ones', () => {
  const m = orbit.normalize({ items: [
    { id: 'a', name: 'A', image: 'javascript:alert(1)', action: { label: 'x', href: ' JaVa\nScript:alert(1)' } },
    { id: 'b', name: 'B', image: '/capturas/b.webp', action: { label: 'x', href: 'https://example.com/a' } },
    { id: 'c', name: 'C', image: 'data:image/png;base64,AAAA', action: { label: 'x', href: '#' } },
    { id: 'd', name: 'D', image: 'ftp://x/y.png', action: { label: 'x', href: 'rel/path?a=b:c' } },
  ] });
  const [a, b, c, d] = m.active;
  assert.equal(a.image, null);
  assert.equal(a.action.href, null);
  assert.equal(b.image, '/capturas/b.webp');
  assert.equal(b.action.href, 'https://example.com/a');
  assert.equal(c.image, null);
  assert.equal(c.action.href, '#');
  assert.equal(d.image, null);
  assert.equal(d.action.href, 'rel/path?a=b:c');
});

test('hostile text stays text', () => {
  const evil = '<img src=x onerror=alert(1)>';
  const data = clone(DATA);
  data.items[0].name = evil;
  data.items[0].status.value = evil;
  data.items[0].groups[0].label = evil;
  data.items[0].action = { label: evil, href: 'javascript:alert(1)' };
  data.infra[0].label = evil;
  const h = host(data);
  orbit.init(h);
  assert.equal(q(h, '.z-orbit__title').textContent, evil);
  assert.equal(all(h, 'img').length, 0, 'no element was created from the text');
  assert.match(q(h, '.z-orbit__readout').textContent, /<img src=x/);
  const act = q(h, '.z-orbit__action');
  assert.equal(act.tagName, 'button');
  assert.equal(act.getAttribute('href'), null);
  assert.equal(all(h, 'a').length, 0);
});

test('init reads inline JSON and renders the core, the list and the rings', () => {
  const h = host(DATA);
  orbit.init(h);
  assert.equal(q(h, '.z-orbit__title').textContent, 'UZStore');
  assert.equal(q(h, '.z-orbit__kicker').textContent, 'Projeto (foco)');
  const items = all(h, '.z-orbit__item');
  assert.equal(items.length, 3);
  assert.equal(items[0].getAttribute('role'), 'radio');
  assert.equal(items[0].getAttribute('aria-checked'), 'true');
  assert.equal(items[1].getAttribute('aria-checked'), 'false');
  assert.equal(items[0].getAttribute('tabindex'), '0');
  assert.equal(items[1].getAttribute('tabindex'), '-1');
  assert.equal(q(h, '.z-orbit__list').getAttribute('role'), 'radiogroup');
  assert.equal(q(h, '.z-orbit__summary').textContent, 'op 100% | prog 68%');
  assert.equal(q(h, '.z-orbit__head-name').textContent, 'UZStore');
  assert.equal(q(h, '.z-orbit__status strong').textContent, 'Em movimento');
  assert.equal(all(h, '.z-orbit__groups .z-meter').length, 2);
  const svg = q(h, 'svg.z-orbit__svg');
  assert.equal(svg.getAttribute('aria-hidden'), 'true');
  assert.equal(bars(svg, 'active:').length, 3);
  assert.equal(bars(svg, 'inactive:').length, 2);
  assert.equal(bars(svg, 'infra:').length, 3);
  assert.deepEqual(bars(svg, 'active:').map((b) => b.getAttribute('data-bar')), ['active:uzstore', 'active:z-cockpit', 'active:homelab']);
  assert.equal(bars(svg, 'active:')[0].getAttribute('data-half'), 'left');
  assert.equal(bars(svg, 'inactive:')[0].getAttribute('data-half'), 'right');
  assert.equal(all(svg, '.z-orbit__bar').filter((b) => b.hasAttribute('data-decor')).length, 0);
  assert.equal(all(h, '.z-orbit__svg').length, 1);
});

test('the svg viewBox follows the measured host and dial', () => {
  const h = host(DATA);
  h._rect = { top: 0, left: 0, bottom: 480, right: 1000, width: 1000, height: 480 };
  orbit.init(h);
  const dial = q(h, '.z-orbit__dial');
  dial._rect = { top: 0, left: 0, bottom: 480, right: 480, width: 480, height: 480 };
  orbit.update(h, DATA);
  const svg = q(h, 'svg.z-orbit__svg');
  assert.equal(svg.getAttribute('viewBox'), '0 0 1000 480');
  const tracks = all(svg, '.z-orbit__ring--outer .z-orbit__track');
  assert.equal(tracks[0].getAttribute('r'), '232');
  assert.equal(tracks[0].getAttribute('cx'), '240');
});

test('missing parts become decorative and hidden', () => {
  const data = clone(DATA);
  delete data.infra;
  const h = host(data);
  orbit.init(h);
  const outer = all(h, '.z-orbit__ring--outer .z-orbit__bar');
  assert.ok(outer.length >= 3 && outer.length <= 7);
  assert.ok(outer.every((b) => b.hasAttribute('data-decor') && b.getAttribute('aria-hidden') === 'true'));
  assert.ok(outer.every((b) => /^decor-\d+$/.test(b.getAttribute('data-bar'))));
  assert.doesNotMatch(q(h, '.z-orbit__readout').textContent, /CPU/);

  const full = host(DATA);
  orbit.init(full);
  assert.match(q(full, '.z-orbit__readout').textContent, /CPU 34% ok/);
  assert.match(q(full, '.z-orbit__readout').textContent, /Memória 71% atenção/);
  assert.match(q(full, '.z-orbit__readout').textContent, /Internet 95% crítico/);
  assert.match(q(full, '.z-orbit__readout').textContent, /UZStore, progresso 68%/);
  assert.match(q(full, '.z-orbit__readout').textContent, /z-arquivo/);
});

test('inactive without any updated and actives without progress are decorative; basic mode decorates everything around', () => {
  const data = { selected: 'a', items: [{ id: 'a', name: 'A' }, { id: 'b', name: 'B', active: false }] };
  const h = host(data);
  orbit.init(h);
  const mid = all(h, '.z-orbit__ring--middle .z-orbit__bar');
  assert.ok(mid.length >= 6);
  assert.ok(mid.every((b) => b.hasAttribute('data-decor')));
  assert.ok(all(h, '.z-orbit__ring--outer .z-orbit__bar').every((b) => b.hasAttribute('data-decor')));
  const text = q(h, '.z-orbit__readout').textContent;
  assert.doesNotMatch(text, /decor/);
  assert.equal(q(h, '.z-orbit__title').textContent, 'A');
});

test('decoration is deterministic for a seed', () => {
  const data = { selected: 'a', items: [{ id: 'a', name: 'A' }] };
  const one = host(data);
  const two = host(data);
  orbit.init(one);
  orbit.init(two);
  assert.equal(sig(one), sig(two));
  const other = host(data, { 'data-z-seed': 'other' });
  orbit.init(other);
  assert.notEqual(sig(one), sig(other));
});

test('infra bars carry their state', () => {
  const data = clone(DATA);
  data.infra = [{ id: 'a', label: 'A', value: 34 }, { id: 'b', label: 'B', value: 71 }, { id: 'c', label: 'C', value: 95 }, { id: 'd', label: 'D', value: 60 }, { id: 'e', label: 'E', value: 90 }];
  const h = host(data);
  orbit.init(h);
  assert.deepEqual(bars(h, 'infra:').map((b) => b.getAttribute('data-state')), ['ok', 'warn', 'fail', 'warn', 'fail']);
});

test('the ring takes the first three actives, the list shows all', () => {
  const data = { selected: 'p0', items: Array.from({ length: 5 }, (_, i) => ({ id: `p${i}`, name: `P${i}`, progress: 50 })) };
  const h = host(data);
  orbit.init(h);
  assert.equal(all(h, '.z-orbit__item').length, 5);
  assert.equal(bars(h, 'active:').length, 3);
  assert.match(q(h, '.z-orbit__head-title').textContent, /\(5\/5\)$/);
  const three = host({ selected: 'p0', items: data.items.slice(0, 3) });
  orbit.init(three);
  assert.match(q(three, '.z-orbit__head-title').textContent, /\(3\/3\)$/);
  const none = host({ items: [] });
  orbit.init(none);
  assert.match(q(none, '.z-orbit__head-title').textContent, /\(0\/0\)$/);
});

test('no actives: the core shows "sem foco" and is marked empty', () => {
  const h = host({ items: [{ id: 'z', name: 'Z', active: false, updated: '2026-01-01' }] });
  orbit.init(h);
  assert.equal(q(h, '.z-orbit__title').textContent, 'sem foco');
  assert.ok(q(h, '.z-orbit__core').hasAttribute('data-empty'));
  assert.equal(all(h, '.z-orbit__item').length, 0);
  orbit.update(h, DATA);
  assert.equal(q(h, '.z-orbit__core').hasAttribute('data-empty'), false);
});

test('icons: built-in set, then initials; an svg already in the markup is kept', () => {
  const data = { selected: 'a', items: [
    { id: 'a', name: 'UZStore', icon: 'layers' },
    { id: 'b', name: 'Homelab' },
    { id: 'c', name: 'z cockpit', icon: 'nope' },
    { id: 'd', name: 'Custom' },
  ] };
  const own = el('svg', { viewBox: '0 0 24 24', id: 'mine' });
  const item = el('button', { class: 'z-orbit__item', 'data-id': 'd' }, [el('span', { class: 'z-orbit__icon' }, [own])]);
  const h = host(data, {}, [el('div', { class: 'z-orbit__aside' }, [el('div', { class: 'z-orbit__list' }, [item])])]);
  orbit.init(h);
  const icons = all(h, '.z-orbit__item .z-orbit__icon');
  assert.equal(icons[0].querySelectorAll('svg').length, 1);
  assert.ok(icons[0].querySelector('svg path, svg rect, svg circle'));
  assert.equal(icons[0].textContent, '');
  assert.equal(icons[1].textContent, 'Ho');
  assert.equal(icons[1].querySelectorAll('svg').length, 0);
  assert.equal(icons[2].textContent, 'zc');
  assert.equal(icons[3].querySelector('svg'), own);
  for (const name of ['box', 'layers', 'server', 'globe', 'db']) {
    const x = host({ items: [{ id: 'a', name: 'Aa', icon: name }] });
    orbit.init(x);
    assert.ok(x.querySelector('.z-orbit__icon svg'), name);
  }
  assert.equal(orbit.initials('UZStore'), 'UZ');
  assert.equal(orbit.initials('Home lab'), 'Hl');
  assert.equal(orbit.initials('X'), 'X');
  assert.equal(orbit.initials(''), '?');
});

test('a running action is busy; a button action fires z-orbit:action', () => {
  const data = clone(DATA);
  data.items[0].action = { label: 'rodar', running: true };
  const h = host(data);
  orbit.init(h);
  const act = q(h, '.z-orbit__action');
  assert.equal(act.tagName, 'button');
  assert.equal(act.getAttribute('aria-busy'), 'true');
  const seen = [];
  h.addEventListener('z-orbit:action', (e) => seen.push(e.detail));
  act.dispatchEvent({ type: 'click' });
  assert.equal(seen.length, 0, 'a busy action does nothing');

  data.items[0].action = { label: 'rodar', running: false };
  orbit.update(h, data);
  const idle = q(h, '.z-orbit__action');
  assert.equal(idle.getAttribute('aria-busy'), null);
  idle.dispatchEvent({ type: 'click' });
  assert.deepEqual(seen, [{ id: 'uzstore', action: 'rodar' }]);

  data.items[0].action = { label: 'abrir', href: 'https://example.com/x' };
  orbit.update(h, data);
  const link = q(h, '.z-orbit__action');
  assert.equal(link.tagName, 'a');
  assert.equal(link.getAttribute('href'), 'https://example.com/x');
  link.dispatchEvent({ type: 'click' });
  assert.equal(seen.length, 1, 'a link only navigates');
});

test('the image goes in through setAttribute and only when safe', () => {
  const data = clone(DATA);
  data.items[0].image = '/capturas/uzstore.webp';
  const h = host(data);
  orbit.init(h);
  assert.equal(q(h, 'img.z-orbit__media').getAttribute('src'), '/capturas/uzstore.webp');
  assert.ok(q(h, '.z-orbit__scrim'));
  data.items[0].image = 'javascript:alert(1)';
  orbit.update(h, data);
  assert.equal(q(h, 'img.z-orbit__media'), null);
});

test('update(el, data) redraws and keeps a single svg', () => {
  const h = host(DATA);
  orbit.init(h);
  const next = clone(DATA);
  next.items[0].name = 'Novo';
  orbit.update(h, next);
  assert.equal(q(h, '.z-orbit__title').textContent, 'Novo');
  assert.equal(all(h, '.z-orbit__svg').length, 1);
  assert.equal(all(h, '.z-orbit__item').length, 3);
  const grown = clone(DATA);
  grown.items[1].progress = 100;
  const before = sig(h);
  orbit.update(h, grown);
  assert.notEqual(sig(h), before);
});

test('update on an element that was never initialised binds it first', () => {
  const h = host(null);
  orbit.update(h, DATA);
  assert.equal(q(h, '.z-orbit__title').textContent, 'UZStore');
});

test('data-z-src loads, refreshes and goes stale on failure', async () => {
  mock.timers.enable({ apis: ['setInterval'] });
  let calls = 0;
  let mode = 'ok';
  const next = clone(DATA);
  next.items[0].name = 'Depois';
  globalThis.fetch = async () => {
    calls++;
    if (mode === 'ok') return { ok: true, json: async () => (calls === 1 ? DATA : next) };
    if (mode === 'html') return { ok: true, json: async () => { throw new SyntaxError('Unexpected token <'); } };
    throw new TypeError('network');
  };
  const flush = () => new Promise((r) => setImmediate(r));
  const h = host(null, { 'data-z-src': '/data/orbit.json', 'data-z-refresh': '60' });
  orbit.init(h);
  await flush();
  assert.equal(q(h, '.z-orbit__title').textContent, 'UZStore');
  assert.equal(h.getAttribute('data-state'), null);
  const drawn = sig(h);

  mode = 'fail';
  mock.timers.tick(60000);
  await flush();
  assert.equal(calls, 2);
  assert.equal(h.getAttribute('data-state'), 'stale');
  assert.equal(sig(h), drawn, 'the last drawing stays');
  assert.equal(q(h, '.z-orbit__title').textContent, 'UZStore');

  mode = 'html';
  mock.timers.tick(60000);
  await flush();
  assert.equal(h.getAttribute('data-state'), 'stale', 'a non-JSON response is a failure too');

  mode = 'ok';
  mock.timers.tick(60000);
  await flush();
  assert.equal(h.getAttribute('data-state'), null);
  assert.equal(q(h, '.z-orbit__title').textContent, 'Depois');
});

test('a bad http status or a non-object body is a failure; update() and fetch: the latest data wins', async () => {
  const flush = () => new Promise((r) => setImmediate(r));
  let release;
  globalThis.fetch = () => new Promise((r) => { release = r; });
  const h = host(null, { 'data-z-src': '/x.json' });
  orbit.init(h);
  const late = clone(DATA);
  late.items[0].name = 'Tarde';
  orbit.update(h, DATA); // arrives while the fetch is still pending
  release({ ok: true, json: async () => late });
  await flush();
  assert.equal(q(h, '.z-orbit__title').textContent, 'UZStore', 'the older fetch does not overwrite newer data');

  globalThis.fetch = async () => ({ ok: false, status: 500, json: async () => DATA });
  const bad = host(null, { 'data-z-src': '/x.json' });
  orbit.init(bad);
  await flush();
  assert.equal(bad.getAttribute('data-state'), 'stale');

  globalThis.fetch = async () => ({ ok: true, json: async () => [1, 2] });
  const arr = host(null, { 'data-z-src': '/x.json' });
  orbit.init(arr);
  await flush();
  assert.equal(arr.getAttribute('data-state'), 'stale');

  orbit.update(arr, DATA);
  assert.equal(arr.getAttribute('data-state'), null, 'a good update clears stale');
});

test('data-z-src refuses a javascript: or data: url without calling fetch', async () => {
  let calls = 0;
  globalThis.fetch = async () => { calls++; return { ok: true, json: async () => DATA }; };
  const h = host(null, { 'data-z-src': 'javascript:alert(1)' });
  orbit.init(h);
  await new Promise((r) => setImmediate(r));
  assert.equal(calls, 0);
  assert.equal(h.getAttribute('data-state'), 'stale');
});

test('destroy stops the refresh, disconnects the observer and ignores late responses', async () => {
  mock.timers.enable({ apis: ['setInterval'] });
  let calls = 0;
  globalThis.fetch = async () => { calls++; return { ok: true, json: async () => DATA }; };
  const observers = [];
  globalThis.ResizeObserver = class { constructor(cb) { this.cb = cb; this.live = false; observers.push(this); } observe() { this.live = true; } disconnect() { this.live = false; } };
  const h = host(null, { 'data-z-src': '/x.json', 'data-z-refresh': '10' });
  orbit.init(h);
  await new Promise((r) => setImmediate(r));
  assert.equal(calls, 1);
  assert.equal(observers.length, 1);
  assert.equal(observers[0].live, true);
  orbit.destroy(h);
  assert.equal(observers[0].live, false);
  mock.timers.tick(60000);
  assert.equal(calls, 1, 'no interval is left');
  orbit.init(h);
  await new Promise((r) => setImmediate(r));
  assert.equal(all(h, '.z-orbit__svg').length, 1, 'init after destroy does not duplicate the svg');
  assert.equal(all(h, '.z-orbit__core').length, 1);
  assert.equal(all(h, '.z-orbit__item').length, 3);
});

test('the observer repaints the rings when the size changes, and only then', () => {
  const observers = [];
  globalThis.ResizeObserver = class { constructor(cb) { this.cb = cb; observers.push(this); } observe() {} disconnect() {} };
  const h = host(DATA);
  h._rect = { top: 0, left: 0, bottom: 480, right: 1000, width: 1000, height: 480 };
  orbit.init(h);
  const first = q(h, 'svg.z-orbit__svg');
  assert.equal(first.getAttribute('viewBox'), '0 0 1000 480');
  const before = sig(h);
  observers[0].cb([]);
  assert.equal(sig(h), before);
  h._rect = { top: 0, left: 0, bottom: 300, right: 600, width: 600, height: 300 };
  q(h, '.z-orbit__dial')._rect = { top: 0, left: 0, bottom: 300, right: 300, width: 300, height: 300 };
  observers[0].cb([]);
  assert.equal(q(h, 'svg.z-orbit__svg').getAttribute('viewBox'), '0 0 600 300');
  assert.notEqual(sig(h), before);
  assert.equal(all(h, '.z-orbit__svg').length, 1);
});

test('init replaces a hand-written static svg and reads min and gap from nothing but defaults', () => {
  const stale = el('svg', { class: 'z-orbit__svg', 'data-hand': 'yes' }, [el('path', { class: 'z-orbit__bar', d: 'M 0 0' })]);
  const h = host(DATA, {}, [stale]);
  orbit.init(h);
  const svgs = all(h, 'svg.z-orbit__svg');
  assert.equal(svgs.length, 1);
  assert.equal(svgs[0].getAttribute('data-hand'), null);
});

test('active bars follow the geometry: anchored at the top, counter-clockwise', () => {
  const h = host(DATA);
  h._rect = { top: 0, left: 0, bottom: 480, right: 1000, width: 1000, height: 480 };
  orbit.init(h);
  const act = bars(h, 'active:');
  const startY = (b) => Number(b.getAttribute('d').split(/\s+/)[2]);
  assert.ok(act.every((b) => /^M [\d.-]+ [\d.-]+ A /.test(b.getAttribute('d'))));
  assert.ok(startY(act[0]) < 480 / 2, 'the first bar ends near the top; its start is on the upper half');
});
