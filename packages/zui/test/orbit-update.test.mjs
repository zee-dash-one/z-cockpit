// z-orbit module, fix round 1: in-place reconciliation, selection across updates, fetch ordering, teardown.
import { test, mock, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { el, root, document as fakeDoc } from './dom.mjs';
import * as orbit from '../src/js/orbit.js';

const DATA = {
  selected: 'uzstore',
  items: [
    { id: 'uzstore', name: 'UZStore', icon: 'box', progress: 68, summary: 'op 100% | prog 68%' },
    { id: 'z-cockpit', name: 'z-cockpit', progress: 42 },
    { id: 'homelab', name: 'Homelab', progress: 61 },
    { id: 'z-arquivo', name: 'z-arquivo', active: false, updated: '2026-10-14' },
  ],
  infra: [{ id: 'cpu', label: 'CPU', value: 34 }, { id: 'mem', label: 'Memória', value: 71 }, { id: 'wan', label: 'Internet', value: 95 }],
};
const clone = (o) => JSON.parse(JSON.stringify(o));
const made = [];
function host(data, attrs = {}) {
  const kids = data ? [el('script', { class: 'z-orbit__data', type: 'application/json' }, [JSON.stringify(data)])] : [];
  const h = el('div', { class: 'z-orbit', 'data-z': 'orbit', 'data-z-seed': 'seed', ...attrs }, kids);
  root([h]);
  made.push(h);
  return h;
}
const q = (h, sel) => h.querySelector(sel);
const all = (h, sel) => Array.from(h.querySelectorAll(sel));

afterEach(() => {
  for (const h of made.splice(0)) orbit.destroy(h);
  mock.timers.reset();
  delete globalThis.fetch;
  fakeDoc.activeElement = null;
});

test('source guard: orbit.js never writes html', () => {
  const src = readFileSync(new URL('../src/js/orbit.js', import.meta.url), 'utf8');
  assert.doesNotMatch(src, /innerHTML|outerHTML|insertAdjacentHTML/);
});

test('the list reconciles in place: same elements, focus kept, order and removals followed', () => {
  const h = host(DATA);
  orbit.init(h);
  const before = all(h, '.z-orbit__item');
  before[1].focus();
  assert.equal(fakeDoc.activeElement, before[1]);
  const next = clone(DATA);
  next.items[1].progress = 90;
  next.items[1].summary = 'op 1% | prog 90%';
  orbit.update(h, next);
  const after = all(h, '.z-orbit__item');
  assert.equal(after.length, 3);
  after.forEach((n, i) => assert.equal(n, before[i], 'same element object'));
  assert.equal(fakeDoc.activeElement, before[1], 'focus survives the update');
  assert.equal(after[1].querySelector('.z-orbit__summary').textContent, 'op 1% | prog 90%');
  assert.equal(after[1].querySelector('.z-orbit__meter').style.props['--z-value'], '90');

  const mixed = clone(DATA);
  mixed.items = [mixed.items[2], { id: 'novo', name: 'Novo', progress: 10 }, mixed.items[0], mixed.items[3]];
  orbit.update(h, mixed);
  const now = all(h, '.z-orbit__item');
  assert.deepEqual(now.map((i) => i.getAttribute('data-id')), ['homelab', 'novo', 'uzstore']);
  assert.equal(now[0], before[2]);
  assert.equal(now[2], before[0]);
  assert.equal(q(h, '.z-orbit__list').children.length, 3, 'z-cockpit was removed');
});

test('the current selection survives updates; data.selected applies only when it changes', () => {
  const h = host(DATA);
  orbit.init(h);
  assert.equal(q(h, '.z-orbit__title').textContent, 'UZStore');
  orbit.select(h, 'homelab');
  assert.equal(q(h, '.z-orbit__title').textContent, 'Homelab');
  const items = all(h, '.z-orbit__item');
  assert.equal(items[2].getAttribute('aria-checked'), 'true');
  assert.equal(items[2].getAttribute('tabindex'), '0');
  assert.equal(items[0].getAttribute('aria-checked'), 'false');
  const same = clone(DATA);
  same.items[1].progress = 99;
  orbit.update(h, same);
  assert.equal(q(h, '.z-orbit__title').textContent, 'Homelab', 'a refresh does not snap back');
  const changed = clone(DATA);
  changed.selected = 'z-cockpit';
  orbit.update(h, changed);
  assert.equal(q(h, '.z-orbit__title').textContent, 'z-cockpit', 'a new selected value switches');
  assert.equal(q(h, '.z-orbit__head-name').textContent, 'z-cockpit');
});

test('a selected item that disappears falls back to the first active item', () => {
  const data = clone(DATA);
  delete data.selected;
  const h = host(data);
  orbit.init(h);
  orbit.select(h, 'homelab');
  const gone = clone(data);
  gone.items = gone.items.filter((i) => i.id !== 'homelab');
  orbit.update(h, gone);
  assert.equal(q(h, '.z-orbit__title').textContent, 'UZStore');
  orbit.select(h, 'ghost');
  assert.equal(q(h, '.z-orbit__title').textContent, 'UZStore', 'a non-active id is ignored');
});

test('rings update in place, keyed by data-bar', () => {
  const h = host(DATA);
  orbit.init(h);
  const paths = new Map(all(h, '.z-orbit__bar').map((b) => [b.getAttribute('data-bar'), b]));
  const d0 = paths.get('active:z-cockpit').getAttribute('d');
  const grown = clone(DATA);
  grown.items[1].progress = 100;
  grown.infra.pop();
  grown.infra.push({ id: 'extra', label: 'X', value: 20 });
  orbit.update(h, grown);
  const now = new Map(all(h, '.z-orbit__bar').map((b) => [b.getAttribute('data-bar'), b]));
  assert.ok(!now.has('infra:wan'));
  assert.ok(now.has('infra:extra'));
  for (const k of ['active:uzstore', 'active:z-cockpit', 'infra:cpu']) assert.equal(now.get(k), paths.get(k), `${k} is the same element`);
  assert.notEqual(now.get('active:z-cockpit').getAttribute('d'), d0);
  assert.equal(all(h, '.z-orbit__svg').length, 1);
  assert.equal(all(h, '.z-orbit__track').length, 3, 'tracks are not duplicated');
});

test('paintRings takes a bar list and draws exactly it', () => {
  const h = host(DATA);
  orbit.init(h);
  orbit.paintRings(h, { left: [{ key: 'active:uzstore', a0: 200, a1: 240 }], right: [], outer: [{ key: 'infra:cpu', a0: 10, a1: 50, state: 'warn' }] });
  const bars = all(h, '.z-orbit__bar');
  assert.deepEqual(bars.map((b) => b.getAttribute('data-bar')).sort(), ['active:uzstore', 'infra:cpu']);
  assert.equal(bars.find((b) => b.getAttribute('data-bar') === 'infra:cpu').getAttribute('data-state'), 'warn');
  orbit.paintRings(h, { left: [], right: [], outer: [{ key: 'infra:cpu', a0: 10, a1: 50 }] });
  assert.equal(all(h, '.z-orbit__bar')[0].getAttribute('data-state'), null, 'a state that went away is removed');
});

test('an older fetch that resolves after a newer one is ignored', async () => {
  mock.timers.enable({ apis: ['setInterval'] });
  const flush = () => new Promise((r) => setImmediate(r));
  const pending = [];
  globalThis.fetch = () => new Promise((r) => pending.push(r));
  const h = host(null, { 'data-z-src': '/x.json', 'data-z-refresh': '5' });
  orbit.init(h);
  mock.timers.tick(5000);
  assert.equal(pending.length, 2, 'a second request starts while the first is pending');
  const reply = (name) => ({ ok: true, json: async () => ({ items: [{ id: 'a', name }] }) });
  pending[1](reply('Novo'));
  await flush();
  assert.equal(q(h, '.z-orbit__title').textContent, 'Novo');
  pending[0](reply('Velho'));
  await flush();
  assert.equal(q(h, '.z-orbit__title').textContent, 'Novo', 'the late older response is dropped');
});

test('a response that arrives after destroy draws nothing', async () => {
  let release;
  globalThis.fetch = () => new Promise((r) => { release = r; });
  const h = host(null, { 'data-z-src': '/x.json' });
  orbit.init(h);
  orbit.destroy(h);
  release({ ok: true, json: async () => DATA });
  await new Promise((r) => setImmediate(r));
  assert.equal(q(h, '.z-orbit__title'), null);
  assert.equal(h.getAttribute('data-state'), null);
});

test('destroy removes data-state="stale"', () => {
  const h = host(DATA);
  orbit.init(h);
  orbit.update(h, null);
  assert.equal(h.getAttribute('data-state'), 'stale');
  orbit.destroy(h);
  assert.equal(h.getAttribute('data-state'), null);
});
