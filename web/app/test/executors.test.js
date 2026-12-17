import test from "node:test";
import assert from "node:assert/strict";
import { applyExecutors, loadExecutors, setupText, configValues, configBody } from "../lib/executors.js";
import { EXECUTORS, TYPES as FIXTURE_TYPES, useRegistry } from "./registry-fixture.js";
import { splitProvider, groupQuotas } from "../lib/pulse.js";
import { AGENT_PROVIDER } from "../lib/smart-search.js";
import { SCREEN_AGENTS, isScreenAgent, runsUnattended, agentCards, buildAlerts } from "../lib/agents-view.js";
import { ASK_AGENTS } from "../lib/agent-ask.js";
import { agentSlugs, dispatchOffered } from "../lib/assign-ui.js";

const row = (slug, extra = {}) => ({ slug, name: slug.toUpperCase(), type: slug, model: null, effort: null, enabled: true, position: 1, ...extra });
const TYPES = [{ id: "grok", label: "Grok Build", efforts: ["low", "high"], suggestions: ["grok-4.7"], on_request: true, provider: "Grok Build" }, { id: "opencode", label: "OpenCode", efforts: [], suggestions: [], on_request: false, provider: "OpenCode", ask_first: true }, { id: "claude", label: "Claude", efforts: [], suggestions: [], on_request: false, provider: "Anthropic" }];
const LIST = [row("claude"), row("opencode", { name: "OpenCode" }), row("grok", { name: "Grok Build", enabled: false }),
  row("grok-opus", { name: "Grok Opus", type: "grok", model: "claude-opus-5-5", effort: "high" })];

test("the registry drives cards, pickers and dispatch", (t) => {
  t.after(() => useRegistry());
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

test("no factory list: when the registry cannot be read the lists stay empty, and a good answer fills them", async (t) => {
  t.after(() => useRegistry());
  applyExecutors([], []);
  assert.equal(await loadExecutors(async () => { throw new Error("fora"); }), null);
  assert.deepEqual(SCREEN_AGENTS, []);
  assert.deepEqual(ASK_AGENTS, []);
  assert.ok(await loadExecutors(async () => ({ executors: EXECUTORS, types: FIXTURE_TYPES })));
  assert.deepEqual(SCREEN_AGENTS, EXECUTORS.map((x) => x.slug));
});

test("the registry also says who provides each agent and which quota rows are its own (the MALICE is the 9router accounts)", (t) => {
  t.after(() => useRegistry());
  useRegistry();
  assert.equal(AGENT_PROVIDER.codex, "OpenAI");
  assert.deepEqual(splitProvider("openrouter-openrouter_zc:requests"), { agent: "malice", metric: "openrouter_zc · requests" });
  assert.deepEqual(splitProvider("claude:tokens"), { agent: "claude", metric: "tokens" });
  const g = groupQuotas([{ provider: "openrouter-a:requests", window: "daily", used: 91, limit: 1000, pct: 9.1 }, { provider: "openrouter-b:requests", window: "daily", used: 0, limit: 1000, pct: 0 }]);
  assert.deepEqual(g.map((x) => [x.agent, x.cotas.length]), [["malice", 2]]);
  applyExecutors(EXECUTORS.filter((x) => x.slug !== "malice"), FIXTURE_TYPES);
  assert.equal(splitProvider("openrouter-a:requests").agent, "openrouter-a", "no registry entry, no grouping: nothing is invented");
});

test("setup text and the configure form round-trip", () => {
  assert.equal(setupText(row("claude")), "modelo e esforço padrão");
  const r = row("grok", { model: "m", effort: "low", position: 7, tiers: { senior: { model: "m-sr", effort: "high" } } });
  assert.deepEqual(configValues(r), {
    name: "GROK", model: "m", effort: "low",
    junior_model: "", junior_effort: "",
    padrao_model: "", padrao_effort: "",
    senior_model: "m-sr", senior_effort: "high",
    enabled: true, position: "7",
  });
  assert.deepEqual(configBody({ name: " Grok ", model: " ", effort: "", enabled: false, position: "3" }), { name: "Grok", model: "", effort: "", enabled: false, position: 3 });
  assert.deepEqual(configBody({ name: "x1", model: "m", effort: "", enabled: true, position: "abc", senior_model: "m-sr", senior_effort: "high" }), {
    name: "x1", model: "m", effort: "", enabled: true, tiers: { senior: { model: "m-sr", effort: "high" } },
  });
});

test("with every agent switched off nothing breaks", async (t) => {
  t.after(() => useRegistry());
  const { runAgentFor } = await import("../lib/project-flow.js");
  applyExecutors([row("claude", { enabled: false })], []);
  assert.equal(runAgentFor({ assigned_to: "claude" }, null).value, "", "nobody on: the server explains, no agent name is made up here");
});
