import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root } from './dom.mjs';

test('fake querySelectorAll returns a NodeList-like, not an array', () => {
  const host = root([el('p', { class: 'a' }), el('p', { class: 'a' })]);
  const list = host.querySelectorAll('.a');
  assert.equal(list.length, 2);
  assert.equal(list.item(1), list[1]);
  assert.equal(Array.isArray(list), false);
  assert.equal([...list].length, 2);
  let seen = 0;
  list.forEach(() => { seen += 1; });
  assert.equal(seen, 2);
  for (const name of ['map', 'filter', 'find', 'some', 'every', 'indexOf', 'reduce', 'slice']) {
    assert.equal(list[name], undefined, `${name} must not exist on a NodeList`);
  }
});
