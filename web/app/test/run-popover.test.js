// Tests for the floating run popover (replaces full-screen modal for "Executar") and junior/padrao/senior tiers.
import test from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { DISPATCH_TIERS, dispatchBody } from "../lib/assign-ui.js";
import { openRunPopover } from "../lib/run-popover.js";

const walk = (n, out = []) => { if (n && n.nodeType === 1) { out.push(n); (n.childNodes || []).forEach((c) => walk(c, out)); } return out; };
const byTag = (root, tag) => walk(root).filter((n) => n.tagName === tag.toUpperCase());
const textOf = (n) => (!n ? "" : n.nodeType === 3 ? n.data : (n.childNodes || []).map(textOf).join(""));
const click = async (el) => { for (const fn of el.listeners.click || []) await fn({ currentTarget: el, target: el, preventDefault() {} }); };
const change = (el, v) => { el.value = v; for (const fn of el.listeners.change || []) fn({ target: el }); };

function setupBody() {
  installFakeDom();
  const body = document.createElement("body");
  document.body = body;
  return body;
}

test("DISPATCH_TIERS exposes junior, padrao, senior and dispatchBody normalizes legacy values", () => {
  assert.deepEqual(DISPATCH_TIERS, [
    { value: "junior", label: "júnior" },
    { value: "padrao", label: "padrão" },
    { value: "senior", label: "sênior" },
  ]);
  assert.deepEqual(dispatchBody("agy", "padrao"), { agent: "agy", tier: "padrao" });
  assert.deepEqual(dispatchBody("agy", "light"), { agent: "agy", tier: "junior" });
  assert.deepEqual(dispatchBody("agy", "heavy"), { agent: "agy", tier: "senior" });
  assert.deepEqual(dispatchBody("agy", ""), { agent: "agy", tier: "padrao" });
});

test("openRunPopover opens a compact floating popover (not a modal dialog) with Executar and Cancelar", async () => {
  setupBody();
  const got = [];
  const pop = openRunPopover({
    title: "Executar news-portal#24.01",
    agents: ["agy", "codex"],
    agent: "agy",
    tiersByAgent: { agy: { padrao: { model: "gemini-4-neon-medium", effort: "medium" }, senior: { model: "gemini-4-neon-high", effort: "high" } } },
    onSubmit: async (v) => { got.push(v); },
  });
  assert.notEqual(pop.tagName, "DIALOG");
  assert.equal(pop.getAttribute("role"), "dialog");
  const selects = byTag(pop, "select");
  assert.equal(selects.length, 2);
  assert.equal(selects[0].value, "agy");
  assert.equal(selects[1].value, "padrao");

  change(selects[1], "senior");
  assert.match(textOf(pop), /gemini-4-neon-high/);

  const go = byTag(pop, "button").find((b) => textOf(b) === "Executar");
  const cancel = byTag(pop, "button").find((b) => textOf(b) === "Cancelar");
  assert.ok(go && cancel);

  await click(go);
  assert.deepEqual(got, [{ agent: "agy", tier: "senior" }]);
  assert.equal(pop.parentNode, null);
});

test("openRunPopover Cancelar closes without submitting and errors keep popover open", async () => {
  setupBody();
  let calls = 0;
  const pop = openRunPopover({
    title: "Executar T",
    agents: ["agy"],
    agent: "agy",
    onSubmit: async () => { calls += 1; throw new Error("HTTP 409"); },
  });
  const go = byTag(pop, "button").find((b) => textOf(b) === "Executar");
  await click(go);
  assert.equal(calls, 1);
  assert.ok(pop.parentNode, "stays open on error");
  assert.match(textOf(pop), /HTTP 409/);

  const cancel = byTag(pop, "button").find((b) => textOf(b) === "Cancelar");
  await click(cancel);
  assert.equal(pop.parentNode, null);
});
