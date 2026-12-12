// z-orbit module, Task 7: selection, keyboard, wires, live region, cleanup.
import { test, mock, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document as fakeDoc } from './dom.mjs';
import * as orbit from '../src/js/orbit.js';

const DATA = {
  selected: 'uzstore',
  items: [
    { id: 'uzstore', name: 'UZStore', progress: 68, action: { label: 'rodar' } },
    { id: 'z-cockpit', name: 'z-cockpit', progress: 42, action: { label: 'abrir', href: 'https://example.com/x' } },
    { id: 'homelab', name: 'Homelab', progress: 61 },
    { id: 'z-arquivo', name: 'z-arquivo', active: false, updated: '2026-10-14' },
  ],
  infra: [{ id: 'cpu', label: 'CPU', value: 34 }],
};
const made = [];
function host(data, attrs = {}) {
  const kids = data ? [el('script', { class: 'z-orbit__data', type: 'application/json' }, [JSON.stringify(data)])] : [];
  const h = el('div', { class: 'z-orbit', 'data-z': 'orbit', 'data-z-seed': 's', ...attrs }, kids);
  root([h]);
  made.push(h);
  return h;
}
const q = (h, sel) => h.querySelector(sel);
const all = (h, sel) => Array.from(h.querySelectorAll(sel));
const items = (h) => all(h, '.z-orbit__item');
const key = (node, k) => {
  return { defaultPrevented: !node.dispatchEvent({ type: 'keydown', key: k }) };
};

afterEach(() => {
  for (const h of made.splice(0)) orbit.destroy(h);
  mock.timers.reset();
  delete globalThis.ResizeObserver;
  delete globalThis.fetch;
  fakeDoc.activeElement = null;
});

test('clicking an item selects it', () => {
  const h = host(DATA);
  orbit.init(h);
  const seen = [];
  h.addEventListener('z-orbit:select', (e) => seen.push(e.detail));
  const second = items(h)[1];
  second.dispatchEvent({ type: 'click' });
  assert.equal(items(h).filter((i) => i.getAttribute('aria-checked') === 'true').length, 1);
  assert.equal(second.getAttribute('aria-checked'), 'true');
  assert.deepEqual(items(h).filter((i) => i.getAttribute('tabindex') === '0'), [second]);
  assert.equal(q(h, '.z-orbit__title').textContent, 'z-cockpit');
  assert.equal(q(h, '.z-orbit__head-name').textContent, 'z-cockpit');
  assert.deepEqual(seen, [{ id: 'z-cockpit' }]);
  second.dispatchEvent({ type: 'click' });
  assert.equal(seen.length, 1, 'selecting what is already selected is silent');
});

test('arrow keys, Home and End move the selection', () => {
  const h = host(DATA);
  orbit.init(h);
  const list = items(h);
  const sel = () => items(h).findIndex((i) => i.getAttribute('aria-checked') === 'true');
  assert.equal(sel(), 0);
  assert.equal(key(list[0], 'ArrowDown').defaultPrevented, true);
  assert.equal(sel(), 1);
  assert.equal(fakeDoc.activeElement, list[1], 'focus follows the selection');
  key(list[1], 'ArrowRight');
  assert.equal(sel(), 2);
  key(list[2], 'ArrowDown');
  assert.equal(sel(), 0, 'wraps at the end');
  key(list[0], 'ArrowUp');
  assert.equal(sel(), 2, 'wraps at the start');
  key(list[2], 'ArrowLeft');
  assert.equal(sel(), 1);
  key(list[1], 'Home');
  assert.equal(sel(), 0);
  key(list[0], 'End');
  assert.equal(sel(), 2);
  assert.equal(key(list[2], 'a').defaultPrevented, false, 'other keys are left alone');
});

test('wires: one to the header, one active to the selected item, the rest inactive', () => {
  const h = host(DATA);
  h._rect = { top: 10, left: 20, bottom: 490, right: 1020, width: 1000, height: 480 };
  orbit.init(h);
  const list = items(h);
  list[0]._rect = { top: 50, left: 600, bottom: 90, right: 900, width: 300, height: 40 };
  list[1]._rect = { top: 100, left: 600, bottom: 140, right: 900, width: 300, height: 40 };
  list[2]._rect = { top: 150, left: 600, bottom: 190, right: 900, width: 300, height: 40 };
  const wires = () => all(h, '.z-orbit__wire');
  const active = () => wires().filter((w) => w.hasAttribute('data-active'));
  orbit.select(h, 'z-cockpit');
  orbit.select(h, 'uzstore'); // a selection redraws the wires with the rects stubbed above
  assert.equal(wires().length, 4);
  assert.equal(active().length, 2, 'the header wire and the selected item wire');
  const first = wires().find((w) => w.getAttribute('data-wire') === 'uzstore');
  assert.ok(first.hasAttribute('data-active'));
  assert.ok(first.getAttribute('d').endsWith('L 580 60'), first.getAttribute('d'));
  orbit.select(h, 'homelab');
  assert.equal(wires().length, 4);
  assert.equal(active().length, 2);
  const mine = wires().find((w) => w.getAttribute('data-wire') === 'homelab');
  assert.ok(mine.hasAttribute('data-active'));
  assert.ok(mine.getAttribute('d').endsWith('L 580 160'), mine.getAttribute('d'));
  assert.equal(first.hasAttribute('data-active'), false, 'the old item wire went inactive');
  const g = q(h, '.z-orbit__ring--wires');
  assert.equal(g.children[g.children.length - 1], q(h, '.z-orbit__point'), 'the point is drawn over the wires');
});

test('wires follow the observer and an update that changes the list', () => {
  const observers = [];
  globalThis.ResizeObserver = class { constructor(cb) { this.cb = cb; observers.push(this); } observe() {} disconnect() {} };
  const h = host(DATA);
  orbit.init(h);
  items(h)[0]._rect = { top: 50, left: 600, bottom: 90, right: 900, width: 300, height: 40 };
  observers[0].cb([]);
  const mine = all(h, '.z-orbit__wire').find((w) => w.getAttribute('data-wire') === 'uzstore');
  assert.ok(mine.getAttribute('d').endsWith('L 600 -30'), mine.getAttribute('d'));
  const next = JSON.parse(JSON.stringify(DATA));
  next.items = next.items.filter((i) => i.id !== 'homelab');
  orbit.update(h, next);
  assert.equal(all(h, '.z-orbit__wire').length, 3, 'a removed item loses its wire');
});

test('the live region announces the focus change only', () => {
  const h = host(DATA);
  orbit.init(h);
  const live = q(h, '[aria-live]');
  assert.ok(live, 'no live region');
  assert.equal(live.getAttribute('aria-live'), 'polite');
  assert.equal(live.textContent, '');
  orbit.select(h, 'homelab');
  assert.match(live.textContent, /Homelab/);
  const said = live.textContent;
  const next = JSON.parse(JSON.stringify(DATA));
  next.items[2].progress = 10;
  next.items[0].name = 'Outro';
  orbit.update(h, next);
  assert.equal(live.textContent, said, 'update() does not announce');
  assert.equal(all(h, '[aria-live]').length, 1);
});

test('an action without href is a button that fires z-orbit:action; with href it is a link and no event fires', () => {
  const h = host(DATA);
  orbit.init(h);
  const seen = [];
  h.addEventListener('z-orbit:action', (e) => seen.push(e.detail));
  const btn = q(h, '.z-orbit__action');
  assert.equal(btn.tagName, 'button');
  btn.dispatchEvent({ type: 'click' });
  assert.equal(seen.length, 1);
  assert.equal(seen[0].id, 'uzstore');
  orbit.select(h, 'z-cockpit');
  const link = q(h, '.z-orbit__action');
  assert.equal(link.tagName, 'a');
  link.dispatchEvent({ type: 'click' });
  assert.equal(seen.length, 1);
});

test('destroy removes everything it added and init again works once', async () => {
  mock.timers.enable({ apis: ['setInterval'] });
  let calls = 0;
  globalThis.fetch = async () => { calls++; return { ok: true, json: async () => DATA }; };
  const observers = [];
  globalThis.ResizeObserver = class { constructor(cb) { this.cb = cb; this.live = false; observers.push(this); } observe() { this.live = true; } disconnect() { this.live = false; } };
  const h = host(null, { 'data-z-src': '/x.json', 'data-z-refresh': '10' });
  orbit.init(h);
  await new Promise((r) => setImmediate(r));
  assert.equal(calls, 1);
  const seen = [];
  h.addEventListener('z-orbit:select', (e) => seen.push(e.detail));
  const stale = items(h)[1];
  orbit.destroy(h);
  assert.equal(all(h, 'svg').length, 0, 'no svg is left');
  assert.equal(all(h, '.z-orbit__item').length, 0);
  assert.equal(h.children.length, 0, 'nothing generated is left');
  assert.equal(observers[0].live, false);
  assert.equal(h.listeners.get('click')?.size ?? 0, 0);
  assert.equal(h.listeners.get('keydown')?.size ?? 0, 0);
  mock.timers.tick(60000);
  assert.equal(calls, 1, 'no interval is left');
  h.dispatchEvent({ type: 'click', target: stale });
  assert.equal(seen.length, 0, 'a click does nothing');
  orbit.init(h);
  await new Promise((r) => setImmediate(r));
  assert.equal(all(h, 'svg.z-orbit__svg').length, 1);
  assert.equal(all(h, '.z-orbit__core').length, 1);
  items(h)[1].dispatchEvent({ type: 'click' });
  assert.equal(seen.length, 1, 'exactly one listener after init again');
});
