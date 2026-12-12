import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document } from './dom.mjs';
import * as combobox from '../src/js/combobox.js';

const CITIES = [['São Paulo', 'SP'], ['Salvador', 'BA'], ['Santos', 'SP'], ['Curitiba', 'PR'], ['Brasília', 'DF'], ['Belém', 'PA']];

function build() {
  const input = el('input', { 'data-z': 'combobox', id: 'cidade', list: 'cidades', type: 'text' });
  const label = el('label', { for: 'cidade' }, ['Cidade']);
  const host = el('span', { class: 'z-input z-combobox' }, [input]);
  const dl = el('datalist', { id: 'cidades' }, CITIES.map(([v, m]) => el('option', { value: v, 'data-meta': m })));
  const outside = el('button');
  root([el('div', { class: 'z-field' }, [label, host, dl]), outside]);
  const events = [];
  input.addEventListener('change', () => events.push(['change', input.value]));
  input.addEventListener('input', () => events.push(['input', input.value]));
  document.activeElement = null;
  combobox.init(input);
  const panel = host.querySelector('.z-combobox__panel');
  const rows = () => Array.from(panel.querySelectorAll('.z-option'));
  const names = () => rows().map((r) => r.querySelector('.z-option__main').textContent);
  const type = (text) => {
    input.value = text;
    input.dispatchEvent(new Event('input', { bubbles: true }));
  };
  const key = (k) => input.dispatchEvent({ type: 'keydown', key: k });
  events.length = 0;
  return { input, host, label, panel, rows, names, type, key, events, outside, dl };
}

test('init applies the ARIA 1.2 combobox attributes and drops the native datalist popup', () => {
  const { input, panel, label } = build();
  assert.equal(input.getAttribute('role'), 'combobox');
  assert.equal(input.getAttribute('aria-autocomplete'), 'list');
  assert.equal(input.getAttribute('aria-expanded'), 'false');
  assert.equal(input.getAttribute('autocomplete'), 'off');
  assert.equal(input.hasAttribute('list'), false);
  const list = panel.querySelector('[role=listbox]');
  assert.equal(input.getAttribute('aria-controls'), list.id);
  assert.equal(list.getAttribute('aria-labelledby'), label.id);
  assert.equal(panel.hidden, true);
});

test('typing filters the options by prefix, ignoring case and accents', () => {
  const { names, type, panel, input } = build();
  type('SA');
  assert.deepEqual(names(), ['São Paulo', 'Salvador', 'Santos']);
  assert.equal(panel.hidden, false);
  assert.equal(input.getAttribute('aria-expanded'), 'true');
  type('sao');
  assert.deepEqual(names(), ['São Paulo']);
  type('brasí');
  assert.deepEqual(names(), ['Brasília']);
  type('BELEM');
  assert.deepEqual(names(), ['Belém']);
  type('paulo');
  assert.deepEqual(names(), [], 'a prefix filter does not match the middle of a value');
  assert.equal(panel.querySelector('.z-combobox__empty').hidden, false);
});

test('the matched prefix is highlighted and the meta text is shown', () => {
  const { rows, type } = build();
  type('sa');
  const first = rows()[0];
  assert.equal(first.querySelector('mark').textContent, 'Sã');
  assert.equal(first.querySelector('.z-option__meta').textContent, 'SP');
});

test('aria-activedescendant points to the active option and follows the arrows', () => {
  const { input, rows, type, key } = build();
  type('sa');
  assert.equal(input.getAttribute('aria-activedescendant'), rows()[0].id);
  assert.equal(rows()[0].hasAttribute('data-active'), true);
  key('ArrowDown');
  assert.equal(input.getAttribute('aria-activedescendant'), rows()[1].id);
  assert.equal(rows()[0].hasAttribute('data-active'), false);
  key('ArrowUp');
  key('ArrowUp'); // wraps to the last
  assert.equal(input.getAttribute('aria-activedescendant'), rows()[2].id);
});

test('ArrowDown on a closed combobox opens the full list without choosing anything', () => {
  const { input, names, panel, key } = build();
  key('ArrowDown');
  assert.equal(panel.hidden, false);
  assert.equal(names().length, 6);
  assert.equal(input.hasAttribute('aria-activedescendant'), false);
  key('ArrowDown');
  assert.equal(input.getAttribute('aria-activedescendant'), panel.querySelectorAll('.z-option')[0].id);
});

test('Enter picks the active option: value, input and change events, closed panel', () => {
  const { input, panel, type, key, events } = build();
  type('sa');
  events.length = 0;
  key('ArrowDown');
  const prevented = !key('Enter');
  assert.equal(prevented, true);
  assert.equal(input.value, 'Salvador');
  assert.deepEqual(events, [['input', 'Salvador'], ['change', 'Salvador']]);
  assert.equal(panel.hidden, true);
  assert.equal(input.getAttribute('aria-expanded'), 'false');
  assert.equal(input.hasAttribute('aria-activedescendant'), false);
});

test('Enter without an active option leaves the form alone (no preventDefault)', () => {
  const { panel, key } = build();
  key('ArrowDown');
  assert.equal(key('Enter'), true);
  assert.equal(panel.hidden, false);
});

test('Esc closes keeping the typed text and does not leak to ancestors', () => {
  const { input, host, panel, type, key } = build();
  let leaked = false;
  host.addEventListener('keydown', () => { leaked = true; });
  type('zz');
  key('Escape');
  assert.equal(panel.hidden, true);
  assert.equal(input.value, 'zz');
  assert.equal(leaked, false);
});

test('clicking an option picks it', () => {
  const { input, rows, type, events } = build();
  type('s');
  events.length = 0;
  rows()[2].dispatchEvent({ type: 'click' });
  assert.equal(input.value, 'Santos');
  assert.deepEqual(events.map((e) => e[0]), ['input', 'change']);
});

test('the toggle button opens and closes the list, and clicking outside closes it', () => {
  const { host, input, panel, outside } = build();
  const toggle = host.querySelector('.z-combobox__toggle');
  assert.equal(toggle.getAttribute('aria-label'), 'Mostrar opções');
  assert.equal(toggle.tabIndex, -1);
  toggle.dispatchEvent({ type: 'click' });
  assert.equal(panel.hidden, false);
  assert.equal(document.activeElement, input);
  toggle.dispatchEvent({ type: 'click' });
  assert.equal(panel.hidden, true);
  input.dispatchEvent({ type: 'click' });
  assert.equal(panel.hidden, false);
  document.dispatchEvent({ type: 'mousedown', target: panel });
  assert.equal(panel.hidden, false);
  document.dispatchEvent({ type: 'mousedown', target: outside });
  assert.equal(panel.hidden, true);
});

test('blur and Tab close the panel', () => {
  const { input, panel, key } = build();
  input.focus();
  key('ArrowDown');
  key('Tab');
  assert.equal(panel.hidden, true);
  key('ArrowDown');
  input.blur();
  assert.equal(panel.hidden, true);
});

test('an announcement for screen readers reports how many suggestions there are', () => {
  const { host, type } = build();
  const status = host.querySelector('[role=status]');
  type('sa');
  assert.equal(status.textContent, '3 sugestões');
  type('sao');
  assert.equal(status.textContent, '1 sugestão');
  type('xx');
  assert.equal(status.textContent, 'nenhuma sugestão');
});

test('a value that matches an option exactly shows the whole list with that option chosen', () => {
  const { rows, type } = build();
  type('Santos');
  assert.equal(rows().length, 6);
  const chosen = rows().filter((r) => r.getAttribute('aria-selected') === 'true');
  assert.deepEqual(chosen.map((r) => r.querySelector('.z-option__main').textContent), ['Santos']);
});

test('destroy restores the native input and removes everything the module built', () => {
  const { input, host, type, panel, dl } = build();
  combobox.destroy(input);
  assert.equal(input.getAttribute('list'), 'cidades');
  assert.equal(input.hasAttribute('role'), false);
  assert.equal(input.hasAttribute('aria-expanded'), false);
  assert.equal(input.hasAttribute('aria-controls'), false);
  assert.equal(input.hasAttribute('aria-autocomplete'), false);
  assert.equal(input.hasAttribute('autocomplete'), false);
  assert.equal(host.querySelector('.z-combobox__panel'), null);
  assert.equal(host.querySelector('.z-combobox__toggle'), null);
  assert.equal(dl.parent !== null, true);
  type('sa');
  assert.equal(panel.hidden, true);
});
