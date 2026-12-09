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
