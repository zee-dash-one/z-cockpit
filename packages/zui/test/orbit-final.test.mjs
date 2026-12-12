// z-orbit module, final fix wave: ring unwrap, core focus, rAF watchdog, fetch abort, missing progress.
import { test, mock, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document as fakeDoc } from './dom.mjs';
import { tween } from '../src/js/_orbit-geom.js';
import * as orbit from '../src/js/orbit.js';

const DATA = {
  selected: 'a',
  items: [
    { id: 'a', name: 'A', progress: 50, action: { label: 'Go' } },
    { id: 'b', name: 'B', progress: 40 },
  ],
  infra: [{ id: 'cpu', label: 'CPU', value: 34 }],
};
const clone = (o) => JSON.parse(JSON.stringify(o));
const made = [];
function host(data, attrs = {}) {
  const kids = data ? [el('script', { class: 'z-orbit__data', type: 'application/json' }, [JSON.stringify(data)])] : [];
  const h = el('div', { class: 'z-orbit', 'data-z': 'orbit', 'data-z-seed': 's', ...attrs }, kids);
  root([h]);
  made.push(h);
  return h;
}
const q = (h, sel) => h.querySelector(sel);

afterEach(() => {
  for (const h of made.splice(0)) orbit.destroy(h);
  mock.timers.reset();
  delete globalThis.fetch;
  delete globalThis.requestAnimationFrame;
  delete globalThis.cancelAnimationFrame;
  delete globalThis.getComputedStyle;
  fakeDoc.activeElement = null;
});

test('I1: a bar crossing 12 o clock tweens the short way round', () => {
  const mid = tween([{ id: 'x', a0: 359, a1: 365 }], [{ id: 'x', a0: 1, a1: 7 }], 0.5)[0];
  const norm = ((mid.a0 % 360) + 360) % 360;
  assert.ok(Math.min(norm, 360 - norm) < 5, `a0 near 0/360, got ${mid.a0}`);
  const back = tween([{ id: 'x', a0: 1, a1: 7 }], [{ id: 'x', a0: 359, a1: 365 }], 0.5)[0];
  const n2 = ((back.a0 % 360) + 360) % 360;
  assert.ok(Math.min(n2, 360 - n2) < 5, `a0 near 0/360 the other way, got ${back.a0}`);
  const end = tween([{ id: 'x', a0: 359, a1: 365 }], [{ id: 'x', a0: 1, a1: 7 }], 1)[0];
  assert.equal(((end.a0 % 360) + 360) % 360, 1, 'ends on the target angle');
});

test('I2: an update with the same data keeps focus on the core action', () => {
  const h = host(DATA);
  orbit.init(h);
  const act = q(h, '.z-orbit__action');
  act.focus();
  orbit.update(h, clone(DATA));
  assert.equal(q(h, '.z-orbit__action'), act, 'the action element is untouched');
  assert.equal(fakeDoc.activeElement, act);
});

test('I2: a real repaint of the core moves focus to the new action', () => {
  const h = host(DATA);
  orbit.init(h);
  q(h, '.z-orbit__action').focus();
  const next = clone(DATA);
  next.items[0].progress = 70;
  next.items[0].groups = [{ label: 'op', value: 70 }];
  orbit.update(h, next);
  const act = q(h, '.z-orbit__action');
  assert.ok(act);
  assert.equal(fakeDoc.activeElement, act, 'focus lands on the new action');
});

test('M1: a rAF that never fires is finished by the watchdog', () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  globalThis.requestAnimationFrame = () => 1;
  globalThis.cancelAnimationFrame = () => {};
  globalThis.getComputedStyle = () => ({ getPropertyValue: (n) => (n === '--z-dur-slow' ? '1600ms' : '') });
  const h = host(DATA);
  orbit.init(h);
  const next = clone(DATA);
  next.items[0].progress = 100;
  orbit.update(h, next);
  const stuck = q(h, '[data-bar="active:a"]').getAttribute('d');
  mock.timers.tick(1600 + 250);
  const direct = host(next);
  orbit.init(direct);
  const after = q(h, '[data-bar="active:a"]').getAttribute('d');
  assert.notEqual(after, stuck, 'the rings moved');
  assert.equal(after, q(direct, '[data-bar="active:a"]').getAttribute('d'), 'and sit on the target');
});

test('M1: destroy clears the watchdog', () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  globalThis.requestAnimationFrame = () => 1;
  globalThis.cancelAnimationFrame = () => {};
  globalThis.getComputedStyle = () => ({ getPropertyValue: (n) => (n === '--z-dur-slow' ? '1600ms' : '') });
  const h = host(DATA);
  orbit.init(h);
  const next = clone(DATA);
  next.items[0].progress = 100;
  orbit.update(h, next);
  orbit.destroy(h);
  mock.timers.tick(5000); // must not throw
});

function abortable() {
  const calls = [];
  globalThis.fetch = (url, opts) => new Promise((resolve, reject) => {
    const call = { signal: opts?.signal, resolve, reject };
    calls.push(call);
    opts?.signal?.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })));
  });
  return calls;
}
const flush = () => new Promise((r) => setImmediate(r));

test('M2: fetch gets a signal; a newer load aborts the previous one without marking stale', async () => {
  mock.timers.enable({ apis: ['setInterval'] }); // the timeout stays real: only the interval starts the newer load
  const calls = abortable();
  const h = host(DATA, { 'data-z-src': '/api/orbit.json', 'data-z-refresh': '60' });
  orbit.init(h);
  assert.equal(calls.length, 1);
  assert.ok(calls[0].signal, 'a signal is passed');
  mock.timers.tick(60000);
  assert.equal(calls.length, 2);
  assert.equal(calls[0].signal.aborted, true, 'the old request was aborted');
  assert.equal(calls[1].signal.aborted, false);
  await flush();
  assert.equal(h.getAttribute('data-state'), null, 'an abort caused by a newer load is not stale');
});

test('M2: destroy aborts the pending request', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  const calls = abortable();
  const h = host(DATA, { 'data-z-src': '/api/orbit.json' });
  orbit.init(h);
  orbit.destroy(h);
  assert.equal(calls[0].signal.aborted, true);
  await flush();
});

test('M2: a request that outlives min(refresh, 30s) is aborted and the host goes stale', async () => {
  mock.timers.enable({ apis: ['setInterval', 'setTimeout'] });
  const calls = abortable();
  const h = host(DATA, { 'data-z-src': '/api/orbit.json', 'data-z-refresh': '10' });
  orbit.init(h);
  mock.timers.tick(9999);
  assert.equal(calls[0].signal.aborted, false);
  mock.timers.tick(1); // 10s: the timeout fires (and the next interval load starts)
  assert.equal(calls[0].signal.aborted, true);
  await flush();
  assert.equal(h.getAttribute('data-state'), 'stale');
});

test('M2: without a refresh the timeout is 30s', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  const calls = abortable();
  const h = host(DATA, { 'data-z-src': '/api/orbit.json' });
  orbit.init(h);
  mock.timers.tick(29999);
  assert.equal(calls[0].signal.aborted, false);
  mock.timers.tick(1);
  assert.equal(calls[0].signal.aborted, true);
  await flush();
  assert.equal(h.getAttribute('data-state'), 'stale');
});

const MISSING = { items: [{ id: 'a', name: 'A', progress: 80 }, { id: 'b', name: 'B' }], infra: [] };

test('M3: an active item without progress is a decorative bar, not 0%', () => {
  const h = host(MISSING);
  orbit.init(h);
  const b = q(h, '[data-bar="active:b"]');
  assert.ok(b.hasAttribute('data-decor'), 'drawn as decoration');
  assert.ok(!q(h, '[data-bar="active:a"]').hasAttribute('data-decor'));
  const meters = h.querySelectorAll('.z-orbit__item .z-orbit__meter');
  assert.equal(meters[0].style.props['--z-value'], '80');
  assert.equal(meters[1].style.props['--z-value'], undefined, 'no --z-value');
  assert.ok(meters[1].hasAttribute('data-empty'));
  assert.ok(!meters[0].hasAttribute('data-empty'));
  assert.doesNotMatch(q(h, '.z-orbit__readout').textContent, /B, progresso/);
});
