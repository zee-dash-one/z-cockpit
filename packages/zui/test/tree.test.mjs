import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document } from './dom.mjs';
import * as tree from '../src/js/tree.js';

function item(label, level, { open, children } = {}) {
  const attrs = { class: 'z-list__item', role: 'treeitem', 'aria-level': String(level), 'aria-selected': 'false' };
  if (open !== undefined) attrs['aria-expanded'] = String(open);
  const row = el('div', attrs, [el('span', {}, [label])]);
  const kids = children ? [el('ul', { role: 'group' }, children)] : [];
  return el('li', { role: 'none' }, [row, ...kids]);
}

function build() {
  // z (open) > a (open) > a1, a2 ; b (closed) > b1 ; c (leaf)
  const ul = el('ul', { class: 'z-list z-list--tree', role: 'tree', 'data-z': 'tree' }, [
    item('z', 1, { open: true, children: [
      item('a', 2, { open: true, children: [item('a1', 3), item('a2', 3)] }),
      item('b', 2, { open: false, children: [item('b1', 3)] }),
      item('c', 2),
    ] }),
  ]);
  root([ul]);
  tree.init(ul);
  const items = Object.fromEntries(Array.from(ul.querySelectorAll('[role=treeitem]')).map((n) => [n.textContent, n]));
  const key = (n, k) => n.dispatchEvent({ type: 'keydown', key: k });
  return { ul, items, key };
}

test('roving tabindex: only the focused item has tabindex 0', () => {
  const { ul, items, key } = build();
  const zeros = () => Array.from(ul.querySelectorAll('[role=treeitem]')).filter((n) => n.tabIndex === 0).map((n) => n.textContent);
  assert.deepEqual(zeros(), ['z'], 'the first item is the tab stop');
  items.z.focus();
  key(items.z, 'ArrowDown');
  assert.deepEqual(zeros(), ['a']);
  assert.equal(document.activeElement, items.a);
});

test('ArrowRight opens a closed item, then moves into the first child; a leaf stays', () => {
  const { items, key } = build();
  items.b.focus();
  key(items.b, 'ArrowRight');
  assert.equal(items.b.getAttribute('aria-expanded'), 'true');
  assert.equal(items.b.parent.children[1].hidden, false);
  assert.equal(document.activeElement, items.b);
  key(items.b, 'ArrowRight');
  assert.equal(document.activeElement, items.b1);
  items.c.focus();
  key(items.c, 'ArrowRight');
  assert.equal(document.activeElement, items.c);
});

test('ArrowLeft closes an open item, otherwise moves to the parent', () => {
  const { items, key } = build();
  items.a2.focus();
  key(items.a2, 'ArrowLeft');
  assert.equal(document.activeElement, items.a, 'a leaf goes up to its parent');
  key(items.a, 'ArrowLeft');
  assert.equal(items.a.getAttribute('aria-expanded'), 'false');
  assert.equal(items.a.parent.children[1].hidden, true);
  key(items.a, 'ArrowLeft');
  assert.equal(document.activeElement, items.z, 'a closed item goes up to its parent');
});

test('ArrowDown and ArrowUp skip hidden items; Home and End jump', () => {
  const { items, key } = build();
  items.a2.focus();
  key(items.a2, 'ArrowDown');
  assert.equal(document.activeElement, items.b, 'goes to b');
  key(items.b, 'ArrowDown');
  assert.equal(document.activeElement, items.c, 'b1 is hidden');
  key(items.c, 'ArrowUp');
  assert.equal(document.activeElement, items.b);
  key(items.b, 'End');
  assert.equal(document.activeElement, items.c, 'End is the last visible item');
  key(items.c, 'Home');
  assert.equal(document.activeElement, items.z);
  key(items.z, 'ArrowUp');
  assert.equal(document.activeElement, items.z, 'no wrap');
});

test('Enter selects the item and only one stays selected', () => {
  const { ul, items, key } = build();
  items.c.focus();
  key(items.c, 'Enter');
  assert.equal(items.c.getAttribute('aria-selected'), 'true');
  items.a1.focus();
  key(items.a1, 'Enter');
  const on = Array.from(ul.querySelectorAll('[role=treeitem]')).filter((n) => n.getAttribute('aria-selected') === 'true');
  assert.deepEqual(on.map((n) => n.textContent), ['a1']);
});

test('Enter on a parent also toggles it; a click selects, focuses and toggles', () => {
  const { items, key } = build();
  items.b.focus();
  key(items.b, 'Enter');
  assert.equal(items.b.getAttribute('aria-selected'), 'true');
  assert.equal(items.b.getAttribute('aria-expanded'), 'true');
  items.a.dispatchEvent({ type: 'click' });
  assert.equal(items.a.getAttribute('aria-selected'), 'true');
  assert.equal(items.b.getAttribute('aria-selected'), 'false');
  assert.equal(items.a.getAttribute('aria-expanded'), 'false');
  assert.equal(items.a.tabIndex, 0);
  assert.equal(items.z.tabIndex, -1);
});

test('init is idempotent and destroy removes the listeners', () => {
  const { ul, items, key } = build();
  tree.init(ul);
  items.b.focus();
  key(items.b, 'ArrowRight');
  assert.equal(items.b.getAttribute('aria-expanded'), 'true');
  key(items.b, 'ArrowLeft');
  assert.equal(items.b.getAttribute('aria-expanded'), 'false', 'one listener, not two');
  tree.destroy(ul);
  key(items.b, 'ArrowRight');
  assert.equal(items.b.getAttribute('aria-expanded'), 'false');
  tree.destroy(ul); // safe twice
});

test('the selected item is the tab stop when there is one', () => {
  const ul = el('ul', { role: 'tree' }, [item('x', 1), item('y', 1)]);
  ul.querySelectorAll('[role=treeitem]')[1].setAttribute('aria-selected', 'true');
  root([ul]);
  tree.init(ul);
  assert.equal(ul.querySelectorAll('[role=treeitem]')[1].tabIndex, 0);
  assert.equal(ul.querySelectorAll('[role=treeitem]')[0].tabIndex, -1);
});

test('without init the markup is open and focusable: no hidden group, no tabindex (usable without JS)', () => {
  const ul = el('ul', { role: 'tree' }, [item('p', 1, { open: false, children: [item('k', 2)] })]);
  root([ul]);
  assert.equal(ul.querySelector('[role=group]').hidden, false);
  assert.equal(ul.querySelector('[role=treeitem]').hasAttribute('tabindex'), false);
});

test('init collapses the groups whose item says aria-expanded="false"', () => {
  const { ul, items } = build();
  assert.equal(items.b.parent.children[1].hidden, true);
  assert.equal(items.a.parent.children[1].hidden, false);
  assert.equal(Array.from(ul.querySelectorAll('[role=treeitem]')).filter((n) => n.tabIndex === 0).length, 1);
});

test('destroy restores the open, untabbed markup', () => {
  const { ul, items } = build();
  tree.destroy(ul);
  assert.equal(items.b.parent.children[1].hidden, false);
  assert.equal(Array.from(ul.querySelectorAll('[role=treeitem]')).filter((n) => n.hasAttribute('tabindex')).length, 0);
});
