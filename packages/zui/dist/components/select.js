// select: <span class="z-input z-select"><select data-z="select">…</select></span>
// Replaces the native popup (which CSS cannot theme) with a trigger and a listbox panel: the ARIA 1.2 select-only
// combobox. The native <select> stays in the DOM, hidden, and holds the value (forms submit as before).
// destroy() puts the native select back. Rebuild with destroy + init after changing its options.
import { nextId, fire, make, labelOf, flag, restore, mirror, place, onOutside, row, focusFirstInvalid } from './_listbox.js';

const bound = new WeakMap(); // select -> teardown function
const MIRRORED = ['aria-describedby', 'aria-invalid'];

export function init(sel) {
  if (sel.multiple || bound.has(sel)) return;
  const doc = sel.ownerDocument;
  const host = sel.parentNode;
  const id = nextId('z-select');
  const label = labelOf(sel);
  let items = []; // { opt, li }
  let active = -1;
  let isOpen = false;
  let typed = '';
  let typedAt = 0;
  let stopOutside = null;
  let flagged = false; // the browser reported the native select invalid (submit)

  const trigger = make(doc, 'button', 'z-select__trigger');
  trigger.setAttribute('type', 'button');
  trigger.setAttribute('role', 'combobox');
  trigger.setAttribute('aria-haspopup', 'listbox');
  trigger.setAttribute('aria-expanded', 'false');
  trigger.setAttribute('aria-controls', `${id}-list`);
  if (label) trigger.setAttribute('aria-labelledby', label.id);
  else if (sel.getAttribute('aria-label')) trigger.setAttribute('aria-label', sel.getAttribute('aria-label'));

  const panel = make(doc, 'div', 'z-panel z-select__panel');
  panel.hidden = true;
  const list = make(doc, 'ul', 'z-select__list');
  list.id = `${id}-list`;
  list.setAttribute('role', 'listbox');
  if (label) list.setAttribute('aria-labelledby', label.id);
  panel.append(list);

  for (const n of Array.from(sel.children)) {
    if (n.nodeType !== 1) continue;
    const group = n.matches('optgroup');
    if (group) {
      const g = make(doc, 'li', 'z-option-group', n.label);
      g.setAttribute('role', 'presentation');
      list.append(g);
    }
    for (const opt of group ? Array.from(n.children).filter((c) => c.nodeType === 1) : [n]) {
      const k = items.length;
      const li = row(doc, { id: `${id}-o${k}`, main: make(doc, 'span', 'z-option__main', opt.textContent), cls: group ? ' z-option--grouped' : '' });
      if (opt.disabled) li.setAttribute('aria-disabled', 'true');
      li.addEventListener('mousemove', () => { if (!opt.disabled && active !== k) setActive(k, false); });
      li.addEventListener('click', () => { if (!opt.disabled) choose(k); });
      list.append(li);
      items.push({ opt, li });
    }
  }

  const saved = { native: sel.getAttribute('data-z-native'), tabindex: sel.getAttribute('tabindex'), ariaHidden: sel.getAttribute('aria-hidden') };
  host.insertBefore(trigger, sel);
  host.insertBefore(panel, sel);
  sel.setAttribute('data-z-native', ''); // visually hidden by CSS but still in layout: a required select can then show its validation
  sel.setAttribute('tabindex', '-1');
  sel.setAttribute('aria-hidden', 'true');

  function current() {
    return sel.options[sel.selectedIndex];
  }

  function sync() {
    trigger.disabled = sel.disabled;
    mirror(sel, trigger, MIRRORED);
    if (flagged) trigger.setAttribute('aria-invalid', 'true');
    flag(trigger, 'aria-required', false);
    if (sel.hasAttribute('required')) trigger.setAttribute('aria-required', 'true');
  }

  function paint() {
    const o = current();
    trigger.textContent = o ? o.textContent : '';
    flag(trigger, 'data-placeholder', !o || o.value === '');
    for (const it of items) it.li.setAttribute('aria-selected', String(it.opt === o && o.value !== ''));
  }

  function setActive(i, scroll) {
    active = i;
    items.forEach((it, k) => flag(it.li, 'data-active', k === i));
    if (i >= 0) {
      trigger.setAttribute('aria-activedescendant', items[i].li.id);
      if (scroll) items[i].li.scrollIntoView({ block: 'nearest' });
    } else {
      trigger.removeAttribute('aria-activedescendant');
    }
  }

  function step(from, dir) {
    let k = from;
    for (let n = 0; n < items.length; n++) {
      k = (k + dir + items.length) % items.length;
      if (!items[k].opt.disabled) return k;
    }
    return from;
  }

  function open() {
    if (isOpen || trigger.disabled) return;
    place(panel, trigger);
    panel.hidden = false;
    isOpen = true;
    trigger.setAttribute('aria-expanded', 'true');
    stopOutside = onOutside(doc, host, close);
    const cur = items.findIndex((it) => it.opt === current() && it.opt.value !== '');
    setActive(cur >= 0 ? cur : step(-1, 1), true);
  }

  function close() {
    if (!isOpen) return;
    panel.hidden = true;
    isOpen = false;
    trigger.setAttribute('aria-expanded', 'false');
    stopOutside?.();
    stopOutside = null;
    setActive(-1, false);
  }

  function choose(i) {
    sel.selectedIndex = items[i].opt.index;
    paint();
    close();
    trigger.focus();
    fire(sel, 'input');
    fire(sel, 'change');
  }

  function onKeydown(e) {
    const k = e.key;
    if (k === 'ArrowDown') { e.preventDefault(); if (!isOpen) open(); else setActive(step(active, 1), true); }
    else if (k === 'ArrowUp') { e.preventDefault(); if (!isOpen) open(); else setActive(step(active, -1), true); }
    else if (k === 'Home' && isOpen) { e.preventDefault(); setActive(step(-1, 1), true); }
    else if (k === 'End' && isOpen) { e.preventDefault(); setActive(step(0, -1), true); }
    else if (k === 'Enter' || k === ' ') {
      e.preventDefault(); // handled here, so the button's own click does not reopen what was just closed
      if (!isOpen) open(); else if (active >= 0) choose(active);
    } else if (k === 'Escape' && isOpen) { e.preventDefault(); e.stopPropagation(); close(); trigger.focus(); }
    else if (k === 'Tab') close();
    else if (k.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      const now = Date.now();
      typed = (now - typedAt < 700 ? typed : '') + k.toLowerCase();
      typedAt = now;
      const hit = items.findIndex((it) => !it.opt.disabled && it.opt.textContent.toLowerCase().startsWith(typed));
      if (hit >= 0) { open(); setActive(hit, true); }
    }
  }

  const onClick = () => { if (isOpen) close(); else open(); };
  const onKeyup = (e) => { if (e.key === ' ') e.preventDefault(); };
  const onMousedown = (e) => e.preventDefault(); // keeps the focus on the trigger while clicking an option
  const onLabel = (e) => { e.preventDefault(); if (!trigger.disabled) trigger.focus(); }; // else the label would focus the hidden native select
  const onChange = () => { flagged = false; paint(); sync(); };
  const onInvalid = () => { flagged = true; sync(); focusFirstInvalid(sel.form, trigger); };
  const onReset = () => setTimeout(paint, 0);
  trigger.addEventListener('click', onClick);
  trigger.addEventListener('keydown', onKeydown);
  trigger.addEventListener('keyup', onKeyup);
  trigger.addEventListener('blur', close);
  panel.addEventListener('mousedown', onMousedown);
  sel.addEventListener('change', onChange);
  sel.addEventListener('invalid', onInvalid);
  label?.addEventListener('click', onLabel);
  sel.form?.addEventListener('reset', onReset);
  const observer = typeof MutationObserver === 'undefined' ? null : new MutationObserver(sync);
  observer?.observe(sel, { attributes: true, attributeFilter: ['disabled', 'required', ...MIRRORED] });

  sync();
  paint();

  bound.set(sel, () => {
    close();
    observer?.disconnect();
    trigger.removeEventListener('click', onClick);
    trigger.removeEventListener('keydown', onKeydown);
    trigger.removeEventListener('keyup', onKeyup);
    trigger.removeEventListener('blur', close);
    panel.removeEventListener('mousedown', onMousedown);
    sel.removeEventListener('change', onChange);
    sel.removeEventListener('invalid', onInvalid);
    label?.removeEventListener('click', onLabel);
    sel.form?.removeEventListener('reset', onReset);
    trigger.remove();
    panel.remove();
    restore(sel, 'data-z-native', saved.native);
    restore(sel, 'tabindex', saved.tabindex);
    restore(sel, 'aria-hidden', saved.ariaHidden);
  });
}

export function destroy(sel) {
  bound.get(sel)?.();
  bound.delete(sel);
}
