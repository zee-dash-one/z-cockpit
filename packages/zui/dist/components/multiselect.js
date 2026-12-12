// multiselect: <span class="z-input z-multiselect"><select multiple data-z="multiselect">…</select></span>
// Replaces the native <select multiple> (which ignores the theme) with an inline listbox: the ARIA multiselectable
// listbox with aria-activedescendant. The native select stays in the DOM, hidden, and holds the selection.
// Keys: ArrowUp/ArrowDown, Home, End move; Space or Enter toggles. destroy() puts the native select back.
import { nextId, fire, make, labelOf, flag, restore, mirror, row, focusFirstInvalid } from './_listbox.js';

const bound = new WeakMap(); // select -> teardown function
const MIRRORED = ['aria-describedby', 'aria-invalid'];

export function init(sel) {
  if (!sel.multiple || bound.has(sel)) return;
  const doc = sel.ownerDocument;
  const host = sel.parentNode;
  const id = nextId('z-multiselect');
  const label = labelOf(sel);
  const opts = Array.from(sel.options);
  let active = 0;
  let focused = false;
  let flagged = false; // the browser reported the native select invalid (submit)

  const list = make(doc, 'div', 'z-multiselect__list');
  list.setAttribute('role', 'listbox');
  list.setAttribute('aria-multiselectable', 'true');
  list.tabIndex = 0;
  if (label) list.setAttribute('aria-labelledby', label.id);
  else if (sel.getAttribute('aria-label') || sel.getAttribute('title')) list.setAttribute('aria-label', sel.getAttribute('aria-label') || sel.getAttribute('title'));
  list.style.setProperty('--z-rows', parseInt(sel.getAttribute('size'), 10) || 4);

  const rows = opts.map((opt, i) => {
    const li = row(doc, { id: `${id}-o${i}`, main: make(doc, 'span', 'z-option__main', opt.textContent), cls: ' z-option--check' });
    li.setAttribute('aria-selected', String(opt.selected));
    if (opt.disabled) li.setAttribute('aria-disabled', 'true');
    li.addEventListener('click', () => { list.focus(); setActive(i, false); toggle(i); });
    list.append(li);
    return li;
  });

  const saved = { native: sel.getAttribute('data-z-native'), tabindex: sel.getAttribute('tabindex'), ariaHidden: sel.getAttribute('aria-hidden') };
  host.insertBefore(list, sel);
  sel.setAttribute('data-z-native', ''); // visually hidden by CSS but still in layout: a required select can then show its validation
  sel.setAttribute('tabindex', '-1');
  sel.setAttribute('aria-hidden', 'true');

  /** The next enabled row from `from` in direction dir, stopping at the ends (no wrap, as the native list). */
  function next(from, dir) {
    for (let k = from + dir; k >= 0 && k < rows.length; k += dir) if (!opts[k].disabled) return k;
    return from;
  }

  function setActive(i, scroll) {
    active = i;
    rows.forEach((r, k) => flag(r, 'data-active', focused && k === i));
    if (rows[i]) list.setAttribute('aria-activedescendant', rows[i].id);
    if (scroll && rows[i]) rows[i].scrollIntoView({ block: 'nearest' });
  }

  function toggle(i) {
    if (!rows[i] || opts[i].disabled) return;
    const on = rows[i].getAttribute('aria-selected') !== 'true';
    rows[i].setAttribute('aria-selected', String(on));
    opts[i].selected = on;
    fire(sel, 'input');
    fire(sel, 'change');
  }

  function paint() {
    rows.forEach((r, i) => r.setAttribute('aria-selected', String(opts[i].selected)));
  }

  function sync() {
    const off = sel.disabled;
    flag(list, 'aria-disabled', false);
    if (off) list.setAttribute('aria-disabled', 'true');
    list.tabIndex = off ? -1 : 0;
    mirror(sel, list, MIRRORED);
    if (flagged) list.setAttribute('aria-invalid', 'true');
  }

  function onKeydown(e) {
    const k = e.key;
    if (k === 'ArrowDown') { e.preventDefault(); setActive(next(active, 1), true); }
    else if (k === 'ArrowUp') { e.preventDefault(); setActive(next(active, -1), true); }
    else if (k === 'Home') { e.preventDefault(); setActive(next(-1, 1), true); }
    else if (k === 'End') { e.preventDefault(); setActive(next(rows.length, -1), true); }
    else if (k === ' ' || k === 'Enter') { e.preventDefault(); toggle(active); }
  }

  const onFocus = () => { focused = true; setActive(active, false); };
  const onBlur = () => { focused = false; setActive(active, false); };
  const onLabel = (e) => { e.preventDefault(); if (!sel.disabled) list.focus(); }; // else the label would focus the hidden native select
  const onChange = () => { flagged = false; paint(); sync(); };
  const onInvalid = () => { flagged = true; sync(); focusFirstInvalid(sel.form, list); };
  const onReset = () => setTimeout(paint, 0);
  list.addEventListener('keydown', onKeydown);
  list.addEventListener('focus', onFocus);
  list.addEventListener('blur', onBlur);
  sel.addEventListener('change', onChange);
  sel.addEventListener('invalid', onInvalid);
  label?.addEventListener('click', onLabel);
  sel.form?.addEventListener('reset', onReset);
  const observer = typeof MutationObserver === 'undefined' ? null : new MutationObserver(sync);
  observer?.observe(sel, { attributes: true, attributeFilter: ['disabled', ...MIRRORED] });

  const first = opts.findIndex((o) => o.selected && !o.disabled);
  active = first >= 0 ? first : Math.max(0, next(-1, 1));
  if (rows[active]) list.setAttribute('aria-activedescendant', rows[active].id);
  sync();

  bound.set(sel, () => {
    observer?.disconnect();
    list.removeEventListener('keydown', onKeydown);
    list.removeEventListener('focus', onFocus);
    list.removeEventListener('blur', onBlur);
    sel.removeEventListener('change', onChange);
    sel.removeEventListener('invalid', onInvalid);
    label?.removeEventListener('click', onLabel);
    sel.form?.removeEventListener('reset', onReset);
    list.remove();
    restore(sel, 'data-z-native', saved.native);
    restore(sel, 'tabindex', saved.tabindex);
    restore(sel, 'aria-hidden', saved.ariaHidden);
  });
}

export function destroy(sel) {
  bound.get(sel)?.();
  bound.delete(sel);
}
