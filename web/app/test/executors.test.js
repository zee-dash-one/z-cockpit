import test from "node:test";
import assert from "node:assert/strict";
import { applyExecutors, loadExecutors, setupText, configValues, configBody, EXECUTOR_DEFAULTS } from "../lib/executors.js";
import { SCREEN_AGENTS, isScreenAgent, runsUnattended, agentCards, buildAlerts } from "../lib/agents-view.js";
import { ASK_AGENTS } from "../lib/agent-ask.js";
import { agentSlugs, dispatchOffered } from "../lib/assign-ui.js";

const row = (slug, extra = {}) => ({ slug, name: slug.toUpperCase(), type: slug, model: null, effort: null, enabled: true, position: 1, ...extra });
const TYPES = [{ id: "grok", label: "Grok Build", efforts: ["low", "high"], suggestions: ["grok-4.7"] }, { id: "opencode", label: "OpenCode", efforts: [], suggestions: [] }];
const LIST = [row("claude"), row("opencode", { name: "OpenCode" }), row("grok", { name: "Grok Build", enabled: false }),
  row("grok-opus", { name: "Grok Opus", type: "grok", model: "claude-opus-5-5", effort: "high" })];

test("the registry drives cards, pickers and dispatch", (t) => {
  t.after(() => applyExecutors(EXECUTOR_DEFAULTS, []));
  applyExecutors(LIST, TYPES);
  assert.deepEqual(SCREEN_AGENTS, ["claude", "opencode", "grok", "grok-opus"]);
  assert.deepEqual(ASK_AGENTS.map((a) => a.value), ["opencode", "claude", "grok-opus"]);   // OpenCode stays the default
  assert.equal(ASK_AGENTS[2].label, "Grok Opus");
  assert.ok(!agentSlugs([{ slug: "grok" }]).includes("grok"));                               // switched off stays out
  assert.equal(dispatchOffered("grok"), false);
  assert.equal(dispatchOffered("grok-opus"), true);
  assert.equal(isScreenAgent("grok"), true);                                                  // its page still opens
  assert.equal(runsUnattended("grok-opus"), false);
  const cards = agentCards({ runs: [], overview: {}, th: null });
  assert.deepEqual(cards.map((c) => [c.agent, c.name, c.off]), [["claude", "CLAUDE", false], ["opencode", "OpenCode", false], ["grok", "Grok Build", true], ["grok-opus", "Grok Opus", false]]);
  assert.equal(cards[3].setup, "claude-opus-5-5 · esforço high");
  assert.equal(cards[3].provider, "Grok Build");
  assert.deepEqual(buildAlerts({ jobs: [], overview: {}, th: null, runs: [{ agent: "grok", status: "failed" }] }), []);
});

test("a failed load keeps the factory list", async () => {
  assert.equal(await loadExecutors(async () => { throw new Error("fora"); }), null);
  assert.deepEqual(SCREEN_AGENTS, ["claude", "codex", "gemini", "opencode", "agy", "malice", "grok"]);
});

test("setup text and the configure form round-trip", () => {
  assert.equal(setupText(row("claude")), "modelo e esforço padrão");
  const r = row("grok", { model: "m", effort: "low", position: 7 });
  assert.deepEqual(configValues(r), { name: "GROK", model: "m", effort: "low", enabled: true, position: "7" });
  assert.deepEqual(configBody({ name: " Grok ", model: " ", effort: "", enabled: false, position: "3" }), { name: "Grok", model: "", effort: "", enabled: false, position: 3 });
  assert.deepEqual(configBody({ name: "x1", model: "m", effort: "", enabled: true, position: "abc" }), { name: "x1", model: "m", effort: "", enabled: true });
});

test("with every agent switched off nothing breaks", async (t) => {
  t.after(() => applyExecutors(EXECUTOR_DEFAULTS, []));
  const { runAgentFor } = await import("../lib/project-flow.js");
  applyExecutors([row("claude", { enabled: false })], []);
  assert.equal(runAgentFor({ assigned_to: "claude" }, null).value, "opencode");
});
