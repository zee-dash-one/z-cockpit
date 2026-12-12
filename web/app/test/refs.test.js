import test from "node:test";
import assert from "node:assert/strict";
import { taskRefOf, jobTaskRef, taskHref, docHref, isRef, linkifyRefs } from "../lib/refs.js";
import { taskRef } from "../lib/active-agents.js";
import { installFakeDom } from "./fake-dom.js";

test.beforeEach(() => installFakeDom());

const textOf = (nodes) => nodes.map((n) => (typeof n === "string" ? n : `[${n.textContent}→${n.getAttribute("href")}]`)).join("");

test("one name for a task: server ref first, same rule otherwise", () => {
  assert.equal(taskRefOf({ ref: "devotio#05", code: "x" }), "devotio#05");
  assert.equal(taskRefOf({ scope: "projeto", project: "devotio", code: "05" }), "devotio#05");
  assert.equal(taskRefOf({ scope: "servidor", code: "S-02" }), "servidor#S-02");
  assert.equal(isRef("devotio#05") && isRef("servidor#S-02.01") && isRef("z-server-01#03"), true);
  assert.equal(isRef("sem tarefa") || isRef("#05") || isRef("devotio#"), false);
});

test("a job's task: the server field wins, the summary is only the fallback", () => {
  assert.equal(jobTaskRef({ task_ref: "devotio#05", summary: "Tarefa outra#99 → codex" }), "devotio#05");
  assert.equal(jobTaskRef({ summary: "Tarefa reserva-em-dia-bots#17 → malice" }), "reserva-em-dia-bots#17");
  assert.equal(jobTaskRef({ summary: "Backup" }), null);
  assert.equal(taskRef({ task_ref: "devotio#05" }), "devotio#05");
  assert.equal(taskRef({ summary: "Backup" }), "Backup");
  assert.equal(taskRef({}), "sem tarefa");
});

// Contract with server/taskref.py: task_url("devotio#05") ends in "#/tarefas?q=devotio%2305"; doc_url(id) in "#/conhecimento/<id>".
test("same hash as the server (server/taskref.py)", () => {
  assert.equal(taskHref("devotio#05"), "#/tarefas?q=devotio%2305");
  assert.equal(docHref("cockpit.api.tarefas"), "#/conhecimento/cockpit.api.tarefas");
});

test("linkifyRefs: refs and cockpit links become links; the sentence period stays out; text stays text", () => {
  const got = textOf(linkifyRefs("Veja devotio#05. Depois servidor#S-02.01, e z-cockpit#9! Nada em issue_12 nem em 05."));
  assert.equal(got, "Veja [devotio#05→#/tarefas?q=devotio%2305]. Depois [servidor#S-02.01→#/tarefas?q=servidor%23S-02.01], e [z-cockpit#9→#/tarefas?q=z-cockpit%239]! Nada em issue_12 nem em 05.");
  const url = textOf(linkifyRefs("doc https://z-server-01.mandrill-court.ts.net/cockpit/app/#/conhecimento/cockpit.api.tarefas) e https://x.test/cockpit/app/#/tarefas?q=devotio%2305."));
  assert.equal(url, "doc [cockpit.api.tarefas→#/conhecimento/cockpit.api.tarefas]) e [devotio#05→#/tarefas?q=devotio%2305].");
  assert.deepEqual(linkifyRefs("<b>x</b> sem ref"), ["<b>x</b> sem ref"]); // never markup
  assert.deepEqual(linkifyRefs(""), [""]);
});
