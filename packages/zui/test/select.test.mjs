import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document } from './dom.mjs';
import * as select from '../src/js/select.js';

function build({ disabled = false, groups = false } = {}) {
  const opts = [
    el('option', { value: 'br' }, ['Brasil']),
    el('option', { value: 'pt' }, ['Portugal']),
    el('option', { value: 'ar', disabled: '' }, ['Argentina']),
    el('option', { value: 'us' }, ['Estados Unidos']),
  ];
  const kids = groups
    ? [el('option', { value: '' }, ['Escolha']), el('optgroup', { label: 'Américas' }, opts.slice(0, 1)), el('optgroup', { label: 'Europa' }, opts.slice(1))]
    : opts;
  const sel = el('select', { 'data-z': 'select', id: 'pais', ...(disabled ? { disabled: '' } : {}) }, kids);
  const label = el('label', { for: 'pais' }, ['País']);
  const host = el('span', { class: 'z-input z-select' }, [sel]);
  const outside = el('button');
  root([el('div', { class: 'z-field' }, [label, host]), outside]);
  const changes = [];
  sel.addEventListener('change', () => changes.push(sel.value));
  document.activeElement = null;
  select.init(sel);
  const trigger = host.querySelector('.z-select__trigger');
  const panel = host.querySelector('.z-select__panel');
  const rows = () => Array.from(panel.querySelectorAll('.z-option'));
  const key = (k, extra = {}) => trigger.dispatchEvent({ type: 'keydown', key: k, ...extra });
  return { sel, host, label, trigger, panel, rows, key, changes, outside };
}

test('init builds a combobox trigger and a hidden listbox panel, and hides the native select', () => {
  const { sel, trigger, panel, label } = build();
  assert.equal(trigger.getAttribute('role'), 'combobox');
  assert.equal(trigger.getAttribute('aria-haspopup'), 'listbox');
  assert.equal(trigger.getAttribute('aria-expanded'), 'false');
  assert.equal(trigger.textContent, 'Brasil');
  assert.equal(panel.hidden, true);
  const list = panel.querySelector('[role=listbox]');
  assert.equal(trigger.getAttribute('aria-controls'), list.id);
  assert.equal(trigger.getAttribute('aria-labelledby'), label.id);
  assert.ok(label.id);
  assert.equal(sel.hidden, false, 'kept in layout so a required select can show validation');
  assert.equal(sel.hasAttribute('data-z-native'), true);
  assert.equal(sel.getAttribute('aria-hidden'), 'true');
  assert.equal(sel.tabIndex, -1);
});

test('ArrowDown opens and moves the active option; Enter chooses, closes and updates the native <select> and fires change', () => {
  const { sel, trigger, panel, rows, key, changes } = build();
  key('ArrowDown');
  assert.equal(trigger.getAttribute('aria-expanded'), 'true');
  assert.equal(panel.hidden, false);
  assert.equal(rows()[0].hasAttribute('data-active'), true, 'the chosen option starts active');
  assert.equal(trigger.getAttribute('aria-activedescendant'), rows()[0].id);
  key('ArrowDown');
  assert.equal(rows()[1].hasAttribute('data-active'), true);
  assert.equal(rows()[0].hasAttribute('data-active'), false);
  assert.equal(trigger.getAttribute('aria-activedescendant'), rows()[1].id);
  const prevented = !key('Enter');
  assert.equal(prevented, true);
  assert.equal(sel.value, 'pt');
  assert.deepEqual(changes, ['pt']);
  assert.equal(trigger.textContent, 'Portugal');
  assert.equal(panel.hidden, true);
  assert.equal(trigger.getAttribute('aria-expanded'), 'false');
  assert.equal(trigger.hasAttribute('aria-activedescendant'), false);
  assert.equal(rows()[1].getAttribute('aria-selected'), 'true');
  assert.equal(rows()[0].getAttribute('aria-selected'), 'false');
});

test('arrow keys skip disabled options and wrap around; Home and End jump', () => {
  const { sel, rows, key } = build();
  sel.selectedIndex = 1;
  sel.dispatchEvent(new Event('change', { bubbles: true }));
  key('ArrowDown'); // opens at Portugal
  assert.equal(rows()[1].hasAttribute('data-active'), true);
  key('ArrowDown'); // Argentina is disabled -> Estados Unidos
  assert.equal(rows()[3].hasAttribute('data-active'), true);
  key('ArrowDown'); // wraps to Brasil
  assert.equal(rows()[0].hasAttribute('data-active'), true);
  key('End');
  assert.equal(rows()[3].hasAttribute('data-active'), true);
  key('Home');
  assert.equal(rows()[0].hasAttribute('data-active'), true);
});

test('Esc closes, gives the focus back to the trigger and does not leak to ancestors', () => {
  const { host, trigger, panel, key } = build();
  let leaked = false;
  host.addEventListener('keydown', () => { leaked = true; });
  key('ArrowDown');
  assert.equal(panel.hidden, false);
  assert.notEqual(document.activeElement, trigger);
  leaked = false;
  key('Escape');
  assert.equal(panel.hidden, true);
  assert.equal(trigger.getAttribute('aria-expanded'), 'false');
  assert.equal(document.activeElement, trigger);
  assert.equal(leaked, false);
});

test('clicking an option chooses it; a disabled option is inert', () => {
  const { sel, rows, trigger, changes } = build();
  trigger.dispatchEvent({ type: 'click' });
  assert.equal(trigger.getAttribute('aria-expanded'), 'true');
  rows()[2].dispatchEvent({ type: 'click' });
  assert.equal(sel.value, 'br');
  assert.equal(rows()[2].getAttribute('aria-disabled'), 'true');
  rows()[3].dispatchEvent({ type: 'click' });
  assert.equal(sel.value, 'us');
  assert.deepEqual(changes, ['us']);
  assert.equal(document.activeElement, trigger);
});

test('a click outside closes the panel; a click inside does not', () => {
  const { host, trigger, panel, outside } = build();
  trigger.dispatchEvent({ type: 'click' });
  document.dispatchEvent({ type: 'mousedown', target: host.querySelector('.z-select__list') });
  assert.equal(panel.hidden, false);
  document.dispatchEvent({ type: 'mousedown', target: outside });
  assert.equal(panel.hidden, true);
  assert.equal(trigger.getAttribute('aria-expanded'), 'false');
});

test('blur closes the panel', () => {
  const { trigger, panel, key } = build();
  trigger.focus();
  key('ArrowDown');
  assert.equal(panel.hidden, false);
  trigger.blur();
  assert.equal(panel.hidden, true);
});

test('typing a letter opens the panel and jumps to the first option that starts with it', () => {
  const { rows, key, panel } = build();
  key('p');
  assert.equal(rows()[1].hasAttribute('data-active'), true);
  assert.equal(panel.hidden, false);
});

test('the panel opens upward when there is no room below', () => {
  const { trigger, panel, key } = build();
  trigger._rect = { top: 700, bottom: 736, left: 0, right: 200 };
  key('ArrowDown');
  assert.equal(panel.getAttribute('data-placement'), 'up');
});

test('optgroups become group labels; an empty-value option shows as a placeholder', () => {
  const { host, trigger } = build({ groups: true });
  const groups = Array.from(host.querySelectorAll('.z-option-group'));
  assert.deepEqual(groups.map((g) => g.textContent), ['Américas', 'Europa']);
  assert.equal(groups[0].getAttribute('role'), 'presentation');
  assert.equal(trigger.hasAttribute('data-placeholder'), true);
  assert.equal(trigger.textContent, 'Escolha');
  assert.equal(host.querySelectorAll('.z-option').length, 5);
  assert.equal(host.querySelectorAll('.z-option--grouped').length, 4);
});

test('a disabled select renders a disabled trigger that does not open', () => {
  const { trigger, panel, key } = build({ disabled: true });
  assert.equal(trigger.disabled, true);
  trigger.dispatchEvent({ type: 'click' });
  key('ArrowDown');
  assert.equal(panel.hidden, true);
});

test('a programmatic change repaints the trigger', () => {
  const { sel, trigger } = build();
  sel.selectedIndex = 3;
  sel.dispatchEvent(new Event('change', { bubbles: true }));
  assert.equal(trigger.textContent, 'Estados Unidos');
});

test('clicking the label focuses the trigger', () => {
  const { label, trigger } = build();
  label.dispatchEvent({ type: 'click' });
  assert.equal(document.activeElement, trigger);
});

test('aria-invalid and aria-describedby of the select are mirrored on the trigger', () => {
  const sel = el('select', { 'data-z': 'select', id: 's', 'aria-invalid': 'true', 'aria-describedby': 'dica' }, [el('option', { value: 'a' }, ['A'])]);
  const host = el('span', { class: 'z-input z-select' }, [sel]);
  root([host]);
  select.init(sel);
  const trigger = host.querySelector('.z-select__trigger');
  assert.equal(trigger.getAttribute('aria-invalid'), 'true');
  assert.equal(trigger.getAttribute('aria-describedby'), 'dica');
});

test('destroy restores the native select, removes the built nodes and the listeners', () => {
  const { sel, host, label, trigger, outside } = build();
  select.destroy(sel);
  assert.equal(sel.hidden, false);
  assert.equal(sel.hasAttribute('data-z-native'), false);
  assert.equal(sel.hasAttribute('tabindex'), false);
  assert.equal(sel.hasAttribute('aria-hidden'), false);
  assert.equal(host.querySelector('.z-select__trigger'), null);
  assert.equal(host.querySelector('.z-select__panel'), null);
  document.activeElement = null;
  label.dispatchEvent({ type: 'click' });
  assert.equal(document.activeElement, null);
  trigger.dispatchEvent({ type: 'click' });
  assert.equal(trigger.getAttribute('aria-expanded'), 'false');
  document.dispatchEvent({ type: 'mousedown', target: outside });
});

test('an invalid event on the native select (required, submit) focuses the trigger and flags it; change clears the flag', () => {
  const { sel, trigger } = build();
  sel.setAttribute('required', '');
  sel.dispatchEvent({ type: 'invalid', bubbles: false });
  assert.equal(document.activeElement, trigger);
  assert.equal(trigger.getAttribute('aria-invalid'), 'true');
  sel.selectedIndex = 1;
  sel.dispatchEvent(new Event('change', { bubbles: true }));
  assert.equal(trigger.hasAttribute('aria-invalid'), false);
});

test('destroy stops listening to invalid', () => {
  const { sel, trigger } = build();
  select.destroy(sel);
  document.activeElement = null;
  sel.dispatchEvent({ type: 'invalid', bubbles: false });
  assert.equal(document.activeElement, null);
  assert.equal(trigger.hasAttribute('aria-invalid'), false);
});

test('the label click is default-prevented so the native select does not take the focus', () => {
  const { label } = build();
  assert.equal(label.dispatchEvent({ type: 'click' }), false);
});
