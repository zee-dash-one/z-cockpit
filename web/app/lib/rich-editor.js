// The rendered ("Prévia") side of the document editor: the text drawn as formatted blocks that can be typed into, with the
// same Markdown text underneath. The Markdown string stays the only source of truth: every edit is written back through
// rich-md.js, untouched blocks byte for byte. Blocks that cannot round-trip (tables, code, images) are shown but not editable.
// No innerHTML: the page is built with h() and the DOM; pasted and dropped content enters as plain text only.
import { h } from "./dom.js";
import { renderBlocks } from "./md.js";
import { serializeRoot, serializeBlock, serializeInline, paragraphLines, canEdit, shape, markerFix } from "./rich-md.js";

const OPTS = { headingOffset: 0, rawLinks: true };
const KEEP_HINT = "Este bloco só se edita na aba Markdown";
const tagOf = (n) => String(n.tagName || "").toUpperCase();

function renderOne(src) {
  const r = renderBlocks(src, OPTS);
  return !r.tooBig && r.blocks.length === 1 ? r.blocks[0].node : null;
}

/**
 * createRichEditor({ onChange(body), label, placeholder }) -> { node, load(body) -> { ok, reason }, getBody(), focus(), command(name), ok }
 * commands: h1 h2 h3 p ul ol quote (block, on the blocks the selection touches) and bold italic code (inline, on the selection).
 */
export function createRichEditor({ onChange = () => {}, label = "Texto", placeholder = "Escreva aqui" } = {}) {
  let meta = { lead: "", trailing: "\n" };
  let loading = false;
  let ok = true;
  const host = h("div", { class: "z-docedit__rich app-md", contenteditable: "true", role: "textbox", "aria-multiline": "true", "aria-label": label, "data-placeholder": placeholder, spellcheck: "true" });

  const emit = () => { if (!loading) onChange(serializeRoot(host, meta)); };

  function finish(el, src, sep) {
    el.setAttribute("data-src", src);
    el.setAttribute("data-sep", sep);
    if (canEdit(src, el, renderOne)) el.setAttribute("data-sig", shape(el));
    else { el.setAttribute("data-keep", ""); el.setAttribute("data-z-keep", ""); el.setAttribute("contenteditable", "false"); el.setAttribute("title", KEEP_HINT); }
    return el;
  }

  function load(body) {
    loading = true;
    const r = renderBlocks(body, OPTS);
    if (r.tooBig) { host.replaceChildren(); loading = false; ok = false; return { ok: false, reason: "grande demais" }; }
    ok = true;
    const { lines, blocks } = r;
    const first = blocks[0];
    meta = { lead: first ? lines.slice(0, first.start).map((l) => `${l}\n`).join("") : "", trailing: "\n" };
    const els = blocks.map((b, i) => {
      const src = lines.slice(b.start, b.end).join("\n");
      const next = blocks[i + 1];
      const sep = next ? `\n${lines.slice(b.end, next.start).join("\n")}${next.start > b.end ? "\n" : ""}` : "\n\n";
      if (!next) meta.trailing = b.end >= lines.length ? "" : `\n${lines.slice(b.end).join("\n")}`;
      return finish(b.node, src, sep);
    });
    host.replaceChildren(...(els.length ? els : [h("p", null, h("br"))]));
    loading = false;
    return { ok: true };
  }

  // ---- selection helpers
  const sel = () => (typeof getSelection === "function" ? getSelection() : null);
  const topOf = (n) => { let x = n; while (x && x.parentNode !== host) x = x.parentNode; return x && x !== host ? x : null; };
  function touchedBlocks() {
    const s = sel();
    if (!s || !s.rangeCount) return [];
    const r = s.getRangeAt(0);
    const a = topOf(r.startContainer);
    const b = topOf(r.endContainer);
    if (!a || !b) return [];
    const out = [];
    for (let n = a; n; n = n.nextSibling) { out.push(n); if (n === b) break; }
    return out;
  }
  function caretEnd(el) {
    const s = sel();
    if (!s || !el) return;
    const r = document.createRange();
    r.selectNodeContents(el);
    r.collapse(false);
    s.removeAllRanges();
    s.addRange(r);
  }

  // ---- block commands: rewrite the block's Markdown and draw it again
  const inlineOf = (el) => serializeInline(el).replace(/\s+/g, " ").trim();
  function itemsOf(el) {
    const tag = tagOf(el);
    if (tag === "UL" || tag === "OL") return Array.from(el.querySelectorAll("li")).map((li) => inlineOf({ nodeType: 1, tagName: "LI", childNodes: Array.from(li.childNodes).filter((c) => !(c.nodeType === 1 && /^(UL|OL)$/.test(tagOf(c)))) })).filter(Boolean);
    if (tag === "BLOCKQUOTE") { const t = serializeBlock(el).split("\n").map((l) => l.replace(/^> ?/, "")).filter((l) => l.trim()); return t.length ? t : []; }
    if (tag === "P" || tag === "DIV") return paragraphLines(el).split("\n").filter(Boolean); // one item per line
    const t = inlineOf(el);
    return t ? [t] : [];
  }
  const SRC = {
    h1: (it) => `# ${it.join(" ")}`, h2: (it) => `## ${it.join(" ")}`, h3: (it) => `### ${it.join(" ")}`,
    p: (it) => it.map(markerFix).join("\n\n"), ul: (it) => it.map((t) => `- ${t}`).join("\n"),
    ol: (it) => it.map((t, i) => `${i + 1}. ${t}`).join("\n"), quote: (it) => it.map((t) => `> ${markerFix(t)}`).join("\n>\n"),
  };
  const SAME = { h1: "H1", h2: "H2", h3: "H3", ul: "UL", ol: "OL", quote: "BLOCKQUOTE" };
  function blockCommand(name) {
    if (!ok) return;
    const els = touchedBlocks().filter((e) => e.nodeType === 1 && e.getAttribute("data-keep") === null);
    if (!els.length) return;
    let last = null;
    for (const el of els) {
      const items = itemsOf(el);
      if (!items.length) continue;
      const kind = SAME[name] && tagOf(el) === SAME[name] ? "p" : name; // the same command again turns it back into text
      const src = SRC[kind](items);
      const r = renderBlocks(src, OPTS);
      if (r.tooBig || !r.blocks.length) continue;
      const fresh = r.blocks.map((b, i) => finish(b.node, r.lines.slice(b.start, b.end).join("\n"), i < r.blocks.length - 1 ? "\n\n" : el.getAttribute("data-sep") || "\n\n"));
      for (const f of fresh) host.insertBefore(f, el);
      host.removeChild(el);
      last = fresh[fresh.length - 1];
    }
    if (last) { caretEnd(last); emit(); }
  }

  function inlineCommand(name) {
    if (!ok) return;
    const s = sel();
    if (!s || !s.rangeCount) return;
    const r = s.getRangeAt(0);
    if (!host.contains(r.commonAncestorContainer) || topOf(r.startContainer) !== topOf(r.endContainer)) return;
    if (name === "code") {
      let anc = r.commonAncestorContainer;
      while (anc && anc !== host && tagOf(anc) !== "CODE") anc = anc.parentNode;
      if (anc && anc !== host) { anc.replaceWith(...Array.from(anc.childNodes)); emit(); return; } // already code: back to text
      if (r.collapsed) return;
      const code = document.createElement("code");
      code.appendChild(r.extractContents());
      r.insertNode(code);
      emit();
      return;
    }
    document.execCommand(name === "bold" ? "bold" : "italic", false);
    emit();
  }

  function command(name) {
    if (name === "bold" || name === "italic" || name === "code") inlineCommand(name); else blockCommand(name);
    if (host.focus) host.focus();
  }

  // ---- events
  host.addEventListener("input", emit);
  host.addEventListener("compositionend", emit);
  host.addEventListener("focus", () => { try { document.execCommand("defaultParagraphSeparator", false, "p"); } catch (_) { /* old engines */ } });
  host.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.shiftKey) { e.preventDefault(); document.execCommand("insertLineBreak"); } });
  host.addEventListener("paste", (e) => {
    e.preventDefault();
    const t = (e.clipboardData && e.clipboardData.getData("text/plain")) || "";
    if (t) document.execCommand("insertText", false, t);
  });
  host.addEventListener("drop", (e) => e.preventDefault());
  host.addEventListener("click", (e) => { if (e.target && tagOf(e.target) === "A") e.preventDefault(); });

  return { node: host, load, getBody: () => serializeRoot(host, meta), focus: () => host.focus && host.focus(), command, get ok() { return ok; } };
}
