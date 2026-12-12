import test, { beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { promptGroups, promptCount, promptsView, PROMPT_RULE } from "../lib/prompts-ui.js";
import { routeTabs } from "../lib/ui.js";
import { parseHash } from "../lib/router.js";
import { byTag, byClass } from "./kn-helpers.js";

beforeEach(() => installFakeDom());

const DATA = { groups: [
  { project: "news-portal", name: "News Portal", prompts: [{ id: "news-portal.malice-triagem", title: "Prompt de triagem", summary: "Critérios", status: "stable", sections: 0, updated: "2026-12-12", path: ".docs/malice-triagem.md" }] },
  { project: "z-cockpit", name: "z-cockpit", prompts: [{ id: "cockpit.prompts-despacho", title: "Prompts de despacho de tarefa", summary: "", status: "stable", sections: 0, updated: "2026-12-12", path: ".docs/prompts-despacho.md" }] },
] };

test("count and groups tolerate a missing or odd answer", () => {
  assert.equal(promptCount(DATA), 2);
  assert.deepEqual(promptGroups(null), []);
  assert.equal(promptCount({ groups: "x" }), 0);
});

test("one panel per project, each prompt links to its doc in Conhecimento", () => {
  const root = promptsView(DATA);
  const text = root.textContent;
  assert.ok(text.includes(PROMPT_RULE) && text.includes("Prompts de News Portal") && text.includes("Prompts de z-cockpit"));
  const hrefs = byTag(root, "a").map((a) => a.getAttribute("href"));
  assert.ok(hrefs.includes("#/conhecimento/news-portal.malice-triagem?projeto=news-portal"));
  assert.ok(hrefs.includes("#/conhecimento/cockpit.prompts-despacho"));
  assert.ok(hrefs.includes("#/portfolio/news-portal"));
});

test("no prompts: an empty state, not a blank screen", () => {
  assert.ok(promptsView({ groups: [] }).textContent.includes("Nenhum projeto tem prompt ainda."));
});

test("routeTabs: ZUI tablist, selected tab follows the route, anchors keep the address", () => {
  const tabs = [{ id: null, label: "Tarefas", href: "#/tarefas", count: 3 }, { id: "prompts", label: "Prompts", href: "#/tarefas/prompts", count: 2 }];
  const el = routeTabs({ label: "Abas de Tarefas", tabs, active: "prompts", panelId: "p" });
  assert.equal(el.getAttribute("role"), "tablist");
  assert.ok(el.getAttribute("class").split(" ").includes("z-tabs"));
  const [a, b] = byTag(el, "a");
  assert.deepEqual([a.getAttribute("aria-selected"), b.getAttribute("aria-selected")], ["false", "true"]);
  assert.deepEqual([a.getAttribute("tabindex"), b.getAttribute("tabindex")], ["-1", "0"]);
  assert.equal(b.getAttribute("href"), "#/tarefas/prompts");
  assert.equal(b.getAttribute("role"), "tab");
  assert.ok(b.getAttribute("class").includes("z-tabs__tab"));
  assert.equal(a.getAttribute("aria-controls"), "p");
});

test("the Prompts tab is a section of the route", () => {
  assert.equal(parseHash("#/tarefas/prompts").section, "prompts");
});
