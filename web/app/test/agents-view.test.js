import test from "node:test";
import "./registry-fixture.js"; // the shared agent lists come from the registry
import assert from "node:assert/strict";
import { EXEC_AGENTS, SCREEN_AGENTS, isExecAgent, lastStatus, buildAlerts, agentCards, topQuota, runTerms, quotaRows, cycleRestartLabel } from "../lib/agents-view.js";

const TH = { warn_pct: 70, danger_pct: 90, enabled: true };
const run = (agent, status, at, extra = {}) => ({ agent, status, started_at: at, ended_at: at, ...extra });
const quota = (agent, used, lim, w = "weekly") => ({ provider: `${agent}:tokens`, window: w, used, lim, ts: "2026-12-04T10:00:00Z" });

test("lastStatus takes the newest finished run", () => {
  const runs = [run("claude", "failure", "2026-12-04T08:00:00Z"), run("claude", "success", "2026-12-04T09:00:00Z"), run("claude", "running", "2026-12-04T10:00:00Z")];
  assert.equal(lastStatus(runs, "claude").kind, "ok");
  assert.equal(lastStatus(runs, "codex"), null);
  assert.equal(lastStatus([run("codex", "failed", "2026-12-04T09:00:00Z")], "codex").kind, "fail");
});

test("alerts: requested job, recent failure", () => {
  const a = buildAlerts({ jobs: [{ state: "requested" }, { state: "done" }], runs: [run("gemini", "failure", "2026-12-04T09:00:00Z", { error: "boom" })], overview: {}, th: TH });
  assert.deepEqual(a.map((x) => x.id), ["jobs", "run-gemini"]);
  assert.equal(buildAlerts({ jobs: [], runs: [run("gemini", "failure", "2026-12-04T08:00:00Z"), run("gemini", "success", "2026-12-04T09:00:00Z")], overview: {}, th: TH }).length, 0);
});

test("quota in danger only with the user's band", () => {
  const overview = { quota: [quota("claude", 95, 100), quota("codex", 50, 100)] };
  assert.deepEqual(buildAlerts({ jobs: [], runs: [], overview, th: TH }).map((x) => x.id), []);
  const official = { quota: [{ provider: "claude:plan", window: "weekly", used: 95, lim: 100, ts: "2026-12-04T10:00:00Z" }, quota("codex", 50, 100)] };
  assert.deepEqual(buildAlerts({ jobs: [], runs: [], overview: official, th: TH }).map((x) => x.id), ["quota-claude"]);
  assert.equal(buildAlerts({ jobs: [], runs: [], overview: official, th: null }).length, 0);
  assert.equal(buildAlerts({ jobs: [], runs: [], overview: official, th: { ...TH, enabled: false } }).length, 0);
  assert.equal(buildAlerts({ jobs: [], runs: [], overview: official, th: { warn_pct: 99, danger_pct: 99.5 } }).length, 0);
});

test("cards: one per executable agent, meters from quota, unknown agent", () => {
  const overview = { quota: [quota("gemini", 80, 100), quota("gemini", 10, 100, "monthly")] };
  const cards = agentCards({ runs: [], overview, th: TH });
  assert.deepEqual(cards.map((c) => c.agent), SCREEN_AGENTS);
  const c = cards.find((card) => card.agent === "gemini");
  assert.equal(c.provider, "Google");
  assert.equal(c.meters[0].state, "warn");
  assert.equal(c.last, null);
  assert.equal(cards.find((card) => card.agent === "codex").meters.length, 0);
  assert.equal(isExecAgent("nope"), false);
  assert.equal(isExecAgent("agy"), true);
});

test("Claude card uses official 5h and weekly windows, never local 668% tokens", () => {
  const overview = { quota: [
    quota("claude", 3341168, 500000),
    { provider: "claude:plan", window: "5h", used: 5100, lim: 10000, ts: "2026-12-22T19:20:00Z", reset_at: "2026-12-22T21:40:00Z", available: true },
    { provider: "claude:plan", window: "weekly", used: 8400, lim: 10000, ts: "2026-12-22T19:20:00Z", reset_at: "2026-12-23T04:00:00Z", available: true },
  ] };
  const card = agentCards({ runs: [], overview, th: TH }).find((c) => c.agent === "claude");
  assert.deepEqual(card.meters.map((m) => m.label), ["Sessão · 5 horas", "Todos os modelos · Semanal"]);
  assert.deepEqual(card.meters.map((m) => m.row.pct), [51, 84]);
  assert.equal(card.meters.some((m) => m.row.metric === "tokens"), false);
  assert.equal(card.official, true);
});

test("Codex card keeps local meters and leaves official plan windows to the account panel", () => {
  const overview = { quota: [
    { provider: "codex:plan", window: "weekly", metric: "plan", used: 7300, lim: 10000, pct: 73, ts: "2026-12-23T22:28:04Z" },
    { provider: "codex:plan", window: "5h", metric: "plan", used: 900, lim: 10000, pct: 9, ts: "2026-12-23T22:28:04Z" },
    { provider: "codex:tokens", window: "monthly", metric: "tokens", used: 388000, lim: 1000000, pct: 38.8, ts: "2026-12-23T22:28:04Z" },
  ] };
  const card = agentCards({ runs: [], overview, th: TH }).find((c) => c.agent === "codex");
  assert.equal(card.meters.some((m) => m.row.metric === "plan" || String(m.row.provider).endsWith(":plan")), false);
  assert.equal(card.meters.some((m) => m.row.metric === "tokens"), true);
});

test("Claude card without official reading stays empty instead of local tokens", () => {
  const overview = { quota: [quota("claude", 3341168, 500000)] };
  const card = agentCards({ runs: [], overview, th: TH }).find((c) => c.agent === "claude");
  assert.equal(card.official, true);
  assert.equal(card.meters.every((m) => !m.row), true);
  assert.equal(card.meters.some((m) => m.row && m.row.metric === "tokens"), false);
});

test("monthly plan cycle restart comes from the measured row", () => {
  const overview = { quota: [
    { provider: "grok:plan", window: "monthly", used: 5286, lim: 10000, reset_at: "2026-12-26T22:27:54Z" },
    { provider: "grok:plan", window: "weekly", used: 120, lim: 10000, reset_at: "2026-12-22T22:27:54Z" },
  ] };
  const rows = quotaRows(overview);
  const monthly = rows.find((q) => q.window === "monthly");
  assert.equal(monthly.reset_at, "2026-12-26T22:27:54Z");
  assert.equal(cycleRestartLabel(monthly, "26/12/2026 19:27"), "Ciclo mensal reinicia em 26/12/2026 19:27");
  assert.equal(cycleRestartLabel({ ...monthly, reset_at: null }, ""), "Ciclo mensal sem data de reinício");
  assert.equal(cycleRestartLabel(rows.find((q) => q.window === "weekly"), "22/12/2026 19:27"), "");
});

test("topQuota and quotaRows", () => {
  const overview = { quota: [quota("claude", 30, 100), quota("codex", 60, 100), quota("gemini", 1, 999_999_999)] };
  assert.equal(topQuota(overview).agent, "codex");
  assert.equal(topQuota({}), null);
  assert.equal(quotaRows(overview)[0].pct, 30);
});

test("runTerms include aliases and state words", () => {
  const t = runTerms(run("codex", "failure", "2026-12-04T09:00:00Z", { project: "z-one" }));
  assert.ok(t.includes("openai") && t.includes("z-one") && t.includes("falha"));
});

test("unlimitedNumbers: OpenCode requests per window and free-limit hits; null without data", async () => {
  const { unlimitedNumbers, agentCards } = await import("../lib/agents-view.js");
  const overview = { quota: [
    { provider: "opencode:requests", window: "daily", used: 25, lim: 999999999 },
    { provider: "opencode:requests", window: "weekly", used: 1071, lim: 999999999 },
    { provider: "opencode:requests", window: "monthly", used: 581, lim: 999999999 },
    { provider: "opencode:free_hits", window: "daily", used: 2, lim: 999999999 },
    { provider: "opencode:tokens", window: "daily", used: 5, lim: 999999999 },
  ] };
  const card = agentCards({ runs: [], overview, th: null }).find((c) => c.agent === "opencode");
  assert.deepEqual(card.meters, []);
  assert.deepEqual(card.numbers.items.map((x) => [x.label, x.value]), [["Pedidos hoje", 25], ["Pedidos na semana", 1071], ["Pedidos no mês", 581]]);
  assert.equal(card.numbers.freeHits, 2);
  assert.equal(unlimitedNumbers(null), null);
});
