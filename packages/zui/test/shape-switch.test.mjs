import { test } from 'node:test';
import assert from 'node:assert/strict';
import { init, destroy } from '../src/js/shape-switch.js';

function fake(persist = false) {
  const html = { dataset: {}, removeAttribute(n) { if (n === 'data-z-shape') delete this.dataset.zShape; } };
  const doc = { documentElement: html };
  const buttons = ['chamfer', 'semi', 'round', 'square'].map((v) => ({
    dataset: { zShapeValue: v }, attrs: {},
    setAttribute(n, x) { this.attrs[n] = x; },
    closest(sel) { return sel === '[data-z-shape-value]' ? this : null; },
  }));
  const listeners = {};
  const el = {
    ownerDocument: doc, dataset: persist ? { zShapePersist: '' } : {},
    hasAttribute(n) { return n === 'data-z-shape-persist' && persist; },
    querySelectorAll: () => buttons,
    addEventListener: (t, f) => { listeners[t] = f; },
    removeEventListener: (t) => { delete listeners[t]; },
  };
  const click = (v) => listeners.click({ target: buttons.find((b) => b.dataset.zShapeValue === v) });
  return { el, html, buttons, click, listeners };
}

test('clicking a value sets data-z-shape on <html> and aria-pressed on the buttons', () => {
  const f = fake();
  init(f.el);
  f.click('round');
  assert.equal(f.html.dataset.zShape, 'round');
  assert.equal(f.buttons[2].attrs['aria-pressed'], 'true');
  assert.equal(f.buttons[0].attrs['aria-pressed'], 'false');
});

test('chamfer removes the attribute (it is the default)', () => {
  const f = fake();
  init(f.el);
  f.click('semi');
  f.click('chamfer');
  assert.equal(f.html.dataset.zShape, undefined);
});

test('destroy removes the click listener', () => {
  const f = fake();
  init(f.el);
  destroy(f.el);
  assert.equal(f.listeners.click, undefined);
});

test('persist survives a localStorage that throws', () => {
  const saved = globalThis.localStorage;
  globalThis.localStorage = { getItem() { throw new Error('blocked'); }, setItem() { throw new Error('blocked'); } };
  try {
    const f = fake(true);
    assert.doesNotThrow(() => init(f.el));
    assert.doesNotThrow(() => f.click('square'));
    assert.equal(f.html.dataset.zShape, 'square');
  } finally {
    globalThis.localStorage = saved;
  }
});
