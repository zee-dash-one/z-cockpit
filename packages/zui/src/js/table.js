// table: sort, select all, search and paginate for a z-table. Put data-z="table" on the element that holds the table
// (usually the z-panel); the pieces are found inside it:
//   th[aria-sort] > .z-table__sort   a button; a click sorts asc, then desc, and writes aria-sort (the others go to "none").
//                                    A cell sorts by its data-value when it has one (numbers compare as numbers), else by its text.
//   [data-z-all]                     the select-all checkbox (header or foot): marks the VISIBLE rows; indeterminate when partial.
//   tbody tr input[type=checkbox]    a row's checkbox; the row mirrors it in aria-selected.
//   input[type=search]               filters the rows by their text (accents and case ignored) and goes back to page 1.
//   .z-pagination                    the pager nav (pagination.js); data-z-page-size on the root sets the rows per page (default 10);
//                                    a select[data-z-size-select] changes it.
//   [data-z-found] / [data-z-selected]  receive the number of rows that match / are selected; [data-z-bulk] is disabled with no selection.
//   tr.z-table__empty                the "nothing found" row, shown when no row matches.
// Without JS the table renders every row and reads in order; this module only hides rows (hidden) to page and to filter.
import { pager } from './pagination.js';

const bound = new WeakMap(); // root -> teardown function

const fold = (s) => String(s).normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
const cellsOf = (row) => Array.from(row.children).filter((c) => c.nodeType === 1);
const isNum = (s) => String(s).trim() !== '' && Number.isFinite(Number(s));

export function init(root) {
  if (bound.has(root)) return;
  const tbl = root.querySelector('table');
  if (!tbl) return;
  const body = tbl.querySelector('tbody');
  const empty = body.querySelector('.z-table__empty');
  const rows = () => Array.from(body.querySelectorAll('tr')).filter((r) => r !== empty);
  const boxOf = (row) => row.querySelector('input[type=checkbox]');
  const alls = root.querySelectorAll('[data-z-all]');
  const search = root.querySelector('input[type=search]');
  const sizeSelect = root.querySelector('[data-z-size-select]');
  const found = root.querySelectorAll('[data-z-found]');
  const selected = root.querySelectorAll('[data-z-selected]');
  const bulk = root.querySelectorAll('[data-z-bulk]');
  const nav = root.querySelector('.z-pagination');

  const filtered = new WeakSet(); // rows the search leaves out
  let page = 1;
  const size = () => Math.max(1, parseInt(sizeSelect?.value || root.getAttribute('data-z-page-size'), 10) || 10);
  const matching = () => rows().filter((r) => !filtered.has(r));
  const visible = () => rows().filter((r) => !r.hidden);

  const pg = nav
    ? pager(nav.querySelector('ul') ? nav : (nav.append(nav.ownerDocument.createElement('ul')), nav), {
        onChange(p) {
          page = p;
          paginate();
          refresh();
        },
      })
    : null;

  function paginate() {
    const hit = matching();
    const pages = Math.max(1, Math.ceil(hit.length / size()));
    page = Math.min(page, pages);
    const start = (page - 1) * size();
    for (const r of rows()) {
      const i = hit.indexOf(r);
      r.hidden = pg ? i < start || i >= start + size() : i < 0;
    }
    pg?.set(page, pages);
  }

  function refresh() {
    const vis = visible();
    const on = vis.filter((r) => boxOf(r)?.checked).length;
    for (const a of alls) {
      a.checked = vis.length > 0 && on === vis.length;
      a.indeterminate = on > 0 && on < vis.length;
    }
    const total = rows().filter((r) => boxOf(r)?.checked).length;
    for (const s of selected) s.textContent = String(total);
    for (const b of bulk) b.disabled = total === 0;
    const hit = matching().length;
    for (const f of found) f.textContent = String(hit);
    if (empty) empty.hidden = hit !== 0;
  }

  function mark(row) {
    row.setAttribute('aria-selected', String(!!boxOf(row)?.checked));
  }

  function sort(th) {
    const col = cellsOf(th.parentNode).indexOf(th);
    const dir = th.getAttribute('aria-sort') === 'ascending' ? 'descending' : 'ascending';
    for (const h of tbl.querySelectorAll('thead th')) if (h.hasAttribute('aria-sort')) h.setAttribute('aria-sort', 'none');
    th.setAttribute('aria-sort', dir);
    const val = (r) => {
      const c = cellsOf(r)[col];
      return c ? c.getAttribute('data-value') ?? c.textContent : '';
    };
    const sorted = rows()
      .map((r, i) => ({ r, i, v: val(r) }))
      .sort((a, b) => {
        const d = isNum(a.v) && isNum(b.v) ? Number(a.v) - Number(b.v) : String(a.v).localeCompare(String(b.v), 'pt-BR');
        return (dir === 'ascending' ? d : -d) || a.i - b.i;
      });
    for (const { r } of sorted) body.append(r);
    if (empty) body.append(empty);
    paginate();
    refresh();
  }

  const onClick = (e) => {
    const btn = e.target.closest('.z-table__sort');
    const th = btn?.closest('th');
    if (th && root.contains(th)) sort(th);
  };
  const onChange = (e) => {
    const t = e.target;
    if (t === sizeSelect) {
      page = 1;
      paginate();
      refresh();
    } else if (t.hasAttribute('data-z-all')) {
      for (const r of visible()) {
        const b = boxOf(r);
        if (b) b.checked = t.checked;
        mark(r);
      }
      refresh();
    } else if (body.contains(t) && t.matches('input[type=checkbox]')) {
      mark(t.closest('tr'));
      refresh();
    }
  };
  const onInput = (e) => {
    if (e.target !== search) return;
    const q = fold(search.value.trim());
    for (const r of rows()) {
      if (q && !fold(r.textContent).includes(q)) filtered.add(r);
      else filtered.delete(r);
    }
    page = 1;
    paginate();
    refresh();
  };
  root.addEventListener('click', onClick);
  root.addEventListener('change', onChange);
  root.addEventListener('input', onInput);

  rows().forEach(mark);
  paginate();
  refresh();

  bound.set(root, () => {
    root.removeEventListener('click', onClick);
    root.removeEventListener('change', onChange);
    root.removeEventListener('input', onInput);
    pg?.destroy();
  });
}

export function destroy(root) {
  const off = bound.get(root);
  if (!off) return;
  off();
  bound.delete(root);
}
