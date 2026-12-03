import test from "node:test";
import "./registry-fixture.js"; // the shared agent lists come from the registry
import assert from "node:assert/strict";
import { EXEC_AGENTS, SCREEN_AGENTS, isScreenAgent, runsUnattended, agentCards, buildAlerts } from "../lib/agents-view.js";
import { ASK_AGENTS } from "../lib/agent-ask.js";
import { agentSlugs, dispatchOffered } from "../lib/assign-ui.js";

test("MALICE and Grok have a card, but never run unattended", () => {
  assert.deepEqual(SCREEN_AGENTS, [...EXEC_AGENTS, "malice", "grok"]);
  const cards = agentCards({ runs: [], overview: {}, th: null });
  assert.deepEqual(cards.map((c) => c.agent), SCREEN_AGENTS);
  assert.equal(cards.at(-1).provider, "Grok Build (Cursor)");
  for (const a of ["malice", "grok"]) {
    assert.equal(isScreenAgent(a), true);
    assert.equal(runsUnattended(a), false);
  }
});

test("Grok can be asked, assigned and dispatched", () => {
  assert.ok(ASK_AGENTS.some((a) => a.value === "grok" && a.label === "Grok Build"));
  assert.ok(agentSlugs().includes("grok"));
  assert.equal(agentSlugs([{ slug: "malice" }]).filter((s) => s === "malice").length, 1);
  assert.equal(dispatchOffered("grok"), true);
});

test("a failed run of an on-request agent raises the alert too", () => {
  const alerts = buildAlerts({ jobs: [], overview: {}, th: null, runs: [{ agent: "grok", status: "failed", started_at: "2026-12-08T10:00:00Z", error: "x" }] });
  assert.equal(alerts[0].href, "#/agentes/agente/grok");
});
