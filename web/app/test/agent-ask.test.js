import { test } from "node:test";
import "./registry-fixture.js"; // the shared agent lists come from the registry
import assert from "node:assert/strict";
import { ASK_AGENTS, askTask, docContext, projectContext, placeholderFor, validateAsk } from "../lib/agent-ask.js";

const DOC = { project: "bots", meta: { id: "bots.brainstorming", path: ".docs/brainstorming.md", title: "Brainstorming" }, section: "objetivos", sectionTitle: "Objetivos", href: "#/conhecimento/bots.brainstorming?projeto=bots" };

test("ASK_AGENTS includes MALICE and starts with opencode", () => {
  assert.equal(ASK_AGENTS[0].value, "opencode");
  assert.ok(ASK_AGENTS.some((a) => a.value === "malice" && a.label === "MALICE"));
});

test("docContext: screen, project, document, section and path, each one removable", () => {
  const c = docContext(DOC);
  assert.equal(c.project, "bots");
  assert.equal(c.docHref, DOC.href);
  assert.deepEqual(c.items.map((i) => i.key), ["tela", "projeto", "documento", "secao", "caminho"]);
  assert.equal(docContext({ ...DOC, section: null }).items.some((i) => i.key === "secao"), false);
});

test("askTask: the request and the kept context become the task", () => {
  const c = docContext(DOC);
  const t = askTask({ context: c, items: c.items, agent: "malice", request: "  Completar com metas mensuráveis  " });
  assert.equal(t.scope, "projeto");
  assert.equal(t.project, "bots");
  assert.equal(t.assigned_to, "malice");
  assert.equal(t.title, "Brainstorming: Completar com metas mensuráveis");
  for (const piece of [/\.docs\/brainstorming\.md/, /Objetivos/, /Completar com metas mensuráveis/, /zk build/]) assert.match(t.body, piece);
  const without = askTask({ context: c, items: c.items.filter((i) => i.key !== "secao"), agent: "codex", request: "revisar" });
  assert.doesNotMatch(without.body, /Objetivos/);
});

test("askTask: from the project page it is about the project; long requests are cut only in the title", () => {
  const c = projectContext({ slug: "bots", name: "Bots" });
  const long = "x".repeat(300);
  const t = askTask({ context: c, items: c.items, agent: "opencode", request: long });
  assert.ok(t.title.length <= 120);
  assert.ok(t.body.includes(long));
  assert.doesNotMatch(t.body, /zk build/);
});

test("placeholderFor: the example follows where it was opened", () => {
  assert.notEqual(placeholderFor(docContext(DOC)), placeholderFor(projectContext({ slug: "b" })));
});

test("validateAsk: text always; date and time in the future only when scheduling", () => {
  const now = new Date("2026-12-08T12:00:00").getTime();
  assert.ok(validateAsk({ request: "oi", mode: "now" }, now).request);
  assert.deepEqual(validateAsk({ request: "revisar isto", mode: "now", when: "" }, now), {});
  assert.ok(validateAsk({ request: "revisar isto", mode: "schedule", when: "" }, now).when);
  assert.ok(validateAsk({ request: "revisar isto", mode: "schedule", when: "2026-12-08T11:00" }, now).when);
  assert.ok(validateAsk({ request: "revisar isto", mode: "schedule", when: "2027-06-01T10:00" }, now).when);
  assert.deepEqual(validateAsk({ request: "revisar isto", mode: "schedule", when: "2026-12-09T08:00" }, now), {});
});
