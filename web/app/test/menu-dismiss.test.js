// Shared dropdown dismiss: outside click, one-click switch, submenu tree, Escape, unmount, dialogs.
import { test } from "node:test";
import assert from "node:assert/strict";
import { bindDetailsMenu, bindMenu, installMenuDismiss, resetMenuDismiss } from "../lib/menu-dismiss.js";

class MiniNode {
  constructor(tag) {
    this.nodeType = 1;
    this.tagName = String(tag).toUpperCase();
    this.childNodes = [];
    this.parentNode = null;
    this.attributes = new Map();
    this.listeners = {};
    this.open = false;
    this.hidden = false;
    this.isConnected = false;
    this.className = "";
  }
  setAttribute(k, v) { this.attributes.set(k, String(v)); if (k === "class") this.className = String(v); if (k === "open") this.open = true; }
  getAttribute(k) { return this.attributes.has(k) ? this.attributes.get(k) : null; }
  appendChild(c) { if (c.parentNode) c.parentNode.removeChild(c); c.parentNode = this; this.childNodes.push(c); markConnected(c, this.isConnected); return c; }
  removeChild(c) { this.childNodes = this.childNodes.filter((x) => x !== c); c.parentNode = null; markConnected(c, false); return c; }
  contains(el) { if (el === this) return true; return this.childNodes.some((c) => c.contains && c.contains(el)); }
  addEventListener(t, fn) { (this.listeners[t] ||= []).push(fn); }
  removeEventListener(t, fn) { this.listeners[t] = (this.listeners[t] || []).filter((f) => f !== fn); }
  dispatch(t, extra = {}) { for (const fn of this.listeners[t] || []) fn({ type: t, target: this, ...extra }); }
  matches(sel) {
    if (sel === "details.app-menu") return this.tagName === "DETAILS" && (` ${this.className} `).includes(" app-menu ");
    if (sel === "dialog[open]") return this.tagName === "DIALOG" && this.open;
    return false;
  }
  querySelector(sel) {
    const walk = (n) => {
      for (const c of n.childNodes) {
        if (c.nodeType !== 1) continue;
        if (sel === "summary" && c.tagName === "SUMMARY") return c;
        if (sel === ".app-menu__list" && (` ${c.className} `).includes(" app-menu__list ")) return c;
        if (c.matches?.(sel)) return c;
        const hit = walk(c);
        if (hit) return hit;
      }
      return null;
    };
    return walk(this);
  }
  querySelectorAll(sel) {
    const out = [];
    const walk = (n) => {
      for (const c of n.childNodes) {
        if (c.nodeType !== 1) continue;
        if (c.matches?.(sel)) out.push(c);
        walk(c);
      }
    };
    walk(this);
    return out;
  }
  focus() { this.ownerDocument.activeElement = this; }
  closest(sel) {
    for (let n = this; n; n = n.parentNode) if (n.matches?.(sel) || (sel === "summary" && n.tagName === "SUMMARY") || (sel === "details.app-menu" && n.matches?.("details.app-menu"))) return n;
    return null;
  }
}

function markConnected(n, on) {
  n.isConnected = on;
  for (const c of n.childNodes || []) markConnected(c, on);
}

function makeDoc() {
  const listeners = {};
  const body = new MiniNode("body");
  const doc = {
    body,
    activeElement: null,
    listeners,
    createElement: (t) => { const n = new MiniNode(t); n.ownerDocument = doc; return n; },
    addEventListener(t, fn, opts) { (listeners[t] ||= []).push({ fn, opts }); },
    removeEventListener(t, fn) { listeners[t] = (listeners[t] || []).filter((x) => x.fn !== fn); },
    querySelector(sel) { return body.querySelector(sel) || (body.matches(sel) ? body : null); },
    querySelectorAll(sel) { return body.querySelectorAll(sel); },
  };
  body.ownerDocument = doc;
  body.isConnected = true;
  return doc;
}

function fire(doc, type, target, extra = {}) {
  const ev = { type, target, defaultPrevented: false, stopped: false, preventDefault() { this.defaultPrevented = true; }, stopPropagation() { this.stopped = true; }, ...extra };
  for (const { fn } of doc.listeners[type] || []) fn(ev);
  return ev;
}

function detailsMenu(doc, label) {
  const details = doc.createElement("details");
  details.className = "app-menu";
  details.setAttribute("class", "app-menu");
  const summary = doc.createElement("summary");
  summary.textContent = label;
  const list = doc.createElement("div");
  list.className = "app-menu__list";
  list.setAttribute("class", "app-menu__list");
  const item = doc.createElement("button");
  item.textContent = "opção";
  list.appendChild(item);
  details.appendChild(summary);
  details.appendChild(list);
  details.ownerDocument = doc;
  summary.ownerDocument = doc;
  list.ownerDocument = doc;
  item.ownerDocument = doc;
  return { details, summary, list, item };
}

function setup() {
  resetMenuDismiss();
  const doc = makeDoc();
  installMenuDismiss(doc);
  const outside = doc.createElement("button");
  outside.textContent = "fora";
  doc.body.appendChild(outside);
  return { doc, outside };
}

test("outside pointerdown closes an open details.app-menu", () => {
  const { doc, outside } = setup();
  const a = detailsMenu(doc, "Atribuir");
  doc.body.appendChild(a.details);
  bindDetailsMenu(a.details, doc);
  a.details.open = true;
  a.details.dispatch("toggle");
  fire(doc, "pointerdown", outside);
  assert.equal(a.details.open, false);
});

test("clicking another menu trigger closes the previous and does not swallow the event", () => {
  const { doc } = setup();
  const a = detailsMenu(doc, "Atribuir");
  const b = detailsMenu(doc, "Mais");
  doc.body.appendChild(a.details);
  doc.body.appendChild(b.details);
  bindDetailsMenu(a.details, doc);
  bindDetailsMenu(b.details, doc);
  a.details.open = true;
  a.details.dispatch("toggle");
  const ev = fire(doc, "pointerdown", b.summary);
  assert.equal(a.details.open, false);
  assert.equal(ev.defaultPrevented, false);
  assert.equal(ev.stopped, false);
  b.details.open = true;
  b.details.dispatch("toggle");
  assert.equal(b.details.open, true);
});

test("pointerdown inside the menu or on an option keeps the tree open until the action runs", () => {
  const { doc } = setup();
  const a = detailsMenu(doc, "Atribuir");
  doc.body.appendChild(a.details);
  bindDetailsMenu(a.details, doc);
  a.details.open = true;
  a.details.dispatch("toggle");
  let picked = false;
  a.item.addEventListener("click", () => { picked = true; a.details.open = false; });
  fire(doc, "pointerdown", a.item);
  assert.equal(a.details.open, true);
  a.item.dispatch("click");
  assert.equal(picked, true);
  assert.equal(a.details.open, false);
});

test("submenu of the same tree keeps the ancestor; click on the parent closes the child", () => {
  const { doc, outside } = setup();
  const a = detailsMenu(doc, "Mais");
  doc.body.appendChild(a.details);
  const parent = bindDetailsMenu(a.details, doc);
  a.details.open = true;
  a.details.dispatch("toggle");

  const panel = doc.createElement("div");
  panel.className = "app-run-popover";
  const field = doc.createElement("select");
  panel.appendChild(field);
  doc.body.appendChild(panel);
  let childClosed = 0;
  const child = bindMenu({
    root: panel, trigger: a.item, panels: [panel], parent, doc,
    close() { childClosed += 1; if (panel.parentNode) panel.parentNode.removeChild(panel); },
  });

  fire(doc, "pointerdown", field);
  assert.equal(a.details.open, true);
  assert.equal(childClosed, 0);

  fire(doc, "pointerdown", a.item);
  assert.equal(childClosed, 1);
  assert.equal(a.details.open, true);

  const panel2 = doc.createElement("div");
  doc.body.appendChild(panel2);
  bindMenu({
    root: panel2, trigger: a.item, panels: [panel2], parent, doc,
    close() { childClosed += 1; if (panel2.parentNode) panel2.parentNode.removeChild(panel2); },
  });
  fire(doc, "pointerdown", outside);
  assert.equal(a.details.open, false);
  assert.equal(childClosed, 2);
  child.unbind();
});

test("Escape closes the active level and returns focus to its trigger", () => {
  const { doc } = setup();
  const a = detailsMenu(doc, "Mais");
  doc.body.appendChild(a.details);
  const parent = bindDetailsMenu(a.details, doc);
  a.details.open = true;
  a.details.dispatch("toggle");
  a.item.focus();

  const panel = doc.createElement("div");
  const field = doc.createElement("select");
  panel.appendChild(field);
  doc.body.appendChild(panel);
  let childOpen = true;
  bindMenu({
    root: panel, trigger: a.item, panels: [panel], parent, doc,
    close() { childOpen = false; if (panel.parentNode) panel.parentNode.removeChild(panel); },
  });
  field.focus();

  fire(doc, "keydown", field, { key: "Escape" });
  assert.equal(childOpen, false);
  assert.equal(a.details.open, true);
  assert.equal(doc.activeElement, a.item);

  fire(doc, "keydown", a.item, { key: "Escape" });
  assert.equal(a.details.open, false);
  assert.equal(doc.activeElement, a.summary);
});

test("unmounting an open menu drops it and removes listeners when none remain", () => {
  const { doc, outside } = setup();
  const a = detailsMenu(doc, "Atribuir");
  doc.body.appendChild(a.details);
  const bound = bindDetailsMenu(a.details, doc);
  a.details.open = true;
  a.details.dispatch("toggle");
  assert.ok((doc.listeners.pointerdown || []).length > 0);
  doc.body.removeChild(a.details);
  bound.unbind();
  fire(doc, "pointerdown", outside);
  assert.equal((doc.listeners.pointerdown || []).length, 0);
  assert.equal((doc.listeners.keydown || []).length, 0);
});

test("open dialog keeps its own Escape and outside click; menus do not steal the event", () => {
  const { doc, outside } = setup();
  const a = detailsMenu(doc, "Atribuir");
  doc.body.appendChild(a.details);
  bindDetailsMenu(a.details, doc);
  a.details.open = true;
  a.details.dispatch("toggle");

  const dlg = doc.createElement("dialog");
  dlg.open = true;
  dlg.setAttribute("open", "");
  const ok = doc.createElement("button");
  dlg.appendChild(ok);
  doc.body.appendChild(dlg);

  const esc = fire(doc, "keydown", ok, { key: "Escape" });
  assert.equal(esc.defaultPrevented, false);
  assert.equal(a.details.open, true);
  fire(doc, "pointerdown", outside);
  assert.equal(dlg.open, true);
});
