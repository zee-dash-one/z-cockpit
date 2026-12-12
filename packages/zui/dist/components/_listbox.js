// Helpers shared by select.js, combobox.js and multiselect.js. Not a data-z module: the leading underscore keeps it
// out of the valid data-z names, so the registry never tries to load it by name.
let seq = 0;

/** A page-unique id: prefix-1, prefix-2… (the only module state; ids must not repeat across instances). */
export function nextId(prefix) {
  return `${prefix}-${++seq}`;
}

/** Lowercase without accents, for matching ("Brasília" -> "brasilia"). */
export function norm(text) {
  return String(text).normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
}

/** Dispatches a bubbling event, as the native control would. */
export function fire(el, type) {
  el.dispatchEvent(new Event(type, { bubbles: true }));
}

/** Creates an element with a class and optional text. */
export function make(doc, tag, cls, text) {
  const n = doc.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

/** The control's <label>, given an id so the built trigger can use aria-labelledby (the native control is hidden). */
export function labelOf(control) {
  const label = control.labels?.[0] ?? null;
  if (label && !label.id) label.id = nextId('z-label');
  return label;
}

/** Sets or clears a boolean attribute (state lives in attributes, never in classes). */
export function flag(el, name, on) {
  if (on) el.setAttribute(name, ''); else el.removeAttribute(name);
}

/** Puts back an attribute saved with getAttribute (null means it was absent). */
export function restore(el, name, previous) {
  if (previous == null) el.removeAttribute(name); else el.setAttribute(name, previous);
}

/** Copies attributes that describe the control (hint, invalid, required) from the native element onto the built one. */
export function mirror(from, to, names) {
  for (const name of names) {
    const value = from.getAttribute(name);
    if (value == null) to.removeAttribute(name); else to.setAttribute(name, value);
  }
}

/** Opens upward (data-placement="up") when the anchor has little room below and more above. */
export function place(panel, anchor) {
  const view = anchor.ownerDocument.defaultView;
  const r = anchor.getBoundingClientRect();
  const below = view.innerHeight - r.bottom;
  panel.setAttribute('data-placement', below < 300 && r.top > below ? 'up' : 'down');
}

/** Calls close() on a mousedown outside host while a popup is open. Returns the function that stops listening. */
export function onOutside(doc, host, close) {
  const handler = (e) => { if (!host.contains(e.target)) close(); };
  doc.addEventListener('mousedown', handler);
  return () => doc.removeEventListener('mousedown', handler);
}

/** One z-option row: role=option, a main text node (or element) and optional meta text. */
export function row(doc, { id, main, meta, cls = '' }) {
  const li = make(doc, 'li', `z-option${cls}`);
  li.id = id;
  li.setAttribute('role', 'option');
  li.setAttribute('aria-selected', 'false');
  li.append(main);
  if (meta) li.append(make(doc, 'span', 'z-option__meta', meta));
  return li;
}

const claimed = new WeakSet(); // forms whose first invalid control has already taken the focus in this submit

/** After a failed submit every invalid control fires `invalid`; the first one in the form gets the focus (the browser would
 *  focus the native, invisible select right after the events, so focus the built control now and once more after them). */
export function focusFirstInvalid(form, target) {
  if (form && claimed.has(form)) return;
  target.focus();
  if (form) claimed.add(form);
  setTimeout(() => {
    target.focus();
    if (form) claimed.delete(form);
  }, 0);
}
