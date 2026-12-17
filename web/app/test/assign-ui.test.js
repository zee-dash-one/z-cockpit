import { test, beforeEach } from "node:test";
import "./registry-fixture.js"; // the shared agent lists come from the registry
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { agentSlugs, orderAgents, assignBody, templateTask, agentMenu, assignInline, LAST_KEY, dispatchBody, dispatchOffered, requestDispatch } from "../lib/assign-ui.js";
import { TASK_TEMPLATES } from "../lib/task-templates.js";
import { taskCreateBody, taskPatchBody } from "../lib/forms.js";
import { h } from "../lib/dom.js";

installFakeDom();
const mem = new Map();
globalThis.sessionStorage = { getItem: (k) => (mem.has(k) ? mem.get(k) : null), setItem: (k, v) => mem.set(k, String(v)), removeItem: (k) => mem.delete(k) };
beforeEach(() => mem.clear());

const fix = (n) => { if (n.tagName === "BUTTON") n.removeAttribute ||= (k) => n.attributes.delete(k); return n; };
const walk = (n, out = []) => { out.push(n); for (const c of n.childNodes || []) walk(c, out); return out; };
const labels = (menu) => walk(menu).filter((n) => n.tagName === "BUTTON").map((b) => b.textContent);

test("agentSlugs: executable agents plus active ones, no duplicates, revoked skipped", () => {
  assert.deepEqual(agentSlugs([{ slug: "codex" }, { slug: "zeta" }, { slug: "old", revoked_at: "2026-01-01" }]), ["claude", "codex", "gemini", "opencode", "agy", "malice", "grok", "zeta"]);
  assert.deepEqual(agentSlugs(), ["claude", "codex", "gemini", "opencode", "agy", "malice", "grok"]);
});

test("orderAgents: last used first, no duplicates, unknown last ignored", () => {
  assert.deepEqual(orderAgents(["a", "b", "c", "b"], "c"), ["c", "a", "b"]);
  assert.deepEqual(orderAgents(["a", "b"], "zzz"), ["a", "b"]);
});

test("agentMenu: last used first, Ninguém last, summary text", () => {
  mem.set(LAST_KEY, "gemini");
  const m = agentMenu({ agents: ["claude", "codex", "gemini"], current: null, onPick() {} });
  assert.deepEqual(labels(m), ["gemini", "claude", "codex", "Ninguém"]);
  assert.equal(walk(m).find((n) => n.tagName === "SUMMARY").textContent, "Atribuir");
  assert.equal(walk(agentMenu({ agents: ["claude"], current: "claude", onPick() {} })).find((n) => n.tagName === "SUMMARY").textContent, "Atribuída a claude");
});

test("assignBody: only assigned_to; Ninguém is null", () => {
  assert.deepEqual(assignBody("codex"), { assigned_to: "codex" });
  assert.deepEqual(assignBody(null), { assigned_to: null });
  assert.deepEqual(Object.keys(assignBody("x")), ["assigned_to"]);
});

test("assignInline: PATCH tasks/{id} with only assigned_to, then toast and reload; Ninguém sends null", async () => {
  const calls = []; const notes = []; let reloads = 0;
  const ctx = { api: async (path, opts) => { calls.push([path, opts]); return {}; }, notify: (...a) => notes.push(a), reload: () => { reloads++; } };
  const m = assignInline(ctx, { id: 7, title: "T" }, ["claude", "codex"]);
  const btns = walk(m).filter((n) => n.tagName === "BUTTON").map(fix);
  await btns[1].listeners.click[0]({ currentTarget: btns[1] });
  await btns.at(-1).listeners.click[0]({ currentTarget: btns.at(-1) });
  assert.deepEqual(calls[0], ["tasks/7", { method: "PATCH", body: { assigned_to: "codex" } }]);
  assert.deepEqual(calls[1], ["tasks/7", { method: "PATCH", body: { assigned_to: null } }]);
  assert.equal(mem.get(LAST_KEY), "codex");
  assert.equal(reloads, 2);
  assert.equal(notes[0][0], "ok");
});

test("assignInline: API failure shows a fail toast and does not reload", async () => {
  const notes = []; let reloads = 0;
  const ctx = { api: async () => { throw Object.assign(new Error("x"), { status: 422, detail: "agente desconhecido" }); }, notify: (...a) => notes.push(a), reload: () => { reloads++; } };
  const btn = walk(assignInline(ctx, { id: 1, title: "T" }, ["claude"])).find((n) => n.tagName === "BUTTON");
  fix(btn);
  await btn.listeners.click[0]({ currentTarget: btn });
  assert.equal(notes[0][0], "fail");
  assert.equal(reloads, 0);
});

test("templates: fixed list, expected titles, blank has none; typed title wins", () => {
  assert.deepEqual(TASK_TEMPLATES.map((t) => t.title), ["Revisar segurança (somente leitura)", "Corrigir testes falhando", "Atualizar documentação", "Triagem das tarefas abertas", ""]);
  assert.deepEqual(templateTask("testes"), { title: "Corrigir testes falhando", body: TASK_TEMPLATES[1].body });
  assert.equal(templateTask("testes", "  Meu título ").title, "Meu título");
  assert.deepEqual(templateTask("branco", ""), { title: "", body: "" });
});

test("new task body carries assigned_to; PATCH only when it changed", () => {
  const b = taskCreateBody({ scope: "projeto", project: "p", title: "Abc", status: "aberta", assigned_to: "codex" });
  assert.equal(b.assigned_to, "codex");
  assert.equal("assigned_to" in taskCreateBody({ scope: "projeto", project: "p", title: "Abc", status: "aberta" }), false);
  const orig = { title: "Abc", body: "", status: "aberta", assigned_to: "codex" };
  const v = { title: "Abc", body: "", status: "aberta", priority: "", depends_on: "" };
  assert.deepEqual(taskPatchBody(orig, v), {});
  assert.deepEqual(taskPatchBody(orig, { ...v, assigned_to: "" }), { assigned_to: null });
  assert.deepEqual(taskPatchBody(orig, { ...v, assigned_to: "codex" }), {});
});

test("hostile title stays text in the menu label", () => {
  const evil = "<img src=x onerror=alert(1)>";
  const m = assignInline({ api() {}, notify() {}, reload() {} }, { id: 1, title: evil, assigned_to: evil }, ["claude"]);
  const summary = walk(m).find((n) => n.tagName === "SUMMARY");
  assert.equal(summary.textContent, `Atribuída a ${evil}`);
  assert.equal(walk(m).some((n) => n.tagName === "IMG"), false);
  assert.ok(h);
});

const mkCtx = (fail) => { const calls = []; const notes = [];
  return { calls, notes, api: async (path, opts) => { calls.push([path, opts]); if (fail) throw Object.assign(new Error("x"), { status: 409, detail: "tarefa proposta" }); return {}; }, notify: (...a) => notes.push(a) }; };

test("dispatch: body is exactly { agent, tier }, posted to tasks/{id}/dispatch", async () => {
  const c = mkCtx();
  assert.deepEqual(Object.keys(dispatchBody("codex", "heavy")).sort(), ["agent", "tier"]);
  assert.equal(await requestDispatch(c, c.api, 7, { dispatch: true, agent: "codex", tier: "heavy" }), true);
  assert.deepEqual(c.calls, [["tasks/7/dispatch", { method: "POST", body: { agent: "codex", tier: "senior" } }]]);
  assert.equal(c.notes[0][0], "ok");
  assert.equal(c.notes[0][1], "Pedido enviado.");
  const link = walk(c.notes[0][2]).find((n) => n.tagName === "A");
  assert.equal(link.getAttribute("href"), "#/agentes/fila");
});

test("dispatch: unticked box does not call dispatch; non-executable agent neither", async () => {
  const c = mkCtx();
  assert.equal(await requestDispatch(c, c.api, 7, { dispatch: false, agent: "codex", tier: "light" }), false);
  assert.equal(await requestDispatch(c, c.api, 7, { dispatch: true, agent: "zeta", tier: "light" }), false);
  assert.equal(c.calls.length, 0);
});

test("dispatch: box offered only for executable agents", () => {
  for (const a of ["claude", "codex", "gemini", "opencode", "agy"]) assert.equal(dispatchOffered(a), true);
  assert.equal(dispatchOffered("zeta"), false);
  assert.equal(dispatchOffered(""), false);
});

test("dispatch: server error becomes a fail alert that says the assignment stays", async () => {
  const c = mkCtx(true);
  await requestDispatch(c, c.api, 3, { dispatch: true, agent: "claude", tier: "light" });
  assert.equal(c.notes[0][0], "fail");
  assert.match(c.notes[0][2], /atribuição já foi gravada/);
  assert.match(c.notes[0][2], /tarefa proposta/);
});

test("dispatchOffered: MALICE can be asked to run too", async () => {
  const { dispatchOffered } = await import("../lib/assign-ui.js");
  assert.equal(dispatchOffered("malice"), true);
  assert.equal(dispatchOffered("zeta"), false);
});

import { canRun, runAgentDefault } from "../lib/assign-ui.js";
test("canRun: only open tasks; runAgentDefault prefers the assignee, then the last one", () => {
  assert.equal(canRun({ status: "aberta" }), true);
  assert.equal(canRun({ status: "feita" }), false);
  assert.equal(runAgentDefault({ assigned_to: "claude" }, ["opencode", "claude"], "opencode"), "claude");
  assert.equal(runAgentDefault({ assigned_to: "ninguem" }, ["opencode", "claude"], "claude"), "claude");
  assert.equal(runAgentDefault({}, ["opencode", "claude"]), "opencode");
});
