// Minimal DOM double for the node tests (no dependency): just what lib/dom.js touches.
class Node_ {
  constructor(nodeType) { this.nodeType = nodeType; this.childNodes = []; this.parentNode = null; }
  appendChild(c) { if (c.parentNode) c.parentNode.removeChild(c); c.parentNode = this; this.childNodes.push(c); return c; }
  removeChild(c) { this.childNodes = this.childNodes.filter((x) => x !== c); c.parentNode = null; return c; }
  replaceChildren(...nodes) { for (const c of [...this.childNodes]) this.removeChild(c); for (const n of nodes) if (n !== null && n !== undefined) this.appendChild(typeof n === "object" ? n : new Text_(n)); }
  get textContent() { return this.childNodes.map((c) => (c.nodeType === 3 ? c.data : c.textContent)).join(""); }
  set textContent(v) { this.replaceChildren(); this.appendChild(this.ownerDocument ? this.ownerDocument.createTextNode(String(v)) : { nodeType: 3, data: String(v), parentNode: null }); }
}
class Text_ extends Node_ { constructor(data) { super(3); this.data = String(data); } }
class Element_ extends Node_ {
  constructor(tag) {
    super(1);
    this.tagName = String(tag).toUpperCase();
    this.attributes = new Map();
    this.listeners = {};
    const props = new Map();
    this.style = { setProperty: (k, v) => props.set(k, v), props };
  }
  get children() { return this.childNodes.filter((c) => c.nodeType === 1); }
  setAttribute(k, v) { this.attributes.set(k, String(v)); }
  removeAttribute(k) { this.attributes.delete(k); }
  getAttribute(k) { return this.attributes.has(k) ? this.attributes.get(k) : null; }
  addEventListener(t, fn) { (this.listeners[t] ||= []).push(fn); }
  dispatch(t) { for (const fn of this.listeners[t] || []) fn({ type: t, target: this }); }
  contains(el) { if (el === this) return true; return this.childNodes.some((c) => c.contains && c.contains(el)); }
  focus() { if (this.ownerDocument) this.ownerDocument.activeElement = this; else if (globalThis.document) globalThis.document.activeElement = this; }
}

export function installFakeDom() {
  globalThis.document = {
    createElement: (t) => new Element_(t),
    createElementNS: (_ns, t) => new Element_(t),
    createTextNode: (d) => new Text_(d),
  };
}
