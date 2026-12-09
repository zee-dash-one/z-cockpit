// Markdown <-> the editable rendered view. Pure over a node-like interface (nodeType, tagName, childNodes, data/textContent,
// getAttribute), so it runs on the fake DOM of the tests and on the real one.
//
// Fidelity rule: a block that was not touched is written back byte for byte (its source is kept next to it). Only a block the
// person edited is serialized from the DOM, and only blocks that survive a render -> serialize -> render round trip unchanged
// are editable at all; the rest (tables, code blocks, images, odd syntax) stay in the Markdown tab.

const BLOCK_TAGS = new Set(["H1", "H2", "H3", "H4", "H5", "H6", "P", "DIV", "UL", "OL", "LI", "BLOCKQUOTE", "PRE", "TABLE", "HR"]);
const tagOf = (n) => String(n.tagName || n.nodeName || "").toUpperCase();
const isEl = (n) => n && n.nodeType === 1;
const attr = (n, k) => (typeof n.getAttribute === "function" ? n.getAttribute(k) : null);
const kids = (n) => Array.from(n.childNodes || []);

/** Escapes what would turn plain typed text into Markdown syntax. */
export function escapeText(t) {
  return String(t)
    .replace(/ /g, " ")
    .replace(/\n+/g, " ")
    .replace(/\\(?=[\\`*_{}[\]()#+\-.!|>~<])/g, "\\\\")
    .replace(/[*`]/g, "\\$&")
    .replace(/(^|[^\p{L}\p{N}])_|_(?=$|[^\p{L}\p{N}])/gu, (m) => m.replace("_", "\\_"))
    .replace(/\]\(/g, "]\\(");
}

function codeSpan(text) {
  const t = String(text).replace(/\n/g, " ");
  const runs = t.match(/`+/g) || [];
  const n = runs.length ? Math.max(...runs.map((r) => r.length)) + 1 : 1;
  const fence = "`".repeat(n);
  return /^`|`$/.test(t) ? `${fence} ${t} ${fence}` : `${fence}${t}${fence}`;
}

function wrap(mark, inner) {
  const m = /^(\s*)([\s\S]*?)(\s*)$/.exec(inner);
  return m[2] ? `${m[1]}${mark}${m[2]}${mark}${m[3]}` : inner;
}

/** Inline content of a node as Markdown. */
export function serializeInline(node) {
  let out = "";
  for (const c of kids(node)) {
    if (c.nodeType === 3) { out += escapeText(c.data); continue; }
    if (!isEl(c)) continue;
    const tag = tagOf(c);
    if (tag === "BR") { out += "\n"; continue; } // a line break inside a paragraph; headings and list items flatten it
    if (tag === "UL" || tag === "OL") continue; // nested lists are written by the list
    const inner = serializeInline(c);
    if (tag === "B" || tag === "STRONG") out += wrap("**", inner);
    else if (tag === "I" || tag === "EM") out += wrap("*", inner);
    else if (tag === "CODE") out += c.textContent ? codeSpan(c.textContent) : "";
    else if (tag === "A") {
      const dest = attr(c, "data-dest") ?? attr(c, "href") ?? "";
      out += dest && inner.trim() ? `[${inner}](${/[\s()]/.test(dest) ? `<${dest}>` : dest})` : inner;
    } else out += BLOCK_TAGS.has(tag) ? `${inner} ` : inner;
  }
  return out;
}

export const markerFix = (s) => s
  .replace(/^(#{1,6})(?=\s)/, "\\$1")
  .replace(/^([-+])(?=\s)/, "\\$1")
  .replace(/^(\d+)([.)])(?=\s)/, "$1\\$2")
  .replace(/^>/, "\\>")
  .replace(/^([-_*]{3,})\s*$/, "\\$1");

function listLines(list, indent) {
  const ordered = tagOf(list) === "OL";
  const pad = " ".repeat(indent);
  const out = [];
  let n = 0;
  for (const li of kids(list)) {
    if (!isEl(li) || tagOf(li) !== "LI") continue;
    const text = serializeInline(li).replace(/\s+/g, " ").trim(); // a line break inside an item becomes a space
    const nested = kids(li).filter((c) => isEl(c) && (tagOf(c) === "UL" || tagOf(c) === "OL"));
    if (!text && !nested.length) continue;
    n += 1;
    const mark = ordered ? `${n}.` : "-";
    out.push(`${pad}${mark} ${text}`.replace(/\s+$/, ""));
    for (const sub of nested) out.push(...listLines(sub, indent + (ordered ? 3 : 2)));
  }
  return out;
}

/** The lines of a paragraph: each line trimmed and, when it starts like a list or heading, escaped so it stays text. */
export function paragraphLines(el) {
  return serializeInline(el).split("\n").map((l) => l.replace(/[ \t]+/g, " ").trim()).filter(Boolean).map(markerFix).join("\n");
}

/** A block element as Markdown ("" when it holds nothing). */
export function serializeBlock(el) {
  const tag = tagOf(el);
  const h = /^H([1-6])$/.exec(tag);
  if (h) { const t = serializeInline(el).replace(/\s+/g, " ").trim(); return t ? `${"#".repeat(Number(h[1]))} ${t}` : ""; }
  if (tag === "UL" || tag === "OL") return listLines(el, 0).join("\n");
  if (tag === "HR") return "---";
  if (tag === "PRE") {
    const t = el.textContent.replace(/\n$/, "");
    const runs = t.match(/`{3,}/g) || [];
    const f = "`".repeat(Math.max(3, ...runs.map((r) => r.length + 1)));
    return `${f}\n${t}\n${f}`;
  }
  const nested = kids(el).some((c) => isEl(c) && BLOCK_TAGS.has(tagOf(c)));
  if (tag === "BLOCKQUOTE") {
    const inner = nested ? serializeChildren(el) : paragraphLines(el);
    return inner ? inner.split("\n").map((l) => (l ? `> ${l}` : ">")).join("\n") : "";
  }
  if (nested) return serializeChildren(el);
  return paragraphLines(el);
}

/** The children of a container as blocks separated by a blank line. Loose text and inline runs become paragraphs. */
function serializeChildren(el) {
  const parts = [];
  let run = [];
  const flush = () => {
    if (!run.length) return;
    const holder = { nodeType: 1, tagName: "P", childNodes: run };
    const t = paragraphLines(holder);
    if (t) parts.push(t);
    run = [];
  };
  for (const c of kids(el)) {
    if (isEl(c) && BLOCK_TAGS.has(tagOf(c))) { flush(); const t = serializeBlock(c); if (t) parts.push(t); } else run.push(c);
  }
  flush();
  return parts.join("\n\n");
}

/** Structural signature of a node: what a render looks like, independent of the DOM implementation. */
export function shape(n) {
  if (n.nodeType === 3) return JSON.stringify(n.data);
  if (!isEl(n)) return "";
  return `<${tagOf(n)}${attr(n, "data-dest") ? ` @${attr(n, "data-dest")}` : ""}>${kids(n).map(shape).join("")}</>`;
}

const EDITABLE = new Set(["H1", "H2", "H3", "H4", "H5", "H6", "P", "UL", "OL", "BLOCKQUOTE"]);
export const hasImage = (src) => /!\[[^\]]*\]\(/.test(src);
export const isEditableTag = (tag) => EDITABLE.has(tag);

/**
 * Whether a block can be edited in the rendered view: a kind we know, no image syntax, and a round trip that renders the same.
 * `render(src)` -> the one top-level node of that source (or null); injected so this stays free of the DOM implementation.
 */
export function canEdit(src, node, render) {
  if (!isEditableTag(tagOf(node)) || hasImage(src)) return false;
  const back = serializeBlock(node);
  if (!back) return false;
  const again = render(back);
  return !!again && shape(again) === shape(node);
}

/**
 * Whole document from the editable root. Blocks carry data-src (their source), data-sep (the text after them), data-keep and
 * data-sig (their shape when rendered); `meta` = { lead, trailing }. A block whose shape did not change is written as it was.
 */
export function serializeRoot(root, meta = { lead: "", trailing: "\n" }) {
  const parts = [];
  for (const c of kids(root)) {
    const keep = isEl(c) && attr(c, "data-keep") !== null;
    const src = isEl(c) ? attr(c, "data-src") : null;
    let text;
    if (src !== null && (keep || attr(c, "data-sig") === shape(c))) text = src;
    else if (isEl(c)) text = serializeBlock(c);
    else if (c.nodeType === 3) text = markerFix(escapeText(c.data).trim());
    else text = "";
    if (!text) continue;
    parts.push({ text, sep: isEl(c) && attr(c, "data-sep") !== null ? attr(c, "data-sep") : "\n\n" });
  }
  if (!parts.length) return "";
  let out = meta.lead || "";
  parts.forEach((p, i) => { out += p.text + (i < parts.length - 1 ? p.sep : ""); });
  return out + (meta.trailing ?? "\n");
}

/** Splits a file into its front matter (kept byte for byte) and body. No front matter -> head "". */
export function splitHead(text) {
  const t = String(text ?? "");
  if (!/^---\r?\n/.test(t)) return { head: "", body: t };
  const lines = t.split("\n");
  for (let i = 1; i < lines.length; i += 1) {
    if (lines[i].replace(/\r$/, "") === "---") {
      const head = `${lines.slice(0, i + 1).join("\n")}\n`;
      return { head: t.startsWith(head) ? head : "", body: t.slice(head.length) };
    }
  }
  return { head: "", body: t };
}
