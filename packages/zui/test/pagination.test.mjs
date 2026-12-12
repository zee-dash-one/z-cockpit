import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document } from './dom.mjs';
import * as pagination from '../src/js/pagination.js';
import { pager } from '../src/js/pagination.js';

const nav = (attrs = {}) => {
  const n = el('nav', { class: 'z-pagination', 'aria-label': 'Paginação', ...attrs }, [el('ul')]);
  root([n]);
  return n;
};
const items = (n) => n.querySelector('ul').children;
const labels = (n) => items(n).map((li) => li.textContent);
const disabled = (n) => Array.from(n.querySelectorAll('button')).filter((b) => b.disabled).map((b) => b.textContent);
const click = (b) => b.dispatchEvent({ type: 'click' });

test('with total 8 and page 1 it renders « ‹ 1 2 3 … 8 › » with « and ‹ disabled', () => {
  const n = nav();
  pager(n, { total: 8, page: 1 });
  assert.deepEqual(labels(n), ['«', '‹', '1', '2', '3', '…', '8', '›', '»']);
  assert.deepEqual(disabled(n), ['«', '‹']);
  assert.equal(n.querySelector('[aria-current="page"]').textContent, '1');
});

test('page 5 renders 1 … 4 5 6 … N: an ellipsis stands for two or more pages, a one-page hole shows its page (as the shell does)', () => {
  const n = nav();
  pager(n, { total: 10, page: 5 });
  assert.deepEqual(labels(n).slice(2, -2), ['1', '…', '4', '5', '6', '…', '10']);
  assert.deepEqual(disabled(n), []);
  const m = nav();
  pager(m, { total: 8, page: 5 });
  assert.deepEqual(labels(m).slice(2, -2), ['1', '…', '4', '5', '6', '7', '8'], 'page 7 is a one-page hole: shown, not hidden');
  const k = nav();
  pager(k, { total: 8, page: 4 });
  assert.deepEqual(labels(k).slice(2, -2), ['1', '2', '3', '4', '5', '…', '8']);
});

test('the last page disables » and ›', () => {
  const n = nav();
  pager(n, { total: 8, page: 8 });
  assert.deepEqual(disabled(n), ['›', '»']);
  assert.deepEqual(labels(n).slice(2, -2), ['1', '…', '6', '7', '8']);
});

test('set(9) clamps to 8; set(0) clamps to 1', () => {
  const n = nav();
  const p = pager(n, { total: 8, page: 1 });
  p.set(9);
  assert.equal(p.get(), 8);
  assert.equal(n.querySelector('[aria-current="page"]').textContent, '8');
  p.set(0);
  assert.equal(p.get(), 1);
});

test('onChange receives the new page when the user clicks, and not on set()', () => {
  const n = nav();
  const seen = [];
  const p = pager(n, { total: 8, page: 1, onChange: (page) => seen.push(page) });
  click(Array.from(n.querySelectorAll('button')).find((b) => b.textContent === '3'));
  click(Array.from(n.querySelectorAll('button')).find((b) => b.getAttribute('aria-label') === 'Próxima página'));
  click(Array.from(n.querySelectorAll('button')).find((b) => b.getAttribute('aria-label') === 'Última página'));
  click(Array.from(n.querySelectorAll('button')).find((b) => b.getAttribute('aria-label') === 'Primeira página'));
  p.set(5);
  assert.deepEqual(seen, [3, 4, 8, 1]);
  assert.equal(p.get(), 5);
});

test('the clicked button keeps focus across the re-render; a button that turns disabled hands it to the current page', () => {
  const n = nav();
  pager(n, { total: 8, page: 2 });
  const prev = Array.from(n.querySelectorAll('button')).find((b) => b.getAttribute('aria-label') === 'Página anterior');
  prev.focus();
  click(prev);
  assert.equal(document.activeElement.getAttribute('aria-label'), 'Página 1', 'prev is now disabled: focus goes to the current page');
  const next = Array.from(n.querySelectorAll('button')).find((b) => b.getAttribute('aria-label') === 'Próxima página');
  next.focus();
  click(next);
  assert.equal(document.activeElement.getAttribute('aria-label'), 'Próxima página');
});

test('set(page, total) can change the total', () => {
  const n = nav();
  const p = pager(n, { total: 8, page: 1 });
  p.set(2, 3);
  assert.deepEqual(labels(n).slice(2, -2), ['1', '2', '3']);
});

test('a single page disables every arrow', () => {
  const n = nav();
  pager(n, { total: 1, page: 1 });
  assert.deepEqual(labels(n), ['«', '‹', '1', '›', '»']);
  assert.deepEqual(disabled(n), ['«', '‹', '›', '»']);
});

test('the data-z module reads data-z-total and data-z-page, fires z-pagination and unbinds on destroy', () => {
  const n = nav({ 'data-z': 'pagination', 'data-z-total': '8', 'data-z-page': '4' });
  const seen = [];
  n.addEventListener('z-pagination', (e) => seen.push(e.detail));
  pagination.init(n);
  assert.equal(n.querySelector('[aria-current="page"]').textContent, '4');
  click(Array.from(n.querySelectorAll('button')).find((b) => b.textContent === '5'));
  assert.deepEqual(seen, [{ page: 5, total: 8 }]);
  pagination.destroy(n);
  click(Array.from(n.querySelectorAll('button')).find((b) => b.textContent === '6'));
  assert.equal(seen.length, 1);
});

test('a nav without a <ul> gets one instead of throwing', () => {
  const n = el('nav', { class: 'z-pagination', 'data-z': 'pagination', 'data-z-total': '8' });
  root([n]);
  assert.doesNotThrow(() => pagination.init(n));
  assert.ok(n.querySelector('ul'));
  assert.deepEqual(n.querySelector('ul').children.map((li) => li.textContent), ['«', '‹', '1', '2', '3', '…', '8', '›', '»']);
});
