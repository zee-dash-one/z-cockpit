import { test } from 'node:test';
import assert from 'node:assert/strict';
import { register, init, destroy } from '../src/js/zui.js';

// Minimal fake DOM: querySelectorAll('[data-z]') returns elements whose dataset.z holds names.
function fakeRoot(...names) {
  const els = names.map((z) => ({ dataset: { z } }));
  return { els, querySelectorAll: (sel) => (sel === '[data-z]' ? els : []) };
}

test('init binds each element once', () => {
  const calls = [];
  register('t-once', { init: (el) => calls.push(el) });
  const root = fakeRoot('t-once', 't-once');
  assert.equal(init(root), 2);
  assert.equal(init(root), 0);
  assert.equal(calls.length, 2);
});

test('init ignores names that are not registered', () => {
  const root = fakeRoot('nothing-here');
  assert.doesNotThrow(() => init(root));
  assert.equal(init(root), 0);
});

test('an element with two names binds both modules', () => {
  const seen = [];
  register('t-a', { init: () => seen.push('a') });
  register('t-b', { init: () => seen.push('b') });
  assert.equal(init(fakeRoot('t-a t-b')), 2);
  assert.deepEqual(seen.sort(), ['a', 'b']);
});

test('destroy unbinds so init can bind again', () => {
  let bound = 0, freed = 0;
  register('t-d', { init: () => bound++, destroy: () => freed++ });
  const root = fakeRoot('t-d');
  init(root);
  destroy(root);
  assert.equal(freed, 1);
  assert.equal(init(root), 1);
  assert.equal(bound, 2);
});

test('init binds the root itself when it carries data-z', () => {
  let n = 0;
  register('t-root', { init: () => n++ });
  const el = { dataset: { z: 't-root' }, matches: (s) => s === '[data-z]', querySelectorAll: () => [] };
  assert.equal(init(el), 1);
  assert.equal(n, 1);
});

import { setLoader, ready } from '../src/js/zui.js';

test('init loads on demand the module of an unknown name', async () => {
  const calls = [];
  const seen = [];
  setLoader(async (name) => {
    calls.push(name);
    await null;
    return { init: (el) => seen.push(el) };
  });
  const root = fakeRoot('t-lazy-a');
  assert.equal(init(root), 0);
  await ready();
  assert.deepEqual(calls, ['t-lazy-a']);
  assert.equal(seen.length, 1);
  assert.equal(seen[0], root.els[0]);
});

test('the loader is called once per name even with two elements and two inits', async () => {
  const calls = [];
  const seen = [];
  setLoader(async (name) => {
    calls.push(name);
    await null;
    return { init: (el) => seen.push(el) };
  });
  const root = fakeRoot('t-lazy-b', 't-lazy-b');
  init(root);
  init(root);
  await ready();
  assert.deepEqual(calls, ['t-lazy-b']);
  assert.equal(seen.length, 2);
});

test('an invalid name does not call the loader', async () => {
  const calls = [];
  setLoader(async (name) => {
    calls.push(name);
    return { init() {} };
  });
  init(fakeRoot('../x'));
  await ready();
  assert.deepEqual(calls, []);
});

test('content added later binds through init even when the module loads late', async () => {
  const seen = [];
  setLoader(async () => ({ init: (el) => seen.push(el) }));
  init(fakeRoot('t-lazy-c'));
  await ready();
  const later = fakeRoot('t-lazy-c');
  assert.equal(init(later), 1);
  assert.equal(seen.length, 2);
});

test('a loader that fails does not break ready()', async () => {
  setLoader(async () => { throw new Error('boom'); });
  init(fakeRoot('t-lazy-d'));
  await assert.doesNotReject(ready());
});

test('an init that throws is reported and does not stop the other elements from binding', () => {
  const seen = [];
  register('t-boom', { init: () => { throw new Error('bad markup'); } });
  register('t-fine', { init: (el) => seen.push(el) });
  const root = fakeRoot('t-boom', 't-fine');
  const errors = [];
  const real = console.error;
  console.error = (...a) => errors.push(a);
  try {
    assert.doesNotThrow(() => init(root));
  } finally {
    console.error = real;
  }
  assert.equal(seen.length, 1, 'the element after the failing one is bound');
  assert.equal(errors.length, 1, 'the failure is reported with console.error');
});
