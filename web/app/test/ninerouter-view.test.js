import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parseHash } from "../lib/router.js";
import { installFakeDom } from "./fake-dom.js";
import {
  createRouterView, comboBody, providerBody, applySuggestion,
  filterCombos, filterProviders, filterModels, filterSuggestions,
  buildTopByProvider, filterTopByProvider, testableModels, runBatchModelTests,
} from "../views/ninerouter.js";

test("9Router is reachable from the menu and its tabs have direct links", () => {
  const index = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  assert.match(index, /href="#\/9router"[^>]*data-route="9router"/);
  for (const tab of ["combos", "provedores", "modelos", "radar", "top3"]) {
    const route = parseHash(`#/9router/${tab}`);
    assert.equal(route.name, "9router");
    assert.equal(route.section, tab);
  }
  assert.equal(parseHash("#/9router/desconhecida").section, null);
});

const config = {
  connected: true,
  combos: [{ id: "opencode", name: "OpenCode", models: ["cf/first", "alt/second"], auto: false, task: "coding", revision: "r1" }],
  providers: [{ id: "cf-1", name: "Cloudflare", provider: "cloudflare-ai", enabled: true, has_token: true, checks: true, can_check: true }],
  models: [{ id: "cf/first", name: "Primeiro", provider: "cloudflare-ai", checked: true, last_test: "2026-12-16T12:00:00Z" }],
  suggestions: [{ model: "alt/second", rank: 2, combo_id: "opencode", reason: "Pontuação semelhante" }],
  alerts: [{ title: "Falha persistente", message: "Verifique o combo OpenCode", level: "warn" }],
  policy: { failure_days: 2, max_score_gap: 10, checked_hours: 24 },
};

function descendants(el) { return [el, ...el.children.flatMap(descendants)]; }

test("dashboard and Radar show server alerts, ranking and automatic policy", () => {
  installFakeDom();
  const view = createRouterView(() => {});
  const r = { router: { ok: true, data: config } };
  const dashboard = view.render(r, {}, {});
  assert.match(dashboard.textContent, /Falha persistente/);
  assert.match(dashboard.textContent, /Verifique o combo OpenCode/);
  assert.doesNotMatch(dashboard.textContent, /alt\/second/);
  const radar = view.render(r, { section: "radar" }, {});
  assert.match(radar.textContent, /Huggin Radar/);
  assert.match(radar.textContent, /alt\/second/);
  assert.match(radar.textContent, /Pontuação semelhante/);
  assert.match(radar.textContent, /2 dias/);
});

test("a disconnected snapshot offers connection while keeping management controls hidden", () => {
  installFakeDom();
  const view = createRouterView(() => {});
  const node = view.render({ router: { ok: true, data: { connected: false, detail: "Sessão expirada", radar_url: "https://example.org/radar" } } }, { section: "combos" }, {});
  assert.match(node.textContent, /Sessão expirada/);
  assert.match(node.textContent, /senha do painel/);
  assert.match(node.textContent, /Conectar/);
  assert.doesNotMatch(node.textContent, /Novo combo/);
  assert.ok(descendants(node).some((el) => el.getAttribute("href") === "https://example.org/radar"));
});

test("combo save preserves model order and sends opt-in with optimistic revision", () => {
  const values = { name: " OpenCode ", models: "alt/second\n\n cf/first ", auto: true, task: "coding" };
  const body = { name: "OpenCode", models: ["alt/second", "cf/first"], auto: true, task: "coding" };
  assert.deepEqual(comboBody(values), body);
  assert.deepEqual(comboBody(values, config.combos[0]), { ...body, revision: "r1" });
});

test("Radar suggestion prepares a draft without duplicating or displacing another model", () => {
  const original = ["cf/first", "alt/second"];
  assert.deepEqual(applySuggestion(original, { model: "alt/new", replace: "cf/first" }), ["alt/new", "alt/second"]);
  assert.deepEqual(applySuggestion(original, { model: "alt/second", replace: "cf/first" }), original);
  assert.deepEqual(applySuggestion(original, { model: "alt/new", replace: "gone" }), original);
  assert.deepEqual(applySuggestion(original, { model: "alt/new" }), [...original, "alt/new"]);
  assert.deepEqual(original, ["cf/first", "alt/second"]);
});

test("a model test sends the selected model and reports measured latency", async () => {
  installFakeDom();
  const calls = [];
  const notices = [];
  const view = createRouterView(async (...args) => { calls.push(args); return { ok: true, checked: true, latency_ms: 140 }; });
  const ctx = { notify: (...args) => notices.push(args), reload() {} };
  const node = view.render({ router: { ok: true, data: config } }, { section: "modelos" }, ctx);
  const testButton = descendants(node).find((el) => el.textContent === "Testar" && el.tagName === "BUTTON");
  assert.ok(testButton);
  await testButton.listeners.click[0]({ currentTarget: testButton });
  assert.deepEqual(calls, [["9router/models/test", { method: "POST", body: { model: "cf/first" }, redirectOn401: false }]]);
  assert.match(notices[0].join(" "), /140 ms/);
});

test("Cloudflare creation includes its account ID and other providers omit it", () => {
  const values = { name: " Conta ", token: " fixture-token ", account_id: " fixture-account " };
  const body = { name: "Conta", token: "fixture-token" };
  assert.deepEqual(providerBody({ ...values, provider: "cloudflare-ai" }), { ...body, provider: "cloudflare-ai", account_id: "fixture-account" });
  assert.deepEqual(providerBody({ ...values, provider: "openrouter" }), { ...body, provider: "openrouter" });
});

test("previous successful tests keep their outcome after freshness expires", () => {
  installFakeDom();
  const view = createRouterView(() => {});
  const data = { ...config, models: [{ ...config.models[0], checked: false, status: "ok", eligible: false }] };
  const node = view.render({ router: { ok: true, data } }, { section: "modelos" }, {});
  assert.match(node.textContent, /Aprovado/);
  assert.doesNotMatch(node.textContent, /Falhou/);
  assert.ok(!descendants(node).some((el) => el.textContent === "Testar" && el.tagName === "BUTTON"));
});

test("filterCombos filters by task, auto replacement and provider in combo models", () => {
  const combos = [
    { id: "c1", name: "Code", task: "coding", auto: true, models: ["cf/first", "groq/a"] },
    { id: "c2", name: "Think", task: "reasoning", auto: false, models: ["or/b"] },
  ];
  const models = [
    { id: "cf/first", provider: "cloudflare-ai" },
    { id: "groq/a", provider: "groq" },
    { id: "or/b", provider: "openrouter" },
  ];
  assert.deepEqual(filterCombos(combos, models, { task: "reasoning" }).map((c) => c.id), ["c2"]);
  assert.deepEqual(filterCombos(combos, models, { auto: "on" }).map((c) => c.id), ["c1"]);
  assert.deepEqual(filterCombos(combos, models, { provider: "groq" }).map((c) => c.id), ["c1"]);
});

test("filterProviders filters by provider type, enabled state, checks and token", () => {
  const provs = [
    { id: "1", provider: "groq", enabled: true, checks: true, has_token: true },
    { id: "2", provider: "openrouter", enabled: false, checks: false, has_token: false },
  ];
  assert.deepEqual(filterProviders(provs, { provider: "groq" }).map((p) => p.id), ["1"]);
  assert.deepEqual(filterProviders(provs, { state: "inactive" }).map((p) => p.id), ["2"]);
  assert.deepEqual(filterProviders(provs, { checks: "on", token: "ok" }).map((p) => p.id), ["1"]);
  assert.deepEqual(filterProviders(provs, { token: "missing" }).map((p) => p.id), ["2"]);
});

test("filterModels filters by combo membership, specific combo, provider, test status and eligibility", () => {
  const combos = [{ id: "c1", name: "Code", models: ["cf/first"] }];
  const models = [
    { id: "cf/first", provider: "cloudflare-ai", checked: true, last_test: "2026-12-16T12:00:00Z", eligible: true },
    { id: "groq/free", provider: "groq", checked: false, last_test: null, eligible: true },
    { id: "or/bad", provider: "openrouter", checked: false, last_test: "2026-12-10T12:00:00Z", eligible: false },
  ];
  assert.deepEqual(filterModels(models, combos, { combo: "c1" }).map((m) => m.id), ["cf/first"]);
  assert.deepEqual(filterModels(models, combos, { combo: "__out" }).map((m) => m.id), ["groq/free", "or/bad"]);
  assert.deepEqual(filterModels(models, combos, { provider: "groq" }).map((m) => m.id), ["groq/free"]);
  assert.deepEqual(filterModels(models, combos, { test: "ok" }).map((m) => m.id), ["cf/first"]);
  assert.deepEqual(filterModels(models, combos, { test: "none" }).map((m) => m.id), ["groq/free"]);
  assert.deepEqual(filterModels(models, combos, { test: "issue", eligible: "no" }).map((m) => m.id), ["or/bad"]);
});

test("filterSuggestions filters Huggin Radar by combo, kind, actionability, top rank and provider", () => {
  const combos = [{ id: "c1", name: "Code", models: ["cf/first", "alt/existing"] }];
  const suggestions = [
    { model: "groq/new", rank: 3, combo_id: "c1", replace: "cf/first" },
    { model: "alt/existing", rank: 2, combo_id: "c1" },
    { model: "or/other", rank: 15, combo_id: "c1" },
  ];
  assert.deepEqual(filterSuggestions(suggestions, combos, { kind: "replace" }).map((s) => s.model), ["groq/new"]);
  assert.deepEqual(filterSuggestions(suggestions, combos, { actionable: "yes" }).map((s) => s.model), ["groq/new", "or/other"]);
  assert.deepEqual(filterSuggestions(suggestions, combos, { top: "5" }).map((s) => s.model), ["groq/new", "alt/existing"]);
  assert.deepEqual(filterSuggestions(suggestions, combos, { provider: "or" }).map((s) => s.model), ["or/other"]);
});

test("filterSuggestions filters Huggin Radar by ranking type (task) and buildTopByProvider ranks top 3 per provider/task", () => {
  const combos = [
    { id: "c1", name: "Code", task: "coding", models: [] },
    { id: "c2", name: "Think", task: "reasoning", models: [] },
  ];
  const suggestions = [
    { model: "groq/m4", rank: 8, combo_id: "c1", task: "coding", provider: "groq" },
    { model: "groq/m1", rank: 2, combo_id: "c1", task: "coding", provider: "groq" },
    { model: "groq/m3", rank: 5, combo_id: "c1", task: "coding", provider: "groq" },
    { model: "groq/m2", rank: 3, combo_id: "c1", task: "coding", provider: "groq" },
    { model: "or/r1", rank: 1, combo_id: "c2", task: "reasoning", provider: "openrouter" },
    { model: "cf/t1", rank: 1, combo_id: "c1", task: "text", provider: "cloudflare-ai" },
    { model: "cf/rp1", rank: 1, combo_id: "c1", task: "roleplay", provider: "cloudflare-ai" },
  ];
  assert.deepEqual(filterSuggestions(suggestions, combos, { task: "reasoning" }).map((s) => s.model), ["or/r1"]);
  assert.deepEqual(filterSuggestions(suggestions, combos, { task: "text" }).map((s) => s.model), ["cf/t1"]);
  assert.deepEqual(filterSuggestions(suggestions, combos, { task: "roleplay" }).map((s) => s.model), ["cf/rp1"]);
  assert.equal(filterSuggestions(suggestions, combos, { task: "coding" }).length, 4);

  const top3 = buildTopByProvider({ combos, suggestions, models: [{ id: "groq/m1", checked: true }] }, 3);
  const groqCoding = filterTopByProvider(top3, { task: "coding", provider: "groq" });
  assert.deepEqual(groqCoding.map((r) => [r.provider_rank, r.model]), [[1, "groq/m1"], [2, "groq/m2"], [3, "groq/m3"]]);
  assert.deepEqual(filterTopByProvider(top3, { checked: "ok" }).map((r) => r.model), ["groq/m1"]);
});

test("testableModels and runBatchModelTests test eligible models sequentially and mark pass/fail", async () => {
  const providers = [{ id: "cf-1", provider: "cloudflare-ai", enabled: true, checks: true }];
  const models = [
    { id: "cf/ok", provider: "cloudflare-ai", eligible: true },
    { id: "cf/fail", provider: "cloudflare-ai", eligible: true },
    { id: "cf/skip", provider: "cloudflare-ai", eligible: false },
    { id: "groq/nocheck", provider: "groq", eligible: true },
  ];
  const queue = testableModels(models, providers);
  assert.deepEqual(queue.map((m) => m.id), ["cf/ok", "cf/fail"]);

  const res = await runBatchModelTests({
    models: queue,
    enabledProviders: providers,
    delayMs: 0,
    send: async (_path, _method, body) => (body.model === "cf/ok" ? { ok: true, status: "ok" } : { ok: false, status: "quota" }),
  });
  assert.deepEqual(res, { tested: 2, ok: 1, failed: 1, cancelled: false });
  assert.equal(models[0].checked, true);
  assert.equal(models[1].checked, false);
  assert.equal(models[1].status, "quota");
});
