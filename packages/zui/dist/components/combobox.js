// combobox: <span class="z-input z-combobox"><input data-z="combobox" list="id"></span><datalist id="id"><option value data-meta>
// Replaces the native datalist popup (which CSS cannot theme) with a themed panel: the ARIA 1.2 combobox with a list
// and autocomplete. The input keeps the typed text; free text stays valid. destroy() brings the datalist back.
import { nextId, norm, fire, make, labelOf, flag, restore, place, onOutside, row } from './_listbox.js';

const bound = new WeakMap(); // input -> teardown function
const SAVED = ['list', 'role', 'aria-autocomplete', 'aria-expanded', 'aria-controls', 'aria-activedescendant', 'autocomplete'];

/** The part of value that the normalized prefix q covers, measured in the original characters. */
function prefixLength(value, q) {
  let seen = 0;
  let end = 0;
  for (const ch of value) {
    seen += norm(ch).length;
    end += ch.length;
    if (seen >= q.length) break;
  }
  return end;
}

export function init(input) {
  if (bound.has(input)) return;
  const doc = input.ownerDocument;
  const host = input.parentNode;
  const id = nextId('z-combobox');
  const dl = input.list;
  const data = Array.from(dl ? dl.options : [], (o) => ({ value: o.value, meta: o.getAttribute('data-meta') || '' }));
  const label = labelOf(input);
  let items = [];
  let active = -1;
  let isOpen = false;
  let stopOutside = null;
  let picking = false;

  const saved = Object.fromEntries(SAVED.map((n) => [n, input.getAttribute(n)]));
  input.removeAttribute('list');
  input.setAttribute('role', 'combobox');
  input.setAttribute('aria-autocomplete', 'list');
  input.setAttribute('aria-expanded', 'false');
  input.setAttribute('aria-controls', `${id}-list`);
  input.setAttribute('autocomplete', 'off');

  const toggle = make(doc, 'button', 'z-combobox__toggle');
  toggle.setAttribute('type', 'button');
  toggle.tabIndex = -1;
  toggle.setAttribute('aria-label', 'Mostrar opções');

  const panel = make(doc, 'div', 'z-panel z-combobox__panel');
  panel.hidden = true;
  const list = make(doc, 'ul', 'z-combobox__list');
  list.id = `${id}-list`;
  list.setAttribute('role', 'listbox');
  if (label) list.setAttribute('aria-labelledby', label.id);
  else list.setAttribute('aria-label', 'Opções');
  const empty = make(doc, 'p', 'z-combobox__empty');
  empty.hidden = true;
  panel.append(list);
  panel.append(empty);
  const status = make(doc, 'div', 'z-combobox__status');
  status.setAttribute('role', 'status');

  host.append(toggle);
  host.append(panel);
  host.append(status);

  function setActive(i, scroll) {
    active = i;
    items.forEach((it, k) => flag(it.li, 'data-active', k === i));
    if (i >= 0) {
      input.setAttribute('aria-activedescendant', items[i].li.id);
      if (scroll) items[i].li.scrollIntoView({ block: 'nearest' });
    } else {
      input.removeAttribute('aria-activedescendant');
    }
  }

  function render(showAll) {
    const raw = input.value;
    const exact = data.some((d) => d.value === raw);
    const q = showAll || exact ? '' : norm(raw.trim());
    const hits = data.filter((d) => norm(d.value).startsWith(q));
    list.textContent = '';
    items = hits.map((d, i) => {
      const main = make(doc, 'span', 'z-option__main');
      if (q) {
        const at = prefixLength(d.value, q);
        main.append(make(doc, 'mark', null, d.value.slice(0, at)));
        main.append(d.value.slice(at));
      } else {
        main.textContent = d.value;
      }
      const li = row(doc, { id: `${id}-o${i}`, main, meta: d.meta, cls: ' z-option--enter' });
      li.style.setProperty('--i', Math.min(i, 8));
      if (d.value === raw) li.setAttribute('aria-selected', 'true');
      li.addEventListener('mousemove', () => { if (active !== i) setActive(i, false); });
      li.addEventListener('click', () => pick(i));
      list.append(li);
      return { value: d.value, li };
    });
    list.hidden = !items.length;
    empty.hidden = items.length > 0;
    if (!items.length) empty.textContent = `Nenhuma sugestão para “${raw.trim()}”. Feche com Esc para manter o texto digitado.`;
    status.textContent = items.length ? `${items.length} ${items.length === 1 ? 'sugestão' : 'sugestões'}` : 'nenhuma sugestão';
    const chosen = items.findIndex((it) => it.li.getAttribute('aria-selected') === 'true');
    setActive(chosen >= 0 ? chosen : q && items.length ? 0 : -1, true);
  }

  function open(showAll) {
    if (input.disabled || input.readOnly) return;
    render(showAll);
    place(panel, input);
    panel.hidden = false;
    if (!isOpen) stopOutside = onOutside(doc, host, close);
    isOpen = true;
    input.setAttribute('aria-expanded', 'true');
  }

  function close() {
    if (!isOpen) return;
    panel.hidden = true;
    isOpen = false;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
    stopOutside?.();
    stopOutside = null;
  }

  function pick(i) {
    if (!items[i]) return;
    input.value = items[i].value;
    close();
    picking = true;
    fire(input, 'input');
    picking = false;
    fire(input, 'change');
  }

  function move(step) {
    if (!items.length) return;
    setActive(active < 0 ? (step > 0 ? 0 : items.length - 1) : (active + step + items.length) % items.length, true);
  }

  function onKeydown(e) {
    const k = e.key;
    if (k === 'ArrowDown') { e.preventDefault(); if (!isOpen) open(true); else move(1); }
    else if (k === 'ArrowUp') { e.preventDefault(); if (!isOpen) open(true); else move(-1); }
    else if (k === 'Enter' && isOpen && active >= 0) { e.preventDefault(); pick(active); }
    else if (k === 'Escape' && isOpen) { e.preventDefault(); e.stopPropagation(); close(); }
    else if (k === 'Tab') close();
  }

  const onInput = () => { if (!picking) open(false); }; // picking: our own input event must not reopen the panel
  const onClick = () => { if (!isOpen) open(true); };
  const onToggleDown = (e) => e.preventDefault();
  const onToggle = () => { input.focus(); if (isOpen) close(); else open(true); };
  input.addEventListener('input', onInput);
  input.addEventListener('click', onClick);
  input.addEventListener('keydown', onKeydown);
  input.addEventListener('blur', close);
  panel.addEventListener('mousedown', onToggleDown);
  toggle.addEventListener('mousedown', onToggleDown);
  toggle.addEventListener('click', onToggle);

  bound.set(input, () => {
    close();
    input.removeEventListener('input', onInput);
    input.removeEventListener('click', onClick);
    input.removeEventListener('keydown', onKeydown);
    input.removeEventListener('blur', close);
    toggle.remove();
    panel.remove();
    status.remove();
    for (const n of SAVED) restore(input, n, saved[n]);
  });
}

export function destroy(input) {
  bound.get(input)?.();
  bound.delete(input);
}
