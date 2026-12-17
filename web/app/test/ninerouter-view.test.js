import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parseHash } from "../lib/router.js";
import { installFakeDom } from "./fake-dom.js";
import { createRouterView, comboBody, providerBody, applySuggestion } from "../views/ninerouter.js";

test("9Router is reachable from the menu and its tabs have direct links", () => {
  const index = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  assert.match(index, /href="#\/9router"[^>]*data-route="9router"/);
  for (const tab of ["combos", "provedores", "modelos", "radar"]) {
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
