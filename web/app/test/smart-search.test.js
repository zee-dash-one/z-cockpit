import test from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { normalize, tokenMatchesTerm, matchItem, filterList, highlightParts, makeViewStore, installSlashShortcut, searchBox, AGENT_ALIASES } from "../lib/smart-search.js";

test("normalize strips accents and case", () => {
  assert.equal(normalize("Atenção CRÍTICO"), "atencao critico");
});

test("typo of one letter only in terms of 4+ letters", () => {
  assert.ok(tokenMatchesTerm("semanl", "semanal"));
  assert.ok(!tokenMatchesTerm("dai", "day"));
  assert.ok(!tokenMatchesTerm("oi", "ok"));
});

test("swap of neighbours counts as one error", () => {
  assert.ok(tokenMatchesTerm("claued", "claude"));
  assert.ok(tokenMatchesTerm("semnaal".replace("nn", "mn"), "semanal") || tokenMatchesTerm("smeanal", "semanal"));
});

test("AND between tokens", () => {
  const items = [{ n: "claude semanal" }, { n: "claude diaria" }, { n: "codex semanal" }];
  const terms = (i) => i.n.split(" ");
  assert.deepEqual(filterList(items, "claude semanal", terms), [items[0]]);
  assert.equal(filterList(items, "", terms), items);
  assert.ok(matchItem(items[1], "clau dia", terms));
});

test("highlight positions are right with accents", () => {
  const parts = highlightParts("Atenção ao limite", "atencao");
  assert.deepEqual(parts.filter((p) => p.hit).map((p) => p.text), ["Atenção"]);
  assert.equal(parts.map((p) => p.text).join(""), "Atenção ao limite");
});

test("makeViewStore tolerates throwing storage and broken JSON", () => {
  const vs = makeViewStore("k", { q: "", open: [] });
  const bad = { getItem: () => { throw new Error("x"); }, setItem: () => { throw new Error("y"); } };
  assert.deepEqual(vs.load(bad), { q: "", open: [] });
  assert.doesNotThrow(() => vs.save(bad, { q: "a" }));
  assert.deepEqual(vs.load({ getItem: () => "{broken" }), { q: "", open: [] });
  const mem = new Map();
  const ok = { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, v) };
  vs.save(ok, { q: "zen", open: ["a"] });
  assert.deepEqual(vs.load(ok), { q: "zen", open: ["a"] });
});

test("installSlashShortcut does not steal / from an input", () => {
  installFakeDom();
  let handler = null;
  document.addEventListener = (t, fn) => { if (t === "keydown") handler = fn; };
  const box = searchBox({ id: "s", value: "" });
  let focused = 0;
  box.focus = () => { focused += 1; };
  box.select = () => {};
  installSlashShortcut(() => box);
  assert.ok(handler);
  const mk = (tagName, extra = {}) => ({ key: "/", target: { tagName }, preventDefault() { this.prevented = true; }, ...extra });
  const typing = mk("INPUT");
  handler(typing);
  assert.equal(focused, 0);
  assert.ok(!typing.prevented);
  handler(mk("DIV", { ctrlKey: true }));
  assert.equal(focused, 0);
  const free = mk("DIV");
  handler(free);
  assert.equal(focused, 1);
  assert.ok(free.prevented);
});

test("searchBox: Esc clears and stops propagation", () => {
  installFakeDom();
  let got = null;
  const box = searchBox({ id: "s", value: "abc", onInput: (v) => { got = v; }, describedBy: "c" });
  assert.equal(box.getAttribute("aria-keyshortcuts"), "/");
  assert.equal(box.getAttribute("aria-describedby"), "c");
  let stopped = false;
  box.listeners.keydown[0]({ key: "Escape", stopPropagation() { stopped = true; } });
  assert.equal(box.value, "");
  assert.equal(got, "");
  assert.ok(stopped);
});

test("alias zen finds opencode", () => {
  const terms = (a) => [a, ...(AGENT_ALIASES[a] || [])];
  assert.deepEqual(filterList(["claude", "opencode"], "zen", terms), ["opencode"]);
});

test("codes and numbers match exactly, never by typo", async () => {
  const { tokenMatchesTerm, matchItem } = await import("../lib/smart-search.js");
  assert.equal(tokenMatchesTerm("s-02", "servidor#s-03"), false);
  assert.equal(tokenMatchesTerm("s-02", "servidor#s-02"), true);
  assert.equal(tokenMatchesTerm("02", "s-02"), true);
  assert.equal(tokenMatchesTerm("5", "05"), false); // "5" is found through the code without the leading zero (a separate term)
  assert.equal(tokenMatchesTerm("5", "5"), true);
  assert.equal(tokenMatchesTerm("5", "15"), false);
  assert.equal(tokenMatchesTerm("devotio#05", "devotio#05"), true);
  assert.equal(matchItem({ c: "S-03" }, "s-02", (x) => [x.c]), false);
});
