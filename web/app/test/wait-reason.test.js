import { test } from "node:test";
import assert from "node:assert/strict";
import { activeRuns } from "../lib/active-agents.js";
import { progress } from "../lib/job-progress.js";

const job = (extra) => ({ id: 7, kind: "run_agent", state: "approved", summary: "Tarefa z-terminal#01 → malice", payload: { agent: "malice" }, ...extra });

test("a queued run carries the reason the server gave", () => {
  const runs = activeRuns([job({ wait_reason: "O opencode já está trabalhando no projeto z-cockpit (tarefa z-cockpit#05)." })]);
  assert.equal(runs[0].group, "queued");
  assert.match(runs[0].reason, /projeto z-cockpit/);
});

test("the toast shows the reason of a queued run, and a default when the server has none", () => {
  assert.match(progress({ job: job({ wait_reason: "Sem vaga: 5 de 5 agentes em execução (limite configurado)." }) }).text, /Sem vaga/);
  assert.match(progress({ job: job({}) }).text, /até 1 minuto/);
});
