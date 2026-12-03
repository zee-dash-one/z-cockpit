// DOM helper for the app. Everything that comes from the API goes through here and enters the page as a
// text node or an attribute value, never as markup: there is no innerHTML anywhere in web/app.
//
//   h("a", { class: "z-btn", href: "#/hoje", "aria-label": "x", dataset: { id: 3 }, onclick: fn }, "text", node, [more])
//
// Attributes: false/null/undefined skip the attribute, true writes it empty, `on*` must be a function (a string
// handler is ignored), `dataset` is an object of data-* values, `style` is an object of CSS custom properties/props.
// Children: strings and numbers become text nodes, nodes are appended, arrays are flattened, null/false are skipped.

const SVG_NS = "http://www.w3.org/2000/svg";
const BLOCKED_ATTRS = new Set(["innerhtml", "outerhtml", "srcdoc", "insertadjacenthtml"]);
const URL_ATTRS = new Set(["href", "src", "action", "formaction", "xlink:href"]);
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g;
// ANSI escape sequences (CSI ... letter) and the lone ESC byte.
// eslint-disable-next-line no-control-regex
const ANSI = /\u001b\[[0-9;?]*[ -\/]*[@-~]/g;

/** Makes text from the API safe to show: drops ANSI sequences and control characters (NUL included); keeps \n and \t. */
export function clean(value) {
  if (value === null || value === undefined) return "";
  return String(value).replace(ANSI, "").replace(CONTROL, "");
}

/** `u` when it is http(s), a relative path or a fragment; null otherwise (javascript:, data:, etc.). */
export function safeHref(u) {
  if (typeof u !== "string") return null;
  const stripped = u.replace(/[\u0000- \u007f]/g, "");
  if (stripped === "") return null;
  const scheme = /^([^/?#:]*):/.exec(stripped);
  if (scheme && !/^https?$/i.test(scheme[1])) return null;
  return u.trim();
}

function setAttr(el, name, value) {
  if (value === null || value === undefined || value === false) return;
  const lower = name.toLowerCase();
  if (BLOCKED_ATTRS.has(lower)) return;
  if (lower.startsWith("on")) {
    if (typeof value === "function") el.addEventListener(lower.slice(2), value);
    return;
  }
  if (name === "dataset") {
    for (const [k, v] of Object.entries(value)) if (v !== null && v !== undefined && v !== false) el.setAttribute(`data-${k}`, clean(v));
    return;
  }
  if (name === "style") {
    for (const [k, v] of Object.entries(value)) el.style.setProperty(k, clean(v));
    return;
  }
  if (URL_ATTRS.has(lower)) {
    const ok = safeHref(String(value));
    if (ok) el.setAttribute(name, ok);
    return;
  }
  el.setAttribute(name, value === true ? "" : clean(value));
}

function append(parent, child) {
  if (child === null || child === undefined || child === false || child === true) return;
  if (Array.isArray(child)) {
    for (const c of child) append(parent, c);
    return;
  }
  if (typeof child === "object" && typeof child.nodeType === "number") {
    parent.appendChild(child);
    return;
  }
  parent.appendChild(document.createTextNode(clean(child)));
}

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  if (attrs && typeof attrs === "object" && !Array.isArray(attrs) && typeof attrs.nodeType !== "number") {
    for (const [k, v] of Object.entries(attrs)) setAttr(el, k, v);
  } else if (attrs !== null && attrs !== undefined) {
    children.unshift(attrs);
  }
  for (const c of children) append(el, c);
  return el;
}

/** Inline SVG icon from path strings ("d" attributes), decorative. */
export function icon(...paths) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  for (const d of paths) {
    const p = document.createElementNS(SVG_NS, "path");
    p.setAttribute("d", d);
    svg.appendChild(p);
  }
  return svg;
}

/** Replaces the children of `el` with `nodes` (no markup parsing). */
export function mount(el, ...nodes) {
  el.replaceChildren();
  for (const n of nodes) append(el, n);
  return el;
}
