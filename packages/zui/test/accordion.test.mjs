import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document } from './dom.mjs';
import * as accordion from '../src/js/accordion.js';

function build({ exclusive = false, open = [] } = {}) {
  const items = ['a', 'b', 'c'].map((n) => {
    const attrs = { class: 'z-panel z-accordion__item' };
    if (open.includes(n)) attrs.open = '';
    return el('details', attrs, [el('summary', { class: 'z-accordion__head', id: `h-${n}` }, [n]), el('div', { class: 'z-accordion__body' }, [n])]);
  });
  const attrs = { class: 'z-accordion', 'data-z': 'accordion' };
  if (exclusive) attrs['data-z-exclusive'] = '';
  const box = el('div', attrs, items);
  root([box]);
  accordion.init(box);
  const heads = items.map((d) => d.children[0]);
  const key = (n, k) => n.dispatchEvent({ type: 'keydown', key: k });
  // what the browser does when a summary is activated: flip open, then fire toggle on the details (it does not bubble, but the
  // module listens in the capture phase; the fake DOM only bubbles, so the event bubbles here)
  const toggle = (d) => {
    if (d.hasAttribute('open')) d.removeAttribute('open'); else d.setAttribute('open', '');
    d.dispatchEvent({ type: 'toggle' });
  };
  return { box, items, heads, key, toggle };
}
const opened = (items) => items.filter((d) => d.hasAttribute('open')).map((d) => d.children[0].textContent);

test('ArrowDown moves focus to the next summary, ArrowUp to the previous, with wrap-around', () => {
  const { heads, key } = build();
  heads[0].focus();
  key(heads[0], 'ArrowDown');
  assert.equal(document.activeElement, heads[1]);
  key(heads[1], 'ArrowDown');
  key(heads[2], 'ArrowDown');
  assert.equal(document.activeElement, heads[0]);
  key(heads[0], 'ArrowUp');
  assert.equal(document.activeElement, heads[2]);
});

test('Home and End go to the first and last summary', () => {
  const { heads, key } = build();
  heads[1].focus();
  key(heads[1], 'End');
  assert.equal(document.activeElement, heads[2]);
  key(heads[2], 'Home');
  assert.equal(document.activeElement, heads[0]);
});

test('without data-z-exclusive more than one item can stay open', () => {
  const { items, toggle } = build();
  toggle(items[0]);
  toggle(items[1]);
  assert.deepEqual(opened(items), ['a', 'b']);
});

test('with data-z-exclusive, opening one closes the others', () => {
  const { items, toggle } = build({ exclusive: true, open: ['a'] });
  toggle(items[1]);
  assert.deepEqual(opened(items), ['b']);
  toggle(items[2]);
  assert.deepEqual(opened(items), ['c']);
  toggle(items[2]);
  assert.deepEqual(opened(items), [], 'closing the open one leaves none open');
});

test('a nested accordion does not take the keys or the exclusive mode of the outer one', () => {
  const { box, items, heads, key } = build({ exclusive: true, open: ['a'] });
  const inner = el('details', { class: 'z-panel z-accordion__item', open: '' }, [el('summary', {}, ['i']), el('div')]);
  items[0].append(el('div', { class: 'z-accordion', 'data-z': 'accordion' }, [inner]));
  inner.dispatchEvent({ type: 'toggle' });
  assert.deepEqual(opened(items), ['a'], 'a toggle inside the nested accordion leaves the outer ones alone');
  heads[0].focus();
  key(inner.children[0], 'ArrowDown');
  assert.equal(document.activeElement, heads[0]);
  assert.ok(box);
});

test('destroy removes the listeners', () => {
  const { box, heads, key } = build();
  accordion.destroy(box);
  heads[0].focus();
  key(heads[0], 'ArrowDown');
  assert.equal(document.activeElement, heads[0]);
});
