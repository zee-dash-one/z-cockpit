// Minimal, safe Markdown renderer for the Conhecimento reader. Text in -> DOM nodes out, built only with h():
// the source never becomes markup (no innerHTML, raw HTML in the source is shown as text, images are not loaded).
// Links go through `opts.link(href)`, which decides what a href is (see kn-data.js); without it every link is dropped to text.
//
//   renderMarkdown(text, { link: (href) => ({ href, external }) | null, headingOffset: 1 }) -> Node (div.app-md)
//
// Supported: headings, paragraphs, bullet/numbered lists (nested by indent), fenced code, blockquotes, tables, rules,
// and inline code, **bold**, *italic*, [links](url). Limits keep a hostile document from freezing the tab.
import { h } from "./dom.js";

export const LIMITS = { chars: 300_000, lines: 6000, tableRows: 200, tableCols: 12, cellChars: 2000, depth: 6, inlineDepth: 5 };

const FENCE = /^ {0,3}(`{3,}|~{3,})\s*([^`\s]*)[^`]*$/;
const HEADING = /^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$/;
const HR = /^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$/;
const ITEM = /^( *)([-*+]|\d{1,9}[.)])[ \t]+(.*)$/;
const QUOTE = /^ {0,3}>[ \t]?(.*)$/;
const TABLE_SEP = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;

const hasPipe = (s) => s.includes("|");

/** Splits a table row on unescaped pipes. */
export function splitRow(line) {
  let s = line.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
  return s.split(/(?<!\\)\|/).map((c) => c.replace(/\\\|/g, "|").trim());
}

const alignOf = (cell) => {
  const t = cell.trim();
  if (t.startsWith(":") && t.endsWith(":")) return "center";
  if (t.endsWith(":")) return "right";
  return null;
};

// ---------------------------------------------------------------- inline

function findClose(text, from, token) {
  let i = from;
  while (i < text.length) {
    if (text[i] === "\\") { i += 2; continue; }
    if (text[i] === "`") { const e = text.indexOf("`", i + 1); if (e === -1) return -1; i = e + 1; continue; }
    if (text.startsWith(token, i)) return i;
    i += 1;
  }
  return -1;
}

/** `(url "title")` starting at the "(": returns { url, end } (end = index after ")") or null. Balanced parens, no raw spaces in the url. */
function parseDest(text, open) {
  let i = open + 1;
  let depth = 1;
  let url = "";
  while (i < text.length) {
    const c = text[i];
    if (c === "\\" && i + 1 < text.length) { url += text[i + 1]; i += 2; continue; }
    if (c === "(") depth += 1;
    if (c === ")") { depth -= 1; if (depth === 0) return { url, end: i + 1 }; }
    if (/\s/.test(c)) {
      // optional "title" after the url
      const close = text.indexOf(")", i);
      const rest = close === -1 ? "" : text.slice(i, close).trim();
      if (close !== -1 && (rest === "" || /^(".*"|'.*')$/.test(rest))) return { url, end: close + 1 };
      return null;
    }
    url += c;
    i += 1;
  }
  return null;
}

function findBracketEnd(text, open) {
  let depth = 0;
  for (let i = open; i < text.length; i += 1) {
    const c = text[i];
    if (c === "\\") { i += 1; continue; }
    if (c === "`") { const e = text.indexOf("`", i + 1); if (e === -1) return -1; i = e; continue; }
    if (c === "[") depth += 1;
    if (c === "]") { depth -= 1; if (depth === 0) return i; }
  }
  return -1;
}

/** Inline Markdown -> array of nodes/strings. */
export function inline(text, opts = {}, depth = 0) {
  const out = [];
  let buf = "";
  const flush = () => { if (buf) { out.push(buf); buf = ""; } };
  const s = String(text);
  let i = 0;
  while (i < s.length) {
    const c = s[i];
    if (c === "\\" && i + 1 < s.length && /[\\`*_{}[\]()#+\-.!|>~<]/.test(s[i + 1])) { buf += s[i + 1]; i += 2; continue; }
    if (c === "`") {
      let n = 1;
      while (s[i + n] === "`") n += 1;
      const run = "`".repeat(n);
      const end = s.indexOf(run, i + n);
      if (end !== -1) { flush(); out.push(h("code", null, s.slice(i + n, end).replace(/^ (.*) $/, "$1"))); i = end + n; continue; }
      buf += run; i += n; continue;
    }
    if (c === "!" && s[i + 1] === "[") {
      const close = findBracketEnd(s, i + 1);
      if (close !== -1 && s[close + 1] === "(") {
        const dest = parseDest(s, close + 1);
        if (dest) { buf += `[imagem: ${s.slice(i + 2, close) || "sem texto"}]`; i = dest.end; continue; }
      }
      buf += c; i += 1; continue;
    }
    if (c === "[") {
      const close = findBracketEnd(s, i);
      if (close !== -1 && s[close + 1] === "(") {
        const dest = parseDest(s, close + 1);
        if (dest) {
          flush();
          const label = s.slice(i + 1, close);
          const kids = depth < LIMITS.inlineDepth ? inline(label, opts, depth + 1) : [label];
          const res = typeof opts.link === "function" ? opts.link(dest.url) : null;
          if (opts.rawLinks) {
            out.push(h("a", { class: "app-md__int", "data-dest": dest.url }, kids)); // editing view: keeps the destination as typed, no navigation
          } else if (res && res.href) {
            const attrs = { href: res.href, class: res.external ? "app-md__ext" : "app-md__int" };
            if (res.external) { attrs.target = "_blank"; attrs.rel = "noopener noreferrer nofollow"; }
            out.push(h("a", attrs, kids));
          } else {
            out.push(h("span", { class: "app-md__nolink", title: "link não permitido ou fora da documentação" }, kids));
          }
          i = dest.end; continue;
        }
      }
      buf += c; i += 1; continue;
    }
    if ((c === "*" || c === "_") && depth < LIMITS.inlineDepth) {
      const dbl = s[i + 1] === c;
      const token = dbl ? c + c : c;
      const start = i + token.length;
      const prev = s[i - 1];
      const wordy = c === "_" && prev && /[\p{L}\p{N}]/u.test(prev); // snake_case stays text
      const end = !wordy && s[start] && !/\s/.test(s[start]) ? findClose(s, start, token) : -1;
      if (end > start && !/\s/.test(s[end - 1])) {
        flush();
        out.push(h(dbl ? "strong" : "em", null, inline(s.slice(start, end), opts, depth + 1)));
        i = end + token.length; continue;
      }
    }
    if (c === "\n" && opts.rawLinks) { flush(); out.push(h("br")); i += 1; continue; }
    buf += c; i += 1;
  }
  flush();
  return out;
}

// ---------------------------------------------------------------- blocks

function parseList(lines, start, opts, depth) {
  const first = ITEM.exec(lines[start]);
  const baseIndent = first[1].length;
  const ordered = /\d/.test(first[2][0]);
  const list = h(ordered ? "ol" : "ul", { class: "app-md__list" });
  let i = start;
  while (i < lines.length) {
    const m = ITEM.exec(lines[i]);
    if (!m || m[1].length < baseIndent || (m[1].length === baseIndent && /\d/.test(m[2][0]) !== ordered)) break;
    if (m[1].length > baseIndent) break; // deeper items are consumed by their parent below
    const textLines = [m[3]];
    const nested = [];
    i += 1;
    while (i < lines.length) {
      const ln = lines[i];
      if (ln.trim() === "") break;
      const nm = ITEM.exec(ln);
      if (nm && nm[1].length > baseIndent) { nested.push(ln); i += 1; continue; }
      if (nm) break;
      if (nested.length === 0 && /^\s+\S/.test(ln)) { textLines.push(ln.trim()); i += 1; continue; }
      break;
    }
    const li = h("li", null, inline(textLines.join(" "), opts));
    if (nested.length && depth < LIMITS.depth) li.appendChild(parseList(nested, 0, opts, depth + 1).node);
    list.appendChild(li);
  }
  return { node: list, next: i };
}

function parseTable(lines, start, opts, note) {
  const head = splitRow(lines[start]).slice(0, LIMITS.tableCols);
  const aligns = splitRow(lines[start + 1]).slice(0, LIMITS.tableCols).map(alignOf);
  const cell = (tag, text, idx) => {
    const t = text.length > LIMITS.cellChars ? `${text.slice(0, LIMITS.cellChars)}…` : text;
    return h(tag, { scope: tag === "th" ? "col" : null, style: aligns[idx] ? { "text-align": aligns[idx] } : null }, inline(t, opts));
  };
  const tbody = h("tbody");
  let i = start + 2;
  let rows = 0;
  let omitted = 0;
  while (i < lines.length && lines[i].trim() !== "" && hasPipe(lines[i])) {
    if (rows < LIMITS.tableRows) {
      const cells = splitRow(lines[i]).slice(0, LIMITS.tableCols);
      tbody.appendChild(h("tr", null, head.map((_, c) => cell("td", cells[c] || "", c))));
      rows += 1;
    } else {
      omitted += 1;
    }
    i += 1;
  }
  if (omitted) note.push(`tabela cortada: ${omitted} linhas omitidas`);
  const table = h("table", { class: "app-md__table" }, h("thead", null, h("tr", null, head.map((t, c) => cell("th", t, c)))), tbody);
  const wrap = h("div", { class: "app-md__scroll", tabindex: "0", role: "region", "aria-label": "Tabela (role para ver tudo)" }, table);
  return { node: omitted ? h("div", null, wrap, h("p", { class: "app-sub" }, `… ${omitted} linhas omitidas (limite de ${LIMITS.tableRows}).`)) : wrap, next: i };
}

function blocks(lines, opts, depth, note) {
  const out = [];
  let i = 0;
  const offset = Number.isInteger(opts.headingOffset) ? opts.headingOffset : 1;
  const spans = depth === 0 && Array.isArray(opts.spans) ? opts.spans : null;
  let open = null; // top-level block being collected: { start, node }
  const closeSpan = () => { if (open) { spans.push({ start: open.start, end: i, node: out[out.length - 1] }); open = null; } };
  while (i < lines.length) {
    if (spans) closeSpan();
    const line = lines[i];
    if (line.trim() === "") { i += 1; continue; }
    if (spans) open = { start: i };
    const fence = FENCE.exec(line);
    if (fence) {
      const mark = fence[1];
      const body = [];
      i += 1;
      const closer = new RegExp(`^ {0,3}\\${mark[0]}{${mark.length},}\\s*$`);
      while (i < lines.length && !closer.test(lines[i])) { body.push(lines[i]); i += 1; }
      i += 1; // closing fence (or end of input)
      out.push(h("pre", { class: "app-md__pre", tabindex: "0" }, h("code", { "data-lang": fence[2] ? fence[2].slice(0, 20) : null }, body.join("\n"))));
      continue;
    }
    const hd = HEADING.exec(line);
    if (hd) {
      const level = Math.min(6, hd[1].length + offset);
      out.push(h(`h${level}`, { class: "app-md__h" }, inline(hd[2], opts)));
      i += 1; continue;
    }
    if (HR.test(line)) { out.push(h("hr")); i += 1; continue; }
    if (QUOTE.test(line)) {
      const inner = [];
      while (i < lines.length && QUOTE.test(lines[i])) { inner.push(QUOTE.exec(lines[i])[1]); i += 1; }
      out.push(h("blockquote", { class: "app-md__quote" }, depth < LIMITS.depth ? blocks(inner, opts, depth + 1, note) : inner.join(" ")));
      continue;
    }
    if (ITEM.test(line)) {
      const { node, next } = parseList(lines, i, opts, depth);
      out.push(node); i = next; continue;
    }
    if (hasPipe(line) && i + 1 < lines.length && hasPipe(lines[i + 1]) && TABLE_SEP.test(lines[i + 1]) && splitRow(line).length > 0) {
      const { node, next } = parseTable(lines, i, opts, note);
      out.push(node); i = next; continue;
    }
    // paragraph: until blank line or the start of another block
    const para = [line.trim()];
    i += 1;
    while (i < lines.length && lines[i].trim() !== "" && !FENCE.test(lines[i]) && !HEADING.test(lines[i]) && !HR.test(lines[i]) && !QUOTE.test(lines[i]) && !ITEM.test(lines[i])
      && !(hasPipe(lines[i]) && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1]))) { para.push(lines[i].trim()); i += 1; }
    out.push(h("p", null, inline(para.join(opts.rawLinks ? "\n" : " "), opts))); // editing view keeps the line breaks the person typed
  }
  if (spans) closeSpan();
  return out;
}

/** Renders Markdown text to a <div class="app-md">. Never throws on odd input. */
export function renderMarkdown(text, opts = {}) {
  const note = [];
  let src = typeof text === "string" ? text : "";
  if (src.length > LIMITS.chars) { src = src.slice(0, LIMITS.chars); note.push(`conteúdo cortado em ${LIMITS.chars} caracteres`); }
  let lines = src.replace(/\r\n?/g, "\n").replace(/\t/g, "    ").split("\n");
  if (lines.length > LIMITS.lines) { lines = lines.slice(0, LIMITS.lines); note.push(`conteúdo cortado em ${LIMITS.lines} linhas`); }
  const root = h("div", { class: "app-md" }, blocks(lines, opts, 0, note));
  for (const n of note) root.appendChild(h("p", { class: "app-sub", role: "note" }, `… ${n}.`));
  return root;
}

/**
 * The top-level blocks of a text with the lines each one came from, for the editable view: the rendered node of a block and
 * its exact source, so untouched blocks can be written back byte for byte. Options: headingOffset (0 keeps # as h1) and rawLinks.
 * -> { tooBig, lines, blocks: [{ start, end, node }] } (lines are the original ones; end is exclusive).
 */
export function renderBlocks(text, opts = {}) {
  const src = String(text ?? "").replace(/\r\n?/g, "\n");
  const lines = src.split("\n");
  if (src.length > LIMITS.chars || lines.length > LIMITS.lines) return { tooBig: true, lines, blocks: [] };
  const spans = [];
  blocks(lines.map((l) => l.replace(/\t/g, "    ")), { ...opts, spans }, 0, []);
  return { tooBig: false, lines, blocks: spans };
}
