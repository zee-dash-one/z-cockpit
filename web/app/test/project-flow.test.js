import { test } from "node:test";
import "./registry-fixture.js"; // the shared agent lists come from the registry
import assert from "node:assert/strict";
import { projectSlug, nextStep, jobOfTask, needsSwap, runAgentFor } from "../lib/project-flow.js";

test("projectSlug: name becomes a folder name", () => {
  assert.equal(projectSlug("Bots do Discord!"), "bots-do-discord");
  assert.equal(projectSlug("  Reserva em Dia — Bots "), "reserva-em-dia-bots");
  assert.equal(projectSlug(""), "");
});

const T = (code, status, deps = [], id = Number(code)) => ({ id, code, status, depends_on: deps, title: `t${code}` });

test("nextStep: first open task whose dependencies are done, in code order", () => {
  assert.equal(nextStep([T("02", "aberta", ["01"]), T("01", "aberta")]).task.code, "01");
  assert.equal(nextStep([T("01", "feita"), T("02", "aberta", ["01"]), T("03", "aberta", ["02"])]).task.code, "02");
  assert.equal(nextStep([T("01", "feita"), T("02", "feita", ["01"])]).task, null);
  assert.equal(nextStep([T("01", "em_andamento")]).task.code, "01");
});

test("nextStep: proposals are counted apart and never are the next step", () => {
  const s = nextStep([T("01", "feita"), T("10", "proposta"), T("11", "proposta")]);
  assert.equal(s.task, null);
  assert.deepEqual(s.proposals.map((t) => t.code), ["10", "11"]);
});

test("jobOfTask: newest job of that task", () => {
  const jobs = [{ id: 9, payload: { task_id: 1 }, state: "requested" }, { id: 4, payload: { task_id: 1 }, state: "failed" }, { id: 8, payload: { task_id: 2 } }];
  assert.equal(jobOfTask(jobs, 1).id, 9);
  assert.equal(jobOfTask(jobs, 3), null);
});

test("needsSwap: only when activating would pass the limit", () => {
  const ps = (n) => Array.from({ length: n }, (_, i) => ({ slug: `p${i}`, is_active: 1 }));
  assert.equal(needsSwap(ps(2)), false);
  assert.equal(needsSwap(ps(3)), true);
});

test("nextStep: a task being run, or whose last run failed, comes before the lowest code", () => {
  const tasks = [T("10", "aberta"), T("16", "aberta")];
  const job = (id, task_id, state) => ({ id, state, payload: { task_id } });
  assert.equal(nextStep(tasks, [job(1, 16, "failed")]).task.code, "16");
  assert.equal(nextStep(tasks, [job(1, 16, "running")]).task.code, "16");
  assert.equal(nextStep(tasks, [job(2, 10, "running"), job(1, 16, "failed")]).task.code, "10");
  assert.equal(nextStep(tasks, [job(2, 16, "done"), job(1, 16, "failed")]).task.code, "10");
});

test("runAgentFor: the last run's agent, else who the task is assigned to, else opencode", () => {
  assert.deepEqual(runAgentFor({ assigned_to: "malice" }, null), { value: "malice", label: "MALICE" });
  assert.equal(runAgentFor({ assigned_to: "malice" }, { payload: { agent: "codex" } }).value, "codex");
  assert.equal(runAgentFor({ assigned_to: "alguem" }, null).value, "opencode");
  assert.equal(runAgentFor({}, null).label, "OpenCode");
});
