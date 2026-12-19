// Shared dismiss for Cockpit dropdown trees: details.app-menu, portaled panels and nested submenus.
// pointerdown outside closes the tree; a click on another trigger is not swallowed; Escape closes the active level.

const DETAILS = "details.app-menu";

let currentDoc = null;
let pointerFn = null;
let keyFn = null;
let observer = null;
const records = new Set();
const detailsBound = new WeakMap();

const eventNode = (e) => {
  const t = e && e.target;
  if (!t) return null;
  return t.nodeType === 3 ? t.parentNode : t;
};

const contains = (root, node) => !!(root && node && (root === node || (typeof root.contains === "function" && root.contains(node))));

function dialogOpen(doc) {
  if (!doc || typeof doc.querySelector !== "function") return false;
  return !!doc.querySelector("dialog[open]");
}

function recordOwns(rec, node) {
  if (contains(rec.root, node)) return true;
  for (const panel of rec.panels) if (contains(panel, node)) return true;
  return false;
}

function recordContains(rec, node) {
  if (recordOwns(rec, node)) return true;
  if (!contains(rec.trigger, node)) return false;
  // A submenu trigger lives in the parent menu: that click belongs to the parent, not to the child.
  if (rec.parent && recordOwns(rec.parent, node)) return false;
  return true;
}

function treeContains(rec, node) {
  if (recordContains(rec, node)) return true;
  for (const child of rec.children) if (child.isOpen() && treeContains(child, node)) return true;
  return false;
}

function prune() {
  for (const rec of [...records]) {
    if (!rec.root) continue;
    if (rec.root.isConnected) rec.wasConnected = true;
    else if (rec.wasConnected) rec.unbind();
  }
}

function openRecords() {
  return [...records].filter((rec) => rec.isOpen());
}

function deepestAt(node) {
  let found = null;
  const walk = (rec) => {
    if (!rec.isOpen() || !treeContains(rec, node)) return;
    found = rec;
    for (const child of rec.children) walk(child);
  };
  for (const rec of openRecords()) if (!rec.parent) walk(rec);
  for (const rec of openRecords()) walk(rec);
  return found;
}

function closeTree(rec, restoreFocus) {
  for (const child of [...rec.children]) if (child.isOpen()) closeTree(child, false);
  rec.close(restoreFocus);
}

function onPointerDown(e) {
  prune();
  const node = eventNode(e);
  if (!node) return;
  for (const rec of openRecords()) {
    if (!rec.isOpen()) continue;
    if (treeContains(rec, node)) {
      for (const child of [...rec.children]) {
        if (child.isOpen() && !treeContains(child, node)) closeTree(child, false);
      }
      continue;
    }
    if (rec.parent && rec.parent.isOpen() && treeContains(rec.parent, node)) continue;
    closeTree(rec, false);
  }
}

function onKeyDown(e) {
  if (!e || e.key !== "Escape") return;
  if (dialogOpen(currentDoc)) return;
  prune();
  const open = openRecords();
  if (!open.length) return;
  const node = eventNode(e) || (currentDoc && currentDoc.activeElement);
  const active = (node && deepestAt(node)) || open.find((rec) => ![...rec.children].some((c) => c.isOpen())) || open[open.length - 1];
  if (!active) return;
  e.preventDefault?.();
  active.close(true);
}

function syncListeners() {
  const doc = currentDoc;
  if (!doc || typeof doc.addEventListener !== "function") return;
  const need = records.size > 0;
  if (need && !pointerFn) {
    pointerFn = onPointerDown;
    keyFn = onKeyDown;
    doc.addEventListener("pointerdown", pointerFn, true);
    doc.addEventListener("keydown", keyFn, true);
    if (!observer && typeof MutationObserver !== "undefined" && (doc.body || doc.documentElement)) {
      observer = new MutationObserver(() => prune());
      observer.observe(doc.body || doc.documentElement, { childList: true, subtree: true });
    }
  } else if (!need && pointerFn) {
    doc.removeEventListener("pointerdown", pointerFn, true);
    doc.removeEventListener("keydown", keyFn, true);
    pointerFn = null;
    keyFn = null;
    if (observer) { observer.disconnect(); observer = null; }
  }
}

function attach(rec) {
  records.add(rec);
  if (rec.parent) rec.parent.children.add(rec);
  syncListeners();
  return rec;
}

export function installMenuDismiss(doc = globalThis.document) {
  if (!doc) return;
  if (currentDoc && currentDoc !== doc) resetMenuDismiss();
  currentDoc = doc;
}

export function resetMenuDismiss() {
  for (const rec of [...records]) rec.unbind();
  if (currentDoc && pointerFn) {
    currentDoc.removeEventListener?.("pointerdown", pointerFn, true);
    currentDoc.removeEventListener?.("keydown", keyFn, true);
  }
  pointerFn = null;
  keyFn = null;
  if (observer) { observer.disconnect(); observer = null; }
  records.clear();
  currentDoc = null;
}

export function bindMenu({ root, trigger = null, panels = [], parent = null, close, isOpen, doc = globalThis.document } = {}) {
  installMenuDismiss(doc);
  let open = true;
  const rec = {
    root,
    trigger,
    panels: panels.filter(Boolean),
    parent: parent && records.has(parent) ? parent : parent,
    children: new Set(),
    isOpen: () => (typeof isOpen === "function" ? isOpen() : open),
    close(restoreFocus) {
      if (!rec.isOpen() && !open) return;
      open = false;
      if (typeof close === "function") close();
      if (restoreFocus) rec.trigger?.focus?.();
    },
    unbind() {
      if (!records.has(rec)) return;
      for (const child of [...rec.children]) child.unbind();
      records.delete(rec);
      if (rec.parent) rec.parent.children.delete(rec);
      rec.children.clear();
      syncListeners();
    },
  };
  rec.unbind = rec.unbind.bind(rec);
  return attach(rec);
}

export function bindDetailsMenu(details, doc = globalThis.document) {
  if (!details) return { unbind() {} };
  const existing = detailsBound.get(details);
  if (existing && records.has(existing)) return existing;
  installMenuDismiss(doc);
  const trigger = typeof details.querySelector === "function" ? details.querySelector("summary") : null;
  const list = typeof details.querySelector === "function" ? details.querySelector(".app-menu__list") : null;
  const rec = bindMenu({
    root: details,
    trigger,
    panels: list ? [list] : [],
    doc,
    isOpen: () => !!details.open,
    close() { details.open = false; },
  });
  const onToggle = () => {
    if (!details.open) {
      for (const child of [...rec.children]) if (child.isOpen()) closeTree(child, false);
    }
  };
  details.addEventListener?.("toggle", onToggle);
  const baseUnbind = rec.unbind;
  rec.unbind = () => {
    details.removeEventListener?.("toggle", onToggle);
    detailsBound.delete(details);
    baseUnbind();
  };
  detailsBound.set(details, rec);
  return rec;
}

export function menuDetailsOf(node) {
  if (!node) return null;
  if (typeof node.closest === "function") return node.closest(DETAILS);
  for (let n = node; n; n = n.parentNode) {
    if (n.matches?.(DETAILS) || (n.tagName === "DETAILS" && (` ${n.className || n.getAttribute?.("class") || ""} `).includes(" app-menu "))) return n;
  }
  return null;
}
