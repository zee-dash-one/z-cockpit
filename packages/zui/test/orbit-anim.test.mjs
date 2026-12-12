// z-orbit module, Task 8: animation of changes (rAF stepped by hand, --z-dur-slow stubbed).
import { test, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document as fakeDoc } from './dom.mjs';
import * as orbit from '../src/js/orbit.js';

const BASE = {
  items: [
    { id: 'a', name: 'A', progress: 50 },
    { id: 'b', name: 'B', progress: 40 },
    { id: 'x', name: 'X', progress: 30 },
    { id: 'old', name: 'Old', active: false, updated: '2026-10-14' },
  ],
  infra: [{ id: 'cpu', label: 'CPU', value: 34 }],
};
const clone = (o) => JSON.parse(JSON.stringify(o));
const made = [];
function host(data) {
  const kids = [el('script', { class: 'z-orbit__data', type: 'application/json' }, [JSON.stringify(data)])];
  const h = el('div', { class: 'z-orbit', 'data-z': 'orbit', 'data-z-seed': 's' }, kids);
  root([h]);
  made.push(h);
  return h;
}

let queue = [];
let nextId = 1;
let cancelled = [];
function stubMotion(dur = '1600ms') {
  queue = [];
  cancelled = [];
  globalThis.requestAnimationFrame = (cb) => { const id = nextId++; queue.push({ id, cb }); return id; };
  globalThis.cancelAnimationFrame = (id) => { cancelled.push(id); queue = queue.filter((q) => q.id !== id); };
  globalThis.getComputedStyle = () => ({ getPropertyValue: (n) => (n === '--z-dur-slow' ? dur : '') });
}
/** Runs the callbacks queued so far with timestamp `ts`; they may queue the next frame. */
function frame(ts) {
  const run = queue;
  queue = [];
  for (const q of run) q.cb(ts);
}
const bar = (h, key) => h.querySelector(`[data-bar="${key}"]`);
// The fake dom has no layout: the dial falls back to 480, so the centre is (240, 240).
function angles(p) {
  const n = p.getAttribute('d').match(/-?\d+(?:\.\d+)?/g).map(Number);
  const a = (x, y) => ((Math.atan2(x - 240, 240 - y) * 180) / Math.PI + 360) % 360;
  return [a(n[0], n[1]), a(n[7], n[8])];
}
const len = (p) => { const [s, e] = angles(p); return (e - s + 360) % 360; };

afterEach(() => {
  for (const h of made.splice(0)) orbit.destroy(h);
  delete globalThis.requestAnimationFrame;
  delete globalThis.cancelAnimationFrame;
  delete globalThis.getComputedStyle;
  fakeDoc.hidden = false;
});

test('a progress change animates from the old arc to the new', () => {
  stubMotion();
  const h = host(BASE);
  orbit.init(h);
  assert.equal(queue.length, 0, 'the first paint is drawn directly');
  const before = len(bar(h, 'active:a'));
  const dBefore = Object.fromEntries(['active:b', 'active:x'].map((k) => [k, bar(h, k).getAttribute('d')]));
  const next = clone(BASE);
  next.items[0].progress = 100;
  orbit.update(h, next);
  assert.equal(queue.length, 1, 'one rAF loop is pending');
  frame(1000); // first frame: t = 0
  assert.ok(Math.abs(len(bar(h, 'active:a')) - before) < 0.01, 'frame 0 shows the old length');
  frame(1800); // half of 1600ms
  const mid = len(bar(h, 'active:a'));
  frame(2600); // the end
  const after = len(bar(h, 'active:a'));
  assert.ok(after > before + 1, `grew ${before} -> ${after}`);
  assert.ok(mid > before && mid < after, `mid ${mid} between ${before} and ${after}`);
  assert.equal(queue.length, 0, 'the loop ends');
  const final = orbit.computeRings(orbit.normalize(next), 's');
  assert.ok(final.left.some((b) => b.key === 'active:a'));
  for (const k of Object.keys(dBefore)) assert.notEqual(bar(h, k).getAttribute('d'), dBefore[k], `${k} moved too`);
  // the last frame equals what a direct draw of the same data gives
  const direct = host(next);
  orbit.init(direct);
  for (const k of ['active:a', 'active:b', 'active:x', 'inactive:old', 'infra:cpu']) {
    assert.equal(bar(h, k).getAttribute('d'), bar(direct, k).getAttribute('d'), k);
  }
});

test('an update mid-animation restarts from the current state', () => {
  stubMotion();
  const h = host(BASE);
  orbit.init(h);
  const start = len(bar(h, 'active:a'));
  const one = clone(BASE);
  one.items[0].progress = 100;
  orbit.update(h, one);
  frame(0);
  frame(100);
  const cur = len(bar(h, 'active:a'));
  const dCur = bar(h, 'active:a').getAttribute('d');
  assert.ok(cur > start);
  const two = clone(BASE);
  two.items[0].progress = 10;
  orbit.update(h, two);
  assert.equal(queue.length, 1, 'still one loop');
  frame(200);
  assert.equal(bar(h, 'active:a').getAttribute('d'), dCur, 'no jump: the second animation starts where the first was');
  frame(1000);
  assert.ok(len(bar(h, 'active:a')) < cur, 'heads for the new target');
});

test('reduced motion or a hidden document jumps', () => {
  stubMotion('0ms');
  const next = clone(BASE);
  next.items[0].progress = 100;
  const h = host(BASE);
  orbit.init(h);
  orbit.update(h, next);
  assert.equal(queue.length, 0, 'zero duration schedules nothing');
  const final = bar(h, 'active:a').getAttribute('d');
  stubMotion();
  const h2 = host(BASE);
  orbit.init(h2);
  fakeDoc.hidden = true;
  orbit.update(h2, next);
  assert.equal(queue.length, 0, 'hidden schedules nothing');
  assert.equal(bar(h2, 'active:a').getAttribute('d'), final);
  fakeDoc.hidden = false;
  stubMotion('garbage');
  const h3 = host(BASE);
  orbit.init(h3);
  orbit.update(h3, next);
  assert.equal(queue.length, 0, 'a parse failure means no animation');
  assert.equal(bar(h3, 'active:a').getAttribute('d'), final);
});

test('a project moving from active to inactive shrinks on the left and grows on the right', () => {
  stubMotion();
  const h = host(BASE);
  orbit.init(h);
  const next = clone(BASE);
  next.items[2].active = false;
  next.items[2].updated = '2026-11-20';
  orbit.update(h, next);
  frame(0);
  frame(800);
  assert.ok(bar(h, 'active:x'), 'still on the left midway');
  assert.ok(bar(h, 'inactive:x'), 'already on the right midway');
  frame(1600);
  assert.equal(bar(h, 'active:x'), null);
  assert.ok(bar(h, 'inactive:x'));
});

test('nothing runs when data is unchanged', () => {
  stubMotion();
  const h = host(BASE);
  orbit.init(h);
  orbit.update(h, clone(BASE));
  assert.equal(queue.length, 0);
});

test('destroy cancels the pending frame', () => {
  stubMotion();
  const h = host(BASE);
  orbit.init(h);
  const next = clone(BASE);
  next.items[0].progress = 100;
  orbit.update(h, next);
  assert.equal(queue.length, 1);
  orbit.destroy(h);
  assert.equal(queue.length, 0);
  assert.equal(cancelled.length, 1);
});

test('a resize during a tween does not jump to the end', () => {
  stubMotion();
  const observers = [];
  globalThis.ResizeObserver = class {
    constructor(cb) { this.cb = cb; observers.push(this); }
    observe() {}
    disconnect() {}
  };
  try {
    const h = host(BASE);
    orbit.init(h);
    const next = clone(BASE);
    next.items[0].progress = 100;
    orbit.update(h, next);
    frame(0);
    frame(400);
    const mid = bar(h, 'active:a').getAttribute('d');
    observers[0].cb();
    assert.equal(bar(h, 'active:a').getAttribute('d'), mid);
    assert.equal(queue.length, 1, 'the loop goes on');
  } finally {
    delete globalThis.ResizeObserver;
  }
});

test('the item keydown handler ignores Alt, Ctrl and Meta combos', () => {
  const h = host(BASE);
  orbit.init(h);
  const first = h.querySelectorAll('.z-orbit__item')[0];
  for (const mod of ['altKey', 'ctrlKey', 'metaKey']) {
    const notPrevented = first.dispatchEvent({ type: 'keydown', key: 'ArrowDown', [mod]: true });
    assert.equal(notPrevented, true, `${mod} is left to the browser`);
    assert.equal(first.getAttribute('aria-checked'), 'true', `${mod} does not move the selection`);
  }
});
