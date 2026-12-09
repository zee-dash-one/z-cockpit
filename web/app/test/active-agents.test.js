import { test } from "node:test";
import assert from "node:assert/strict";
import { activeRuns, activeCount, limitOf, tone, taskRef } from "../lib/active-agents.js";

const J = (id, state, extra = {}) => ({ id, kind: "run_agent", state, summary: `Tarefa proj#${id} → claude`, payload: { agent: "claude" }, project: "proj", ...extra });
const NOW = Date.parse("2026-12-09T12:00:00Z");

test("only agent runs that are not finished appear, running first", () => {
  const runs = activeRuns([J(1, "done"), J(2, "approved"), J(3, "running"), { id: 4, kind: "deploy", state: "running" }, J(5, "failed")], NOW);
  assert.deepEqual(runs.map((r) => [r.id, r.group]), [[3, "running"], [2, "queued"]]);
});

test("waiting for approval or for a date is listed but not counted as active", () => {
  const runs = activeRuns([J(1, "requested"), J(2, "approved", { not_before: "2026-12-10T08:00:00Z" }), J(3, "running")], NOW);
  assert.deepEqual(runs.map((r) => r.group), ["running", "waiting", "waiting"]);
  assert.equal(activeCount(runs), 1);
});

test("task reference comes from the summary", () => {
  assert.equal(taskRef({ summary: "Tarefa reserva-em-dia-bots#17 → malice" }), "reserva-em-dia-bots#17");
  assert.equal(taskRef({ summary: "Outra coisa" }), "Outra coisa");
});

test("limit: the fullest measured ceiling; no ceiling or no row gives null", () => {
  const rows = [{ provider: "claude:requests", window: "weekly", used: 26, lim: 1000 }, { provider: "claude:tokens", window: "weekly", used: 250000, lim: 500000 },
    { provider: "opencode:tokens", window: "daily", used: 5, lim: 999999999 }];
  assert.equal(Math.round(limitOf("claude", rows).pct), 50);
  assert.equal(limitOf("claude", rows).metric, "tokens");
  assert.equal(limitOf("opencode", rows), null);
  assert.equal(limitOf("malice", rows), null);
  assert.equal(limitOf("claude", [{ provider: "claude:tokens", window: "weekly", used: 900, lim: 500 }]).pct, 100);
});

test("tone follows the user's thresholds, default bands otherwise", () => {
  assert.equal(tone(50, { warn_pct: 40, danger_pct: 60, enabled: true }), "warn");
  assert.equal(tone(95, null), "fail");
  assert.equal(tone(10, null), "ok");
});

import { recentRuns } from "../lib/active-agents.js";
import { reportLine, needsAttention } from "../lib/run-report-ui.js";
import { progress } from "../lib/job-progress.js";

test("recentRuns: finished agent runs of the last 24 h, newest first", () => {
  const ended = (id, state, at) => J(id, state, { ended_at: at, report: { structured: true } });
  const r = recentRuns([ended(1, "done", "2026-12-09T11:00:00Z"), ended(2, "failed", "2026-12-09T10:00:00Z"), ended(3, "done", "2026-12-07T10:00:00Z"), J(4, "running")], NOW);
  assert.deepEqual(r.map((x) => x.id), [2, 1]);
});

test("report line and attention flag", () => {
  assert.equal(reportLine({ structured: true, feito: ["a", "b"], nao_feito: ["c"], precisa: [] }), "2 feitos · 1 não feito");
  assert.equal(reportLine({ structured: false }), "Sem relatório no formato pedido");
  assert.equal(needsAttention({ structured: true, nao_feito: ["x"] }), true);
  assert.equal(needsAttention({ structured: true, feito: ["x"], nao_feito: [], precisa: [] }), false);
  assert.equal(needsAttention({ structured: true, attention: true }), true);
});

test("progress: a finished run with leftovers says so and offers the report", () => {
  const p = progress({ job: J(7, "done", { report: { structured: true, attention: true, nao_feito: ["x"] } }) });
  assert.equal(p.title, "Concluída, mas com pendências");
  assert.equal(p.tone, "warn");
  assert.deepEqual(p.actions, ["report"]);
  const clean = progress({ job: J(7, "done", { report: { structured: true, attention: false } }) });
  assert.equal(clean.title, "Tarefa concluída");
  assert.deepEqual(clean.actions, ["report"]);
  assert.deepEqual(progress({ job: J(7, "done") }).actions, []);
});
