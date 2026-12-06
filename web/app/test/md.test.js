import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { renderMarkdown, splitRow, LIMITS } from "../lib/md.js";
import { byTag, links, all } from "./kn-helpers.js";

beforeEach(() => installFakeDom());
const linkAll = (href) => ({ href, external: /^https?:/.test(href) });
const tagsOf = (node) => all(node, () => true).map((n) => n.tagName);

test("headings, paragraphs, lists, quote, rule", () => {
  const n = renderMarkdown("# Título\n\nTexto **forte** e *ênfase* com `código`.\n\n- um\n- dois\n  - filho\n\n1. a\n2. b\n\n> citação\n\n---\n");
  assert.equal(byTag(n, "h2")[0].textContent, "Título"); // offset 1: the page already has its own h2/h1
  assert.equal(byTag(n, "strong")[0].textContent, "forte");
  assert.equal(byTag(n, "em")[0].textContent, "ênfase");
  assert.equal(byTag(n, "code")[0].textContent, "código");
  assert.equal(byTag(n, "ul").length, 2); // nested
  assert.equal(byTag(n, "ol")[0].children.length, 2);
  assert.equal(byTag(n, "blockquote")[0].textContent, "citação");
  assert.equal(byTag(n, "hr").length, 1);
});

test("fenced code keeps its text verbatim, never parsed", () => {
  const n = renderMarkdown("```sh\n$ZK show <id>#x   # **nada**\n[a](javascript:alert(1))\n```\n\ndepois");
  const code = byTag(n, "pre")[0];
  assert.equal(code.textContent, "$ZK show <id>#x   # **nada**\n[a](javascript:alert(1))");
  assert.equal(links(n).length, 0);
  assert.equal(byTag(n, "strong").length, 0);
});

test("table: header, aligned cells, escaped pipe", () => {
  const n = renderMarkdown("| A | B |\n| --- | ---: |\n| 1 | a\\|b |\n| 2 | `x` |\n");
  assert.equal(byTag(n, "th").map((x) => x.textContent).join(","), "A,B");
  assert.equal(byTag(n, "td")[1].textContent, "a|b");
  assert.equal(byTag(n, "tr").length, 3);
  assert.deepEqual(splitRow("| a | b\\|c |"), ["a", "b|c"]);
});

test("attack: raw HTML is shown as text, no element is created from it", () => {
  const src = '<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\ntexto <b onclick="x()">negrito</b> e <iframe src="//evil"></iframe>';
  const n = renderMarkdown(src, { link: linkAll });
  const tags = tagsOf(n);
  for (const bad of ["SCRIPT", "IMG", "B", "IFRAME"]) assert.ok(!tags.includes(bad), bad);
  assert.ok(n.textContent.includes("<script>alert(1)</script>"));
  assert.ok(n.textContent.includes("onerror=alert(1)"));
  assert.ok(all(n, (x) => [...x.attributes.keys()].some((k) => k.startsWith("on"))).length === 0);
});

test("attack: image syntax never loads anything (alt text only)", () => {
  const n = renderMarkdown("![logo](https://evil/x.png) e ![](javascript:alert(1))", { link: linkAll });
  assert.equal(byTag(n, "img").length, 0);
  assert.ok(n.textContent.includes("[imagem: logo]"));
});

test("links: only what the policy allows becomes an <a>; external gets a safe rel", () => {
  const link = (u) => (/^https?:\/\//.test(u) ? { href: u, external: true } : u.startsWith("#/") ? { href: u, external: false } : null);
  const n = renderMarkdown("[ok](https://x.dev/a) [int](#/conhecimento/a.b) [js](javascript:alert(1)) [data](data:text/html,x) [vb](VBScript:x)", { link });
  const a = links(n);
  assert.equal(a.length, 2);
  assert.equal(a[0].getAttribute("rel"), "noopener noreferrer nofollow");
  assert.equal(a[0].getAttribute("target"), "_blank");
  assert.equal(a[1].getAttribute("rel"), null);
  assert.ok(n.textContent.includes("js") && n.textContent.includes("data"));
  assert.ok(!a.some((x) => /javascript|data:|vbscript/i.test(x.getAttribute("href"))));
});

test("without a link policy every link is plain text", () => {
  const n = renderMarkdown("[x](https://a.b)");
  assert.equal(links(n).length, 0);
  assert.equal(n.textContent, "x");
});

test("attack: a giant table is cut at the row and column limits", () => {
  const cols = LIMITS.tableCols + 8;
  const head = `|${"h|".repeat(cols)}\n|${"-|".repeat(cols)}\n`;
  const rows = Array.from({ length: LIMITS.tableRows + 50 }, () => `|${"c|".repeat(cols)}`).join("\n");
  const n = renderMarkdown(head + rows);
  assert.equal(byTag(n, "tr").length, LIMITS.tableRows + 1);
  assert.equal(byTag(n, "th").length, LIMITS.tableCols);
  assert.ok(n.textContent.includes("50 linhas omitidas"));
});

test("attack: huge text and deep nesting are cut, never throw", () => {
  const big = renderMarkdown("a".repeat(LIMITS.chars + 1000));
  assert.ok(big.textContent.includes("conteúdo cortado"));
  const lines = renderMarkdown(Array.from({ length: LIMITS.lines + 10 }, (_, i) => `l${i}`).join("\n\n"));
  assert.ok(lines.textContent.includes("linhas"));
  const deep = renderMarkdown(`${">".repeat(400)} fundo\n\n${"*".repeat(500)}x${"*".repeat(500)}`);
  assert.ok(deep.textContent.length > 0);
  const nest = renderMarkdown(Array.from({ length: 200 }, (_, i) => `${"  ".repeat(i)}- n${i}`).join("\n"));
  assert.ok(nest.textContent.includes("n0"));
});

test("odd input is safe: non-string, unclosed fence, stray brackets", () => {
  assert.equal(renderMarkdown(null).textContent, "");
  assert.equal(renderMarkdown(undefined).textContent, "");
  assert.ok(renderMarkdown("```\nsem fim").textContent.includes("sem fim"));
  assert.ok(renderMarkdown("[sem fim](http://x e [ ](").textContent.length > 0);
  assert.ok(renderMarkdown("snake_case_name e 2*3*4").textContent.includes("snake_case_name"));
});

test("control characters from the source are cleaned by h()", () => {
  const n = renderMarkdown("a\u0000b\u001b[31mc");
  assert.ok(!n.textContent.includes("\u0000"));
  assert.ok(!n.textContent.includes("\u001b"));
});
