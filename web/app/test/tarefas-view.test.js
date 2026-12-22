import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { shortOrigin, priorityCell, responsibleCell, originCell, slotChildren, sortTasks, paginateRows, proposalBadge, taskListed } from "../views/tarefas.js";
import { assignInline } from "../lib/assign-ui.js";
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

test("sortTasks: active statuses first (em_andamento -> aberta -> proposta -> feita -> descartada)", () => {
  const rows = [
    { id: 1, code: "01", project: "a", scope: "projeto", status: "feita", priority: "alta", updated_at: "2026-12-16T10:00:00Z" },
    { id: 2, code: "02", project: "a", scope: "projeto", status: "descartada", priority: "alta", updated_at: "2026-12-16T12:00:00Z" },
    { id: 3, code: "03", project: "a", scope: "projeto", status: "proposta", priority: "baixa", updated_at: "2026-12-15T10:00:00Z" },
    { id: 4, code: "04", project: "a", scope: "projeto", status: "aberta", priority: "media", updated_at: "2026-12-15T10:00:00Z" },
    { id: 5, code: "05", project: "a", scope: "projeto", status: "em_andamento", priority: "", updated_at: "2026-12-14T10:00:00Z" },
    { id: 6, code: "06", project: "a", scope: "projeto", status: "aberta", priority: "alta", updated_at: "2026-12-14T10:00:00Z" },
  ];
  assert.deepEqual(sortTasks(rows).map((t) => t.id), [5, 6, 4, 3, 1, 2]);
});

test("paginateRows: slices rows to pageSize and clamps page bounds", () => {
  const rows = Array.from({ length: 103 }, (_, i) => ({ id: i + 1 }));
  const p1 = paginateRows(rows, 1, 25);
  assert.equal(p1.items.length, 25);
  assert.equal(p1.page, 1);
  assert.equal(p1.totalPages, 5);
  assert.equal(p1.start, 1);
  assert.equal(p1.end, 25);

  const p5 = paginateRows(rows, 99, 25);
  assert.equal(p5.page, 5);
  assert.equal(p5.items.length, 3);
  assert.equal(p5.start, 101);
  assert.equal(p5.end, 103);

  const empty = paginateRows([], 1, 25);
  assert.equal(empty.items.length, 0);
  assert.equal(empty.page, 1);
  assert.equal(empty.totalPages, 1);
});

test("taskListed: feitas stay out unless the switch, the status filter, or an exact link asks for them", () => {
  const open = { id: 1, status: "aberta" };
  const done = { id: 2, status: "feita" };
  const dropped = { id: 3, status: "descartada" };
  const hidden = { status: "", showDone: false };
  assert.equal(taskListed(open, hidden), true);
  assert.equal(taskListed(dropped, hidden), true);
  assert.equal(taskListed(done, hidden), false);
  assert.equal(taskListed(done, { status: "", showDone: true }), true);
  assert.equal(taskListed(done, { status: "feita", showDone: false }), true);
  assert.equal(taskListed(done, hidden, true), true);
  assert.equal(taskListed(open, { status: "aberta", showDone: false }), true);
});

test("proposalBadge: clear label, aria-label and title; null when 0", () => {
  assert.equal(proposalBadge(0), null);
  const one = proposalBadge(1);
  assert.equal(one.textContent, "1 proposta");
  assert.match(one.getAttribute("aria-label"), /1 proposta/);
  const many = proposalBadge(17);
  assert.equal(many.textContent, "17 propostas");
  assert.match(many.getAttribute("title"), /17 propostas/);
});

test("assignInline accepts custom label so Ações does not repeat assignee", () => {
  const m = assignInline({ api() {}, notify() {}, reload() {} }, { id: 1, title: "T", assigned_to: "claude" }, ["claude"], { label: "Reatribuir" });
  const summary = m.childNodes.find((n) => n.tagName === "SUMMARY");
  assert.equal(summary.textContent, "Reatribuir");
});
