import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root } from './dom.mjs';
import * as table from '../src/js/table.js';

const ROWS = [
  ['Charlie', '10', 'b'],
  ['alpha', '2', 'c'],
  ['Bravo', '33', 'a'],
  ['Delta', '4', 'd'],
  ['Echo', '5', 'e'],
];

// panel > bar(search) + table(thead: all | Nome | Valor | Letra ; tbody rows + empty row) + foot(selected, pager)
function build({ size, values = true, pager = false } = {}) {
  const th = (label) => el('th', { scope: 'col', 'aria-sort': 'none' }, [el('button', { type: 'button', class: 'z-table__sort' }, [label])]);
  const all = el('input', { type: 'checkbox', 'data-z-all': '' });
  const rows = ROWS.map(([name, n, l]) => el('tr', {}, [
    el('td', {}, [el('input', { type: 'checkbox' })]),
    el('td', {}, [name]),
    el('td', values ? { class: 'z-table__num', 'data-value': n } : { class: 'z-table__num' }, [n + ' un']),
    el('td', {}, [l]),
  ]));
  const empty = el('tr', { class: 'z-table__empty', hidden: '' }, [el('td', { colspan: '4' }, ['Nada.'])]);
  const tbody = el('tbody', {}, [...rows, empty]);
  const search = el('input', { type: 'search' });
  const found = el('span', { 'data-z-found': '' });
  const selected = el('span', { 'data-z-selected': '' });
  const bulk = el('button', { type: 'button', 'data-z-bulk': '' });
  const nav = el('nav', { class: 'z-pagination' }, [el('ul')]);
  const attrs = { 'data-z': 'table' };
  if (size) attrs['data-z-page-size'] = String(size);
  const panel = el('div', { class: 'z-panel', ...attrs }, [
    el('div', {}, [search, found]),
    el('table', { class: 'z-table' }, [el('thead', {}, [el('tr', {}, [el('th', {}, [all]), th('Nome'), th('Valor'), th('Letra')])]), tbody]),
    el('div', {}, [selected, bulk, ...(pager ? [nav] : [])]),
  ]);
  root([panel]);
  table.init(panel);
  const heads = Array.from(panel.querySelectorAll('thead th'));
  const order = () => tbody.children.filter((r) => !r.hasAttribute('class')).map((r) => r.children[1].textContent);
  const sortBy = (i) => heads[i].querySelector('button').dispatchEvent({ type: 'click' });
  const visible = () => rows.filter((r) => !r.hidden);
  const names = () => visible().map((r) => r.children[1].textContent);
  const tick = (r, on = true) => { const c = r.querySelector('input'); c.checked = on; c.dispatchEvent({ type: 'change' }); };
  const go = (g) => Array.from(nav.querySelectorAll('button')).find((b) => b.getAttribute('data-go') === g).dispatchEvent({ type: 'click' });
  const type = (text) => { search.value = text; search.dispatchEvent({ type: 'input' }); };
  return { panel, rows, heads, order, sortBy, all, search, found, selected, bulk, nav, empty, visible, names, tick, go, type };
}

test('clicar no cabeçalho ordena asc → desc e grava aria-sort', () => {
  const t = build();
  t.sortBy(1);
  assert.deepEqual(t.order(), ['alpha', 'Bravo', 'Charlie', 'Delta', 'Echo']);
  assert.equal(t.heads[1].getAttribute('aria-sort'), 'ascending');
  t.sortBy(1);
  assert.deepEqual(t.order(), ['Echo', 'Delta', 'Charlie', 'Bravo', 'alpha']);
  assert.equal(t.heads[1].getAttribute('aria-sort'), 'descending');
  t.sortBy(3);
  assert.equal(t.heads[1].getAttribute('aria-sort'), 'none', 'the other sortable columns go back to none');
  assert.equal(t.heads[3].getAttribute('aria-sort'), 'ascending');
  assert.equal(t.heads[0].hasAttribute('aria-sort'), false, 'a column with no sort button is left alone');
});

test('ordenação numérica usa data-value quando existir', () => {
  const t = build();
  t.sortBy(2);
  assert.deepEqual(t.order(), ['alpha', 'Delta', 'Echo', 'Charlie', 'Bravo'], '2, 4, 5, 10, 33 (not text order 10, 2, 33, 4, 5)');
  const plain = build({ values: false });
  plain.sortBy(2);
  assert.deepEqual(plain.order(), ['Charlie', 'alpha', 'Bravo', 'Delta', 'Echo'], 'without data-value the text "10 un" sorts as text');
});

test('selecionar todos marca as linhas visíveis e fica indeterminado com seleção parcial', () => {
  const t = build();
  t.all.checked = true;
  t.all.dispatchEvent({ type: 'change' });
  assert.ok(t.rows.every((r) => r.querySelector('input').checked && r.getAttribute('aria-selected') === 'true'));
  assert.equal(t.selected.textContent, '5');
  assert.equal(t.bulk.disabled, false);
  t.tick(t.rows[0], false);
  assert.equal(t.all.checked, false);
  assert.equal(t.all.indeterminate, true);
  assert.equal(t.rows[0].getAttribute('aria-selected'), 'false');
  assert.equal(t.selected.textContent, '4');
  for (const r of t.rows) t.tick(r, false);
  assert.equal(t.all.indeterminate, false);
  assert.equal(t.bulk.disabled, true, 'bulk actions need a selection');
});

test('select all only touches the rows the search leaves visible', () => {
  const t = build();
  t.type('a');
  t.all.checked = true;
  t.all.dispatchEvent({ type: 'change' });
  const on = t.rows.filter((r) => r.querySelector('input').checked).map((r) => r.children[1].textContent);
  assert.deepEqual(on, ['Charlie', 'alpha', 'Bravo', 'Delta']);
});

test('busca filtra por texto e reinicia na página 1', () => {
  const t = build({ size: 2, pager: true });
  assert.equal(t.visible().length, 2);
  t.go('3');
  assert.deepEqual(t.names(), ['Echo']);
  t.type('A');
  assert.equal(t.nav.querySelector('[aria-current="page"]').textContent, '1');
  assert.deepEqual(t.names(), ['Charlie', 'alpha']);
  assert.equal(t.found.textContent, '4', 'Charlie, alpha, Bravo and Delta match "a"');
  t.type('zzz');
  assert.equal(t.visible().length, 0);
  assert.equal(t.empty.hidden, false, 'the empty row shows when nothing matches');
  assert.equal(t.found.textContent, '0');
  t.type('');
  assert.equal(t.empty.hidden, true);
  assert.equal(t.found.textContent, '5');
});

test('paging hides rows beyond the page and sorting keeps the page size', () => {
  const t = build({ size: 2, pager: true });
  t.sortBy(1);
  assert.deepEqual(t.names(), ['alpha', 'Bravo']);
  t.go('next');
  assert.deepEqual(t.names(), ['Charlie', 'Delta']);
});

test('init syncs aria-selected from the checkboxes, and destroy stops listening', () => {
  const t = build();
  t.rows.forEach((r) => assert.equal(r.getAttribute('aria-selected'), 'false'));
  table.destroy(t.panel);
  t.sortBy(1);
  assert.equal(t.heads[1].getAttribute('aria-sort'), 'none');
  table.init(t.panel);
  table.init(t.panel);
  t.sortBy(1);
  assert.equal(t.heads[1].getAttribute('aria-sort'), 'ascending', 'init twice binds once');
});
