import { test } from "node:test";
import assert from "node:assert/strict";
import { askTask, ASK_AGENTS } from "../lib/agent-ask.js";

test("askTask: the request becomes a project task pointing at the file and section", () => {
  const t = askTask({ project: "bots", meta: { id: "bots.brainstorming", path: ".docs/brainstorming.md", title: "Brainstorming" }, section: "objetivos", sectionTitle: "Objetivos", request: "  Completar com metas mensuráveis  " });
  assert.equal(t.scope, "projeto");
  assert.equal(t.project, "bots");
  assert.equal(t.status, "aberta");
  assert.equal(t.title, "Atualizar Brainstorming: Completar com metas mensuráveis");
  assert.match(t.body, /\.docs\/brainstorming\.md/);
  assert.match(t.body, /Objetivos/);
  assert.match(t.body, /Completar com metas mensuráveis/);
  assert.match(t.body, /zk build/);
});

test("askTask: long requests are cut in the title, kept whole in the body", () => {
  const long = "x".repeat(300);
  const t = askTask({ project: "p", meta: { path: ".docs/a.md", title: "A" }, request: long });
  assert.ok(t.title.length <= 120);
  assert.ok(t.body.includes(long));
});

test("ASK_AGENTS starts with opencode", () => {
  assert.equal(ASK_AGENTS[0].value, "opencode");
});
