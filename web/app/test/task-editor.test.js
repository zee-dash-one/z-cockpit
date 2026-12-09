import { test } from "node:test";
import assert from "node:assert/strict";
import { draftOf, isDirty, changesOf, refOf, crumbsOf } from "../lib/task-editor.js";
import { taskTextContext } from "../lib/agent-ask.js";

const T = { id: 38, scope: "projeto", project: "z-cockpit", code: "18", title: "Usabilidade", body: "# a", status: "aberta", priority: "media", depends_on: ["01"], assigned_to: "claude" };

test("draft mirrors the task; nothing changed is not dirty", () => {
  assert.deepEqual(draftOf(T), { title: "Usabilidade", body: "# a", status: "aberta", priority: "media", depends_on: "01" });
  assert.equal(isDirty(T, draftOf(T)), false);
});

test("only what changed goes in the PATCH", () => {
  const d = { ...draftOf(T), body: "# b", status: "feita" };
  assert.deepEqual(changesOf(T, d), { body: "# b", status: "feita" });
  assert.equal(isDirty(T, d), true);
});

test("breadcrumbs: Tarefas > project > code and title; server tasks say servidor", () => {
  assert.deepEqual(crumbsOf(T).map((c) => c.label), ["Tarefas", "z-cockpit", "18 · Usabilidade"]);
  assert.equal(crumbsOf({ ...T, scope: "servidor", project: null })[1].label, "servidor");
  assert.equal(refOf(T), "z-cockpit#18");
});

test("asking an agent from the editor is about the TEXT, never about running the task", () => {
  const c = taskTextContext({ task: T, ref: refOf(T) });
  assert.equal(c.origin, "tarefa");
  const target = c.items.find((i) => i.key === "alvo").value;
  assert.match(target, /só o texto/);
  assert.match(target, /não execute a tarefa/);
  assert.match(target, /tasks\/38/);
});
