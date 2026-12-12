// Minimal fake DOM for module tests. Supports: tag/#id/.class/[attr]/[attr=value] simple selectors
// (compound, comma lists, descendant " " and child ">" combinators), querySelectorAll, matches, closest,
// dataset, get/set/removeAttribute, addEventListener/removeEventListener/dispatchEvent (with bubbling).
// Task 4 added: a shared fake document (createElement, activeElement, defaultView), focus()/blur() with focus and blur
// events, id/className/hidden/disabled/tabIndex/value/textContent accessors, insertBefore/appendChild/remove, <select> and
// <datalist> options (selectedIndex, option.selected/index/value), labels, input.list, style.setProperty,
// getBoundingClientRect and scrollIntoView stubs, and dispatchEvent of real Event instances.
// Task 8: a real Event/CustomEvent keeps its detail.
// Task 13: querySelectorAll returns a NodeList-like (no map/filter/indexOf...); internal helpers use _all (array).
// Task 6: append() takes several nodes; document.createElementNS (SVG elements are ordinary nodes with a namespaceURI).
// Each task extends it as needed.

function parseSimple(sel) {
  const out = { tag: null, id: null, classes: [], attrs: [] };
  const re = /^([a-z][\w-]*|\*)|#([\w-]+)|\.([\w-]+)|\[([\w-]+)(?:=("?)([^\]"]*)\5)?\]/gi;
  let rest = sel;
  for (let m = re.exec(sel); m; m = re.exec(sel)) {
    if (m[1]) out.tag = m[1].toLowerCase();
    else if (m[2]) out.id = m[2];
    else if (m[3]) out.classes.push(m[3]);
    else out.attrs.push([m[4], m[6]]);
    rest = rest.replace(m[0], '');
  }
  return out;
}

function matchSimple(node, sel) {
  const p = parseSimple(sel);
  if (p.tag && p.tag !== '*' && node.tagName !== p.tag) return false;
  if (p.id && node.getAttribute('id') !== p.id) return false;
  const cls = String(node.getAttribute('class') ?? '').split(/\s+/);
  if (!p.classes.every((c) => cls.includes(c))) return false;
  return p.attrs.every(([k, v]) => (v === undefined ? node.hasAttribute(k) : node.getAttribute(k) === v));
}

function matchComplex(node, sel) {
  const tokens = sel.trim().replace(/\s*>\s*/g, ' > ').split(/\s+/);
  const test = (n, i) => {
    if (!n || n.nodeType !== 1) return false;
    const last = tokens[i];
    if (!matchSimple(n, last)) return false;
    if (i === 0) return true;
    const prev = tokens[i - 1];
    if (prev === '>') return test(n.parent, i - 2);
    for (let a = n.parent; a; a = a.parent) if (test(a, i - 1)) return true;
    return false;
  };
  return test(node, tokens.length - 1);
}

/** NodeList-like: length, item(), forEach, entries/keys/values, iterator and index access. No other array methods, like a real NodeList. */
class NodeList {
  constructor(items) {
    items.forEach((n, i) => { this[i] = n; });
    Object.defineProperty(this, '_items', { value: items });
  }
  get length() {
    return this._items.length;
  }
  item(i) {
    return this._items[i] ?? null;
  }
  forEach(fn, thisArg) {
    this._items.forEach((n, i) => fn.call(thisArg, n, i, this));
  }
  entries() {
    return this._items.entries();
  }
  keys() {
    return this._items.keys();
  }
  values() {
    return this._items.values();
  }
  [Symbol.iterator]() {
    return this._items.values();
  }
}

let doc = null; // the shared document, created below (nodes made before it exists get ownerDocument null)

class Node {
  constructor(tagName, attrs = {}, children = []) {
    this.nodeType = 1;
    this.tagName = tagName;
    this.attrs = new Map();
    this.children = [];
    this.parent = null;
    this.listeners = new Map();
    this.dataset = {};
    this.ownerDocument = doc;
    this._value = '';
    this._selected = false;
    for (const [k, v] of Object.entries(attrs)) this.setAttribute(k, v);
    for (const c of children) this.append(c);
  }
  append(...kids) {
    // like the real DOM, takes several nodes or strings; appendChild (below) is the single-node form that returns the node
    let child = null;
    for (child of kids) {
      if (typeof child === 'string') child = Object.assign(new Node('#text'), { nodeType: 3, text: child });
      child.remove();
      child.parent = this;
      this.children.push(child);
    }
    return child;
  }
  appendChild(child) {
    return this.append(child);
  }
  insertBefore(child, ref) {
    if (!ref) return this.append(child);
    child.remove();
    child.parent = this;
    this.children.splice(this.children.indexOf(ref), 0, child);
    return child;
  }
  remove() {
    if (!this.parent) return;
    this.parent.children.splice(this.parent.children.indexOf(this), 1);
    this.parent = null;
  }
  get parentNode() {
    return this.parent;
  }
  contains(node) {
    for (let n = node; n; n = n.parent) if (n === this) return true;
    return false;
  }
  get id() {
    return this.getAttribute('id') ?? '';
  }
  set id(v) {
    this.setAttribute('id', v);
  }
  get className() {
    return this.getAttribute('class') ?? '';
  }
  set className(v) {
    this.setAttribute('class', v);
  }
  get hidden() {
    return this.hasAttribute('hidden');
  }
  set hidden(v) {
    if (v) this.setAttribute('hidden', ''); else this.removeAttribute('hidden');
  }
  get disabled() {
    return this.hasAttribute('disabled');
  }
  set disabled(v) {
    if (v) this.setAttribute('disabled', ''); else this.removeAttribute('disabled');
  }
  get multiple() {
    return this.hasAttribute('multiple');
  }
  get tabIndex() {
    return this.hasAttribute('tabindex') ? Number(this.getAttribute('tabindex')) : -1;
  }
  set tabIndex(v) {
    this.setAttribute('tabindex', v);
  }
  get style() {
    return (this._style ??= { props: {}, setProperty(k, v) { this.props[k] = String(v); }, removeProperty(k) { delete this.props[k]; } });
  }
  get textContent() {
    return this.nodeType === 3 ? this.text : this.children.map((c) => c.textContent).join('');
  }
  set textContent(v) {
    for (const c of this.children) c.parent = null;
    this.children = [];
    if (v !== '' && v != null) this.append(String(v));
  }
  getBoundingClientRect() {
    return this._rect ?? { top: 100, bottom: 136, left: 0, right: 200, width: 200, height: 36 };
  }
  scrollIntoView() {
    this.scrolled = true;
  }
  /** Moves document.activeElement here; fires blur (previous) then focus, neither bubbles. */
  focus() {
    if (this.disabled || doc.activeElement === this) return;
    const prev = doc.activeElement;
    doc.activeElement = this;
    prev?.dispatchEvent({ type: 'blur', bubbles: false, relatedTarget: this });
    this.dispatchEvent({ type: 'focus', bubbles: false });
  }
  blur() {
    if (doc.activeElement !== this) return;
    doc.activeElement = null;
    this.dispatchEvent({ type: 'blur', bubbles: false });
  }
  getRootNode() {
    return this.top();
  }
  top() {
    let n = this;
    while (n.parent) n = n.parent;
    return n;
  }
  get labels() {
    return this.id ? this.top()._all('label').filter((l) => l.getAttribute('for') === this.id) : [];
  }
  get list() {
    const id = this.getAttribute('list');
    return id ? this.top().querySelector(`#${id}`) : null;
  }
  get form() {
    return null;
  }
  // <select> and <datalist>
  get options() {
    return this._all('option');
  }
  get selectedIndex() {
    const opts = this.options;
    const i = opts.findIndex((o) => o._selected);
    return i >= 0 ? i : this.multiple ? -1 : opts.length ? 0 : -1;
  }
  set selectedIndex(i) {
    this.options.forEach((o, k) => { o._selected = k === i; });
  }
  // <option>
  get index() {
    const owner = this.closest('select, datalist');
    return owner ? owner.options.indexOf(this) : 0;
  }
  get selected() {
    const sel = this.closest('select');
    if (sel && !sel.multiple) return sel.selectedIndex === this.index;
    return this._selected;
  }
  set selected(v) {
    const sel = this.closest('select');
    if (v && sel && !sel.multiple) sel.selectedIndex = this.index;
    else this._selected = !!v;
  }
  get label() {
    return this.getAttribute('label') ?? this.textContent;
  }
  get value() {
    if (this.tagName === 'select') return this.options[this.selectedIndex]?.value ?? '';
    if (this.tagName === 'option') return this.getAttribute('value') ?? this.textContent;
    return this._value;
  }
  set value(v) {
    if (this.tagName === 'select') this.selectedIndex = this.options.findIndex((o) => o.value === v);
    else this._value = String(v);
  }
  hasAttribute(name) {
    return this.attrs.has(name);
  }
  getAttribute(name) {
    return this.attrs.has(name) ? this.attrs.get(name) : null;
  }
  setAttribute(name, value) {
    this.attrs.set(name, String(value));
    if (name === 'selected') this._selected = true;
    if (name.startsWith('data-')) this.dataset[name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = String(value);
  }
  removeAttribute(name) {
    this.attrs.delete(name);
    if (name === 'selected') this._selected = false;
    if (name.startsWith('data-')) delete this.dataset[name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())];
  }
  matches(sel) {
    return sel.split(',').some((s) => matchComplex(this, s));
  }
  closest(sel) {
    for (let n = this; n && n.nodeType === 1; n = n.parent) if (n.matches(sel)) return n;
    return null;
  }
  querySelectorAll(sel) {
    return new NodeList(this._all(sel));
  }
  _all(sel) {
    const out = [];
    const walk = (n) => {
      for (const c of n.children) {
        if (c.nodeType !== 1) continue;
        if (c.matches(sel)) out.push(c);
        walk(c);
      }
    };
    walk(this);
    return out;
  }
  querySelector(sel) {
    return this._all(sel)[0] ?? null;
  }
  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, new Set());
    this.listeners.get(type).add(fn);
  }
  removeEventListener(type, fn) {
    this.listeners.get(type)?.delete(fn);
  }
  /** Dispatches { type, ... } (or a real Event) at this node and bubbles to the root unless stopPropagation() is called. */
  dispatchEvent(event) {
    const plain = typeof Event !== 'undefined' && event instanceof Event ? { type: event.type, bubbles: event.bubbles, detail: event.detail } : event;
    const e = { bubbles: true, defaultPrevented: false, ...plain, target: plain.target ?? this };
    e.preventDefault = () => { e.defaultPrevented = true; };
    e.stopPropagation = () => { e.stopped = true; };
    for (let n = this; n && !e.stopped; n = e.bubbles ? n.parent : null) {
      e.currentTarget = n;
      for (const fn of [...(n.listeners.get(e.type) ?? [])]) fn(e);
    }
    return !e.defaultPrevented;
  }
}

doc = new Node('#document');
doc.nodeType = 9;
doc.ownerDocument = null;
doc.activeElement = null;
doc.defaultView = { innerHeight: 800 };
doc.createElement = (tag) => el(tag);
// Task 6: SVG elements. The fake keeps no namespace logic: a node is a node, and setAttribute works on all of them.
doc.createElementNS = (ns, tag) => Object.assign(el(tag), { namespaceURI: ns });
doc.createTextNode = (text) => Object.assign(new Node('#text'), { nodeType: 3, text: String(text) });

/** The shared fake document: activeElement, createElement, defaultView.innerHeight. Detached nodes belong to it. */
export const document = doc;

/** el('button', { 'data-z': 'x', type: 'button' }, [children or strings]) */
export function el(tag, attrs = {}, children = []) {
  return new Node(tag.toLowerCase(), attrs, children);
}

/** A root container (like a document fragment host) holding the given children. */
export function root(children = []) {
  return new Node('root', {}, children);
}
