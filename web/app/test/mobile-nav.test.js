import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { installFakeDom } from "./fake-dom.js";
import { h } from "../lib/dom.js";
import { initMobileNav } from "../lib/mobile-nav.js";

const APP_DIR = join(dirname(fileURLToPath(import.meta.url)), "..");

beforeEach(() => installFakeDom());

test("initMobileNav: toggles drawer open/closed, closes on link click and Escape", () => {
  const link = h("a", { href: "#/tarefas" }, "Tarefas");
  const nav = h("nav", { id: "app-nav", class: "app-nav" }, link);
  const toggle = h("button", { type: "button", id: "nav-toggle", "aria-expanded": "false", "aria-controls": "app-nav" }, "Menu");
  const side = h("aside", { class: "app-side" }, toggle, nav);

  const ctrl = initMobileNav(side, toggle, nav);
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  assert.equal(side.getAttribute("data-nav-open"), null);

  toggle.dispatch("click");
  assert.equal(toggle.getAttribute("aria-expanded"), "true");
  assert.equal(side.getAttribute("data-nav-open"), "true");

  // clicking a link closes the drawer
  for (const fn of nav.listeners.click || []) fn({ type: "click", target: { closest: (sel) => (sel === "a" ? link : null) } });
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  assert.equal(side.getAttribute("data-nav-open"), null);

  // open again, then Escape closes it
  toggle.dispatch("click");
  assert.equal(side.getAttribute("data-nav-open"), "true");
  for (const fn of side.listeners.keydown || []) fn({ type: "keydown", key: "Escape" });
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  assert.equal(side.getAttribute("data-nav-open"), null);

  // ctrl.close() is idempotent
  toggle.dispatch("click");
  ctrl.close();
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
});

test("index.html and app.css: mobile grid-template-rows, collapsible nav, and table wrapping rules", () => {
  const html = readFileSync(join(APP_DIR, "index.html"), "utf8");
  assert.match(html, /id="nav-toggle"/);
  assert.match(html, /aria-expanded="false"/);
  assert.match(html, /aria-controls="app-nav"/);

  const css = readFileSync(join(APP_DIR, "app.css"), "utf8");
  assert.match(css, /@media\s*\(max-width:\s*900px\)\s*\{[\s\S]*?grid-template-rows:\s*auto\s+1fr;/);
  assert.match(css, /\.app-md__table\s*\{[^}]*width:\s*100%;/);
  assert.match(css, /\.app-md__table\s+th,\s*\.app-md__table\s+td\s*\{[^}]*overflow-wrap:\s*anywhere;/);
  assert.match(css, /\.app-md__table\s+th,\s*\.app-md__table\s+td\s*\{[^}]*word-break:\s*break-word;/);
  // cell wrapping comes from the zui (.z-table th/td); app.css must not declare it again
  assert.doesNotMatch(css, /^\.z-table(\s+(th|td))?(,\s*\.z-table\s+(th|td))?\s*\{[^}]*(white-space|overflow-wrap|width:\s*100%)/m);
});
