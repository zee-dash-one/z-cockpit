import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { byClass } from "./kn-helpers.js";
import { h } from "../lib/dom.js";
import { leaveForNavigation, FADE_MS } from "../lib/kn-nav.js";

beforeEach(() => installFakeDom());

const route = (slug, extra = {}) => ({ name: "conhecimento", section: null, slug, params: {}, ...extra });
const screen = () => h("div", null, h("div", { class: "app-kn-window" }, h("article", { class: "app-kn-reader" }, h("header", { class: "app-kn-bar" }), h("div", { class: "app-kn-scroll" }, "texto velho"))));
const waits = [];
const wait = (ms) => { waits.push(ms); return Promise.resolve(); };

test("changing section keeps the window: old text fades out, loader in the middle, new text fades in", async () => {
  const old = screen();
  const nav = leaveForNavigation(route("a"), route("a", { params: { secao: "x" } }), old, { wait });
  assert.ok(nav, "the screen is kept, no full loading page");
  assert.equal(byClass(old, "app-kn-scroll")[0].getAttribute("data-fade"), "out");
  assert.equal(byClass(old, "app-kn-loader").length, 1);
  assert.equal(byClass(old, "app-kn-bar").length, 1, "title bar stays");
  await nav.ready;
  assert.equal(waits.at(-1), FADE_MS);
  const next = screen();
  nav.enter(next);
  assert.equal(byClass(next, "app-kn-scroll")[0].getAttribute("data-fade"), "in");
  assert.equal(byClass(next, "app-kn-loader").length, 0);
});

test("a second click while loading does not stack loaders", () => {
  const old = screen();
  leaveForNavigation(route("a"), route("b"), old, { wait });
  leaveForNavigation(route("a"), route("c"), old, { wait });
  assert.equal(byClass(old, "app-kn-loader").length, 1);
});

test("opening from the list and closing back to it also keep the screen", () => {
  const list = h("div", null, "lista");
  const opening = leaveForNavigation(route(null), route("a"), list, { wait });
  assert.equal(byClass(list, "app-kn-loader").length, 1);
  const win = screen();
  opening.enter(win);
  assert.equal(byClass(win, "app-kn-window")[0].getAttribute("data-fade"), "in");
  const shown = screen();
  const closing = leaveForNavigation(route("a"), route(null), shown, { wait });
  assert.equal(byClass(shown, "app-kn-window")[0].getAttribute("data-fade"), "out");
  assert.ok(closing);
});

test("other tabs, other screens and a plain list redraw are left to the app", () => {
  assert.equal(leaveForNavigation(route(null), route(null, { section: "eventos" }), screen(), { wait }), null);
  assert.equal(leaveForNavigation(route(null), route(null), h("div", null), { wait }), null);
  assert.equal(leaveForNavigation({ name: "hoje" }, route("a"), screen(), { wait }), null);
});
