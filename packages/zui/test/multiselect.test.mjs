import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document } from './dom.mjs';
import * as multiselect from '../src/js/multiselect.js';

function build({ disabled = false } = {}) {
  const sel = el('select', { 'data-z': 'multiselect', id: 'tags', multiple: '', size: '3', ...(disabled ? { disabled: '' } : {}) }, [
    el('option', { value: 'a' }, ['Alfa']),
    el('option', { value: 'b', selected: '' }, ['Beta']),
    el('option', { value: 'c', disabled: '' }, ['Gama']),
    el('option', { value: 'd' }, ['Delta']),
  ]);
  const label = el('label', { for: 'tags' }, ['Etiquetas']);
  const host = el('span', { class: 'z-input z-multiselect' }, [sel]);
  root([el('div', { class: 'z-field' }, [label, host])]);
  const changes = [];
  sel.addEventListener('change', () => changes.push(sel.options.filter((o) => o.selected).map((o) => o.value).join()));
  document.activeElement = null;
  multiselect.init(sel);
  const list = host.querySelector('.z-multiselect__list');
  const rows = () => Array.from(list.querySelectorAll('.z-option'));
  const key = (k) => list.dispatchEvent({ type: 'keydown', key: k });
  return { sel, host, label, list, rows, key, changes };
}

test('init builds a multiselectable listbox from the options and hides the native select', () => {
  const { sel, list, rows, label } = build();
  assert.equal(list.getAttribute('role'), 'listbox');
  assert.equal(list.getAttribute('aria-multiselectable'), 'true');
  assert.equal(list.tabIndex, 0);
  assert.equal(list.getAttribute('aria-labelledby'), label.id);
  assert.deepEqual(rows().map((r) => r.textContent), ['Alfa', 'Beta', 'Gama', 'Delta']);
  assert.deepEqual(rows().map((r) => r.getAttribute('aria-selected')), ['false', 'true', 'false', 'false']);
  assert.equal(rows()[2].getAttribute('aria-disabled'), 'true');
  assert.equal(list.style.props['--z-rows'], '3');
  assert.equal(sel.hidden, false, 'kept in layout so a required select can show validation');
  assert.equal(sel.hasAttribute('data-z-native'), true);
  assert.equal(sel.getAttribute('aria-hidden'), 'true');
  assert.equal(sel.tabIndex, -1);
});

test('Space toggles the active option and the native option becomes selected, with a change event', () => {
  const { sel, list, rows, key, changes } = build();
  list.focus();
  assert.equal(rows()[1].hasAttribute('data-active'), true, 'starts on the first selected option');
  assert.equal(list.getAttribute('aria-activedescendant'), rows()[1].id);
  key('ArrowUp');
  assert.equal(rows()[0].hasAttribute('data-active'), true);
  assert.equal(!key(' '), true, 'Space is consumed (no page scroll)');
  assert.equal(sel.options[0].selected, true);
  assert.equal(rows()[0].getAttribute('aria-selected'), 'true');
  assert.deepEqual(changes, ['a,b']);
  key(' ');
  assert.equal(sel.options[0].selected, false);
  assert.equal(rows()[0].getAttribute('aria-selected'), 'false');
  assert.deepEqual(changes, ['a,b', 'b']);
});

test('Enter also toggles; arrows stop at the ends, skip disabled options; Home and End jump', () => {
  const { sel, list, rows, key } = build();
  list.focus();
  key('End');
  assert.equal(rows()[3].hasAttribute('data-active'), true);
  key('ArrowDown');
  assert.equal(rows()[3].hasAttribute('data-active'), true, 'no wrap');
  key('Enter');
  assert.equal(sel.options[3].selected, true);
  key('ArrowUp'); // Gama is disabled -> Beta
  assert.equal(rows()[1].hasAttribute('data-active'), true);
  key('Home');
  assert.equal(rows()[0].hasAttribute('data-active'), true);
  key('ArrowUp');
  assert.equal(rows()[0].hasAttribute('data-active'), true);
});

test('a disabled option cannot be toggled', () => {
  const { sel, list, rows } = build();
  list.focus();
  rows()[2].dispatchEvent({ type: 'click' });
  assert.equal(sel.options[2].selected, false);
});

test('the active mark shows only while the list has focus', () => {
  const { list, rows } = build();
  assert.equal(rows().some((r) => r.hasAttribute('data-active')), false);
  list.focus();
  assert.equal(rows().some((r) => r.hasAttribute('data-active')), true);
  list.blur();
  assert.equal(rows().some((r) => r.hasAttribute('data-active')), false);
});

test('clicking a row focuses the list and toggles that option', () => {
  const { sel, list, rows, changes } = build();
  rows()[3].dispatchEvent({ type: 'click' });
  assert.equal(document.activeElement, list);
  assert.equal(sel.options[3].selected, true);
  assert.equal(rows()[3].hasAttribute('data-active'), true);
  assert.deepEqual(changes, ['b,d']);
});

test('clicking the label focuses the list', () => {
  const { label, list } = build();
  label.dispatchEvent({ type: 'click' });
  assert.equal(document.activeElement, list);
});

test('a disabled select renders a list that cannot be focused', () => {
  const { list } = build({ disabled: true });
  assert.equal(list.getAttribute('aria-disabled'), 'true');
  assert.equal(list.tabIndex, -1);
});

test('a programmatic change repaints the rows', () => {
  const { sel, rows } = build();
  sel.options[0].selected = true;
  sel.dispatchEvent(new Event('change', { bubbles: true }));
  assert.equal(rows()[0].getAttribute('aria-selected'), 'true');
});

test('destroy restores the native select and removes the list and the listeners', () => {
  const { sel, host, label, list } = build();
  multiselect.destroy(sel);
  assert.equal(sel.hidden, false);
  assert.equal(sel.hasAttribute('data-z-native'), false);
  assert.equal(sel.hasAttribute('aria-hidden'), false);
  assert.equal(sel.hasAttribute('tabindex'), false);
  assert.equal(host.querySelector('.z-multiselect__list'), null);
  document.activeElement = null;
  label.dispatchEvent({ type: 'click' });
  assert.equal(document.activeElement, null);
  list.dispatchEvent({ type: 'keydown', key: ' ' });
  assert.equal(sel.options[0].selected, false);
});

test('an invalid event on the native select focuses the list and flags it; change clears the flag', () => {
  const { sel, list } = build();
  sel.dispatchEvent({ type: 'invalid', bubbles: false });
  assert.equal(document.activeElement, list);
  assert.equal(list.getAttribute('aria-invalid'), 'true');
  sel.options[0].selected = true;
  sel.dispatchEvent(new Event('change', { bubbles: true }));
  assert.equal(list.hasAttribute('aria-invalid'), false);
});

test('the label click is default-prevented so the native select does not take the focus', () => {
  const { label } = build();
  assert.equal(label.dispatchEvent({ type: 'click' }), false);
});

test('without a label the list is named by the title of the select', () => {
  const sel = el('select', { 'data-z': 'multiselect', multiple: '', title: 'Etiquetas' }, [el('option', { value: 'a' }, ['Alfa'])]);
  const host = el('span', { class: 'z-input z-multiselect' }, [sel]);
  root([host]);
  multiselect.init(sel);
  assert.equal(host.querySelector('.z-multiselect__list').getAttribute('aria-label'), 'Etiquetas');
});
