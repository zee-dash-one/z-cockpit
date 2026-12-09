import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { createRichEditor } from "../lib/rich-editor.js";
import { serializeInline, serializeBlock, escapeText, splitHead } from "../lib/rich-md.js";
import { all } from "./kn-helpers.js";

beforeEach(() => installFakeDom());

const DOCS = {
  simples: "# Título\n\nTexto **forte** e *ênfase* com `código` e [um link](../x.md#a).\n\n## Lista\n\n- um\n- dois\n  - filho\n\n1. a\n2. b\n\n> citação\n\n---\n\nFim.\n",
  folgas: "\n\n# Com linhas em branco antes\n\n\n\nParágrafo\ncom quebra dura.\n\n\n",
  tabela: "# T\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```js\nconst x = 1;\n```\n\n![img](a.png)\n\nUm parágrafo com ![imagem](b.png) no meio.\n",
  tarefa: "# Tarefa\n\n- [ ] item aberto\n- [x] item feito\n\nsnake_case_ok e 2*3*4 e \\*literal\\*.\n",
  semFinal: "um parágrafo sem quebra final",
  vazio: "",
  marcadores: "* estrela\n* outra\n\n+ mais\n\n3. três\n4. quatro\n",
};

test("an untouched document is written back byte for byte", () => {
  for (const [name, text] of Object.entries(DOCS)) {
    const ed = createRichEditor();
    ed.load(text);
    assert.equal(ed.getBody(), text, name);
  }
});

test("blocks that cannot round-trip are kept and not editable (tables, code, images)", () => {
  const ed = createRichEditor();
  ed.load(DOCS.tabela);
  const kept = all(ed.node, (n) => n.getAttribute && n.getAttribute("data-keep") !== null && n.parentNode === ed.node);
  assert.equal(kept.length, 4, "table, code block, image paragraph, paragraph with an image");
  const editable = all(ed.node, (n) => n.parentNode === ed.node && n.getAttribute("data-keep") === null);
  assert.equal(editable.length, 1);
});

test("editing one block rewrites only that block", () => {
  const ed = createRichEditor();
  ed.load(DOCS.simples);
  const h2 = all(ed.node, (n) => n.tagName === "H2")[0];
  h2.childNodes[0].data = "Itens";
  const body = ed.getBody();
  assert.equal(body, DOCS.simples.replace("## Lista", "## Itens"));
});

test("the line breaks inside a paragraph are kept, also after editing it (task checklists written one per line)", () => {
  const ed = createRichEditor();
  ed.load("[ ] um\n[ ] dois\n[ ] três\n\nOutro\n");
  assert.equal(ed.getBody(), "[ ] um\n[ ] dois\n[ ] três\n\nOutro\n");
  const p = all(ed.node, (n) => n.tagName === "P")[0];
  assert.equal(p.childNodes.filter((c) => c.tagName === "BR").length, 2, "drawn as line breaks, not joined into one line");
  p.childNodes[2].data = "[x] dois";
  assert.equal(ed.getBody(), "[ ] um\n[x] dois\n[ ] três\n\nOutro\n");
});
test("a line of a paragraph that looks like a list or heading stays text", () => {
  const ed = createRichEditor();
  ed.load("a\n\\- b\n");
  const p = all(ed.node, (n) => n.tagName === "P")[0];
  p.childNodes[0].data = "a!";
  assert.equal(ed.getBody(), "a!\n\\- b\n");
});

test("a block added by the browser (no source) is written as Markdown, an emptied one disappears", () => {
  const ed = createRichEditor();
  ed.load("# A\n\nB\n");
  const p = document.createElement("p");
  p.appendChild(document.createTextNode("novo *texto*"));
  ed.node.appendChild(p);
  assert.equal(ed.getBody(), "# A\n\nB\n\nnovo \\*texto\\*\n");
  all(ed.node, (n) => n.tagName === "P")[0].childNodes[0].data = "";
  assert.equal(ed.getBody(), "# A\n\nnovo \\*texto\\*\n");
});

test("inline serializer: bold, italic, code, link and escapes", () => {
  const el = (tag, ...kids) => { const e = document.createElement(tag); for (const k of kids) e.appendChild(typeof k === "string" ? document.createTextNode(k) : k); return e; };
  const a = el("a", "site"); a.setAttribute("data-dest", "https://x.org/a b");
  const p = el("p", "um ", el("b", "forte"), " e ", el("i", "leve"), " ", el("code", "a`b"), " ", a, " 2*3 snake_case _x");
  assert.equal(serializeInline(p), "um **forte** e *leve* ``a`b`` [site](<https://x.org/a b>) 2\\*3 snake_case \\_x");
  assert.equal(escapeText("a_b"), "a_b");
  const q = el("p", "1. não é lista"); assert.equal(serializeBlock(q), "1\\. não é lista");
  const h1 = el("h2", "  Oi  "); assert.equal(serializeBlock(h1), "## Oi");
});

test("front matter is split off byte for byte", () => {
  const t = "---\nid: a\ntitle: B\n---\n\n# B\n";
  assert.deepEqual(splitHead(t), { head: "---\nid: a\ntitle: B\n---\n", body: "\n# B\n" });
  assert.deepEqual(splitHead("# sem\n"), { head: "", body: "# sem\n" });
  assert.deepEqual(splitHead("---\nabre e não fecha\n"), { head: "", body: "---\nabre e não fecha\n" });
});

test("a document over the limits is not editable in the rendered view", () => {
  const ed = createRichEditor();
  const r = ed.load("linha\n".repeat(7000));
  assert.equal(r.ok, false);
  assert.equal(ed.ok, false);
});
