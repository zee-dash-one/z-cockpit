// tabs: <div class="z-tabs" role="tablist" data-z="tabs"> of <button class="z-tabs__tab" role="tab" aria-controls="panel-id">.
// ARIA tabs pattern with automatic activation and a roving tabindex:
//   ArrowRight/Left  next/previous tab with wrap-around; the tab gets focus and is activated
//   Home/End         first/last tab
//   click            activates the tab
// Activating a tab sets aria-selected, makes it the only tab stop and shows the panel named by aria-controls (every other
// panel of the list gets hidden). The panel lives anywhere in the same document or root, found by id.
// Without JS the markup is complete: every panel ships visible (no hidden) and no tab has a tabindex, so the page reads as
// a sequence. init() hides the panels of the unselected tabs and sets the roving tabindex; destroy() removes the
// listeners and restores that visible, untabbed markup.
// Only the direct role="tab" children of the list count, so a tablist inside a panel does not mix with its parent.
const bound = new WeakMap(); // tablist -> teardown function

const tabsOf = (list) => Array.from(list.children).filter((c) => c.getAttribute && c.getAttribute('role') === 'tab');

function panelOf(tab) {
  const id = tab.getAttribute('aria-controls');
  return id ? tab.getRootNode().querySelector(`[id="${id}"]`) : null;
}

function activate(list, tab, focus) {
  for (const t of tabsOf(list)) {
    const on = t === tab;
    t.setAttribute('aria-selected', on ? 'true' : 'false');
    t.tabIndex = on ? 0 : -1;
    const p = panelOf(t);
    if (p) p.hidden = !on;
  }
  if (focus) tab.focus();
}

export function init(list) {
  if (bound.has(list)) return;
  const all = tabsOf(list);
  if (!all.length) return;
  activate(list, all.find((t) => t.getAttribute('aria-selected') === 'true') || all[0], false);

  const own = (e) => {
    const t = e.target.closest('[role="tab"]');
    return t && t.parentNode === list ? t : null;
  };
  const onClick = (e) => {
    const t = own(e);
    if (t && !t.disabled) activate(list, t, false);
  };
  const onKey = (e) => {
    const t = own(e);
    if (!t) return;
    const tabs = tabsOf(list).filter((x) => !x.disabled);
    const i = tabs.indexOf(t);
    let to = null;
    if (e.key === 'ArrowRight') to = tabs[(i + 1) % tabs.length];
    else if (e.key === 'ArrowLeft') to = tabs[(i - 1 + tabs.length) % tabs.length];
    else if (e.key === 'Home') to = tabs[0];
    else if (e.key === 'End') to = tabs[tabs.length - 1];
    if (!to) return;
    e.preventDefault();
    activate(list, to, true);
  };
  list.addEventListener('click', onClick);
  list.addEventListener('keydown', onKey);
  bound.set(list, () => {
    list.removeEventListener('click', onClick);
    list.removeEventListener('keydown', onKey);
  });
}

export function destroy(list) {
  const off = bound.get(list);
  if (!off) return;
  off();
  bound.delete(list);
  for (const t of tabsOf(list)) {
    t.removeAttribute('tabindex');
    const p = panelOf(t);
    if (p) p.hidden = false;
  }
}
