// Formatting on the plain Markdown text (the Markdown tab): the same buttons as the rendered tab, applied to the selection.
// Pure: (text, selection) -> { text, start, end }.

const STRIP = /^ {0,3}(?:#{1,6}[ \t]+|[-*+][ \t]+|\d+[.)][ \t]+|>[ \t]?)/;
const HAS = { h1: /^# /, h2: /^## /, h3: /^### /, ul: /^[-*+] /, ol: /^\d+[.)] /, quote: /^>/ };

/** Turns the lines touched by the selection into h1/h2/h3/p/ul/ol/quote; the same command again turns them back into text. */
export function linePrefix(text, start, end, kind) {
  const from = text.lastIndexOf("\n", Math.max(0, start) - 1) + 1;
  let to = text.indexOf("\n", end > start && text[end - 1] === "\n" ? end - 1 : end);
  if (to === -1) to = text.length;
  const lines = text.slice(from, to).split("\n");
  const filled = lines.filter((l) => l.trim());
  const undo = kind !== "p" && filled.length > 0 && filled.every((l) => HAS[kind].test(l));
  let n = 0;
  const out = lines.map((l) => {
    if (!l.trim()) { n = 0; return l; }
    const bare = l.replace(STRIP, "");
    if (kind === "p" || undo) return bare;
    n += 1;
    return ({ h1: "# ", h2: "## ", h3: "### ", ul: "- ", ol: `${n}. `, quote: "> " })[kind] + bare;
  }).join("\n");
  return { text: text.slice(0, from) + out + text.slice(to), start: from, end: from + out.length };
}

/** Wraps the selection in a mark (** * `), or removes the mark when it is already there; with no selection it inserts a placeholder. */
export function wrapSelection(text, start, end, mark, placeholder = "texto") {
  const m = mark.length;
  if (start === end) {
    const t = text.slice(0, start) + mark + placeholder + mark + text.slice(end);
    return { text: t, start: start + m, end: start + m + placeholder.length };
  }
  if (text.slice(start - m, start) === mark && text.slice(end, end + m) === mark && !(mark === "*" && (text[start - 2] === "*" || text[end + 1] === "*"))) {
    return { text: text.slice(0, start - m) + text.slice(start, end) + text.slice(end + m), start: start - m, end: end - m };
  }
  return { text: text.slice(0, start) + mark + text.slice(start, end) + mark + text.slice(end), start: start + m, end: end + m };
}
