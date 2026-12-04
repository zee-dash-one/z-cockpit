import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { shortOrigin, priorityCell, responsibleCell, originCell, slotChildren } from "../views/tarefas.js";
import { h } from "../lib/dom.js";

beforeEach(() => installFakeDom());

const text = (node) => (node === null || node === undefined ? "" : node.textContent);

test("slotChildren: null/undefined/false never become text nodes", () => {
  const list = slotChildren(null, h("p", null, "a"), undefined, false, h("b", null, "c"));
  assert.equal(list.length, 2);
  const host = h("div", null, list);
  assert.equal(text(host), "ac");
  assert.ok(!/null|undefined/.test(text(host)));
});

test("empty priority and responsible show a dash with aria-label, not the words", () => {
  const p = priorityCell({ priority: "" });
  assert.equal(p.textContent, "—");
  assert.equal(p.getAttribute("aria-label"), "sem prioridade");
  const r = responsibleCell({ assigned_to: null });
  assert.equal(r.textContent, "—");
  assert.equal(r.getAttribute("aria-label"), "sem responsável");
  assert.equal(priorityCell({ priority: "alta" }), "alta");
  assert.equal(text(responsibleCell({ assigned_to: "claude" })), "claude");
});

test("shortOrigin: kind · file name, no directory or extension", () => {
  assert.equal(shortOrigin("import:.todo/01-fundacao.md"), "import · 01-fundacao");
  assert.equal(shortOrigin("agent"), "agent");
  assert.equal(shortOrigin(""), "");
});

test("originCell: short text, full value in title, 'sem dado' when empty", () => {
  const cell = originCell({ origin: "import:.todo/01-fundacao.md", proposed_by: "claude" });
  const first = cell.childNodes[0];
  assert.equal(first.textContent, "import · 01-fundacao");
  assert.equal(first.getAttribute("title"), "import:.todo/01-fundacao.md");
  assert.equal(text(originCell({ origin: "" }).childNodes[0]), "sem dado");
});

test("API text is inserted as text, never as markup", () => {
  const cell = h("td", null, priorityCell({ priority: "<img src=x onerror=alert(1)>" }));
  assert.equal(cell.textContent, "<img src=x onerror=alert(1)>");
  assert.equal(cell.children.length, 0);
});
