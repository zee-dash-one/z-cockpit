// tree: <ul class="z-list z-list--tree" role="tree" data-z="tree"> of <li role="none"> holding a
// <div class="z-list__item" role="treeitem" aria-level aria-expanded?> and, for a parent, a sibling <ul role="group">.
// ARIA tree pattern with a roving tabindex: only one item (the selected one, else the first) has tabindex 0.
//   ArrowDown/Up   next/previous visible item (hidden groups are skipped, no wrap)
//   ArrowRight     opens a closed parent; on an open one goes to its first child
//   ArrowLeft      closes an open parent; otherwise goes to the parent item
//   Home/End       first/last visible item
//   Enter/Space    selects the item (aria-selected, only one) and toggles it when it is a parent
// A click does the same as Enter. The module owns aria-expanded, aria-selected, tabindex and the group's hidden.
// Without JS the markup is open and usable: every group ships open and no item has a tabindex (they are not focusable,
// the text is readable). init() hides the groups whose item says aria-expanded="false" and sets the roving tabindex;
// destroy() removes the listeners and restores that open, untabbed markup.
const bound = new WeakMap(); // tree -> teardown function

const ITEM = '[role="treeitem"]';

const items = (tree) => Array.from(tree.querySelectorAll(ITEM));
const visible = (tree) => items(tree).filter((n) => !n.closest('[role="group"][hidden]'));
const level = (n) => Number(n.getAttribute('aria-level')) || 1;
const group = (n) => Array.prototype.find.call(n.parentNode.children, (c) => c.getAttribute && c.getAttribute('role') === 'group') || null;

function focusItem(tree, n) {
  for (const x of items(tree)) x.tabIndex = -1;
  n.tabIndex = 0;
  n.focus();
}

function toggle(n, open) {
  const g = group(n);
  if (!g) return;
  n.setAttribute('aria-expanded', open ? 'true' : 'false');
  g.hidden = !open;
}

function select(tree, n) {
  for (const x of items(tree)) x.setAttribute('aria-selected', x === n ? 'true' : 'false');
}

function activate(tree, n) {
  select(tree, n);
  if (n.hasAttribute('aria-expanded')) toggle(n, n.getAttribute('aria-expanded') !== 'true');
}

export function init(tree) {
  if (bound.has(tree)) return;
  const all = items(tree);
  for (const n of all) {
    n.tabIndex = -1;
    if (n.getAttribute('aria-expanded') === 'false') { const g = group(n); if (g) g.hidden = true; }
  }
  const stop = all.find((n) => n.getAttribute('aria-selected') === 'true' && !n.closest('[role="group"][hidden]')) || visible(tree)[0];
  if (stop) stop.tabIndex = 0;

  const own = (e) => {
    const n = e.target.closest(ITEM);
    return n && tree.contains(n) ? n : null;
  };
  const onClick = (e) => {
    const n = own(e);
    if (!n) return;
    select(tree, n);
    focusItem(tree, n);
    if (n.hasAttribute('aria-expanded')) toggle(n, n.getAttribute('aria-expanded') !== 'true');
  };
  const onKey = (e) => {
    const n = own(e);
    if (!n) return;
    const rows = visible(tree);
    const i = rows.indexOf(n);
    const k = e.key;
    const go = (t) => { e.preventDefault(); if (t) focusItem(tree, t); };
    if (k === 'ArrowDown') go(rows[i + 1]);
    else if (k === 'ArrowUp') go(rows[i - 1]);
    else if (k === 'Home') go(rows[0]);
    else if (k === 'End') go(rows[rows.length - 1]);
    else if (k === 'ArrowRight') {
      e.preventDefault();
      const open = n.getAttribute('aria-expanded');
      if (open === 'false') toggle(n, true);
      else if (open === 'true' && rows[i + 1]) focusItem(tree, rows[i + 1]);
    } else if (k === 'ArrowLeft') {
      e.preventDefault();
      if (n.getAttribute('aria-expanded') === 'true') toggle(n, false);
      else {
        for (let j = i - 1; j >= 0; j--) {
          if (level(rows[j]) < level(n)) { focusItem(tree, rows[j]); break; }
        }
      }
    } else if (k === 'Enter' || k === ' ') {
      e.preventDefault();
      activate(tree, n);
    }
  };
  tree.addEventListener('click', onClick);
  tree.addEventListener('keydown', onKey);
  bound.set(tree, () => {
    tree.removeEventListener('click', onClick);
    tree.removeEventListener('keydown', onKey);
  });
}

export function destroy(tree) {
  const off = bound.get(tree);
  if (!off) return;
  off();
  bound.delete(tree);
  for (const n of items(tree)) {
    n.removeAttribute('tabindex');
    const g = group(n);
    if (g) g.hidden = false;
  }
}
