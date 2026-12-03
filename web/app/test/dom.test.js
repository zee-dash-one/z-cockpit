import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
const { h, clean, safeHref, mount, icon } = await import("../lib/dom.js");

const HOSTILE = [
  '<img src=x onerror=alert(1)>',
  '<script>alert(1)</script>',
  '"><svg onload=alert(1)>',
  "\u001b[31mred\u001b[0m",
  "nul\u0000byte",
];

test("clean drops ANSI sequences and control characters but keeps text, newline and tab", () => {
  assert.equal(clean("\u001b[31mred\u001b[0m"), "red");
  assert.equal(clean("a\u0000b"), "ab");
  assert.equal(clean("a\nb\tc"), "a\nb\tc");
  assert.equal(clean(null), "");
  assert.equal(clean(42), "42");
});

test("hostile strings as children become text nodes, never elements", () => {
  for (const s of HOSTILE) {
    const el = h("div", null, s);
    assert.equal(el.children.length, 0, `no element children for ${JSON.stringify(s)}`);
    assert.equal(el.childNodes.length, 1);
    assert.equal(el.childNodes[0].nodeType, 3);
    assert.equal(el.childNodes[0].data, clean(s));
  }
});

test("hostile strings as attribute values stay attribute values", () => {
  for (const s of HOSTILE) {
    const el = h("span", { title: s, "aria-label": s, dataset: { x: s } });
    assert.equal(el.getAttribute("title"), clean(s));
    assert.equal(el.getAttribute("data-x"), clean(s));
    assert.equal(el.children.length, 0);
  }
});

test("innerHTML, outerHTML, srcdoc and string event handlers are ignored", () => {
  const el = h("div", { innerHTML: "<b>x</b>", outerHTML: "<i>", srcdoc: "<p>", onclick: "alert(1)", onerror: "alert(1)" });
  assert.equal(el.innerHTML, undefined);
  assert.equal(el.attributes.size, 0);
  assert.equal(el.children.length, 0);
});

test("function handlers are attached", () => {
  let n = 0;
  const el = h("button", { onclick: () => { n += 1; } });
  el.dispatch("click");
  assert.equal(n, 1);
});

test("javascript:, data: and vbscript: URLs are dropped, http(s), relative and fragments kept", () => {
  assert.equal(h("a", { href: "javascript:alert(1)" }).getAttribute("href"), null);
  assert.equal(h("a", { href: " jav\tascript:alert(1)" }).getAttribute("href"), null);
  assert.equal(h("a", { href: "data:text/html,<script>" }).getAttribute("href"), null);
  assert.equal(h("a", { href: "https://example.org/x" }).getAttribute("href"), "https://example.org/x");
  assert.equal(h("a", { href: "#/hoje" }).getAttribute("href"), "#/hoje");
  assert.equal(h("a", { href: "/cockpit/config/" }).getAttribute("href"), "/cockpit/config/");
  assert.equal(safeHref("JaVaScRiPt:1"), null);
});

test("children: numbers, arrays, null and false are handled", () => {
  const el = h("p", null, 1, [2, [3]], null, false, undefined, "x");
  assert.equal(el.textContent, "123x");
});

test("attrs may be skipped and a node can be the first child", () => {
  const inner = h("b", null, "i");
  const el = h("div", inner, "t");
  assert.equal(el.children.length, 1);
  assert.equal(h("p", "text").textContent, "text");
});

test("boolean attributes: true writes empty, false skips", () => {
  const el = h("input", { disabled: true, hidden: false, "aria-busy": "true" });
  assert.equal(el.getAttribute("disabled"), "");
  assert.equal(el.getAttribute("hidden"), null);
  assert.equal(el.getAttribute("aria-busy"), "true");
});

test("mount replaces children with text", () => {
  const root = h("div", null, "old");
  mount(root, HOSTILE[0]);
  assert.equal(root.children.length, 0);
  assert.equal(root.textContent, HOSTILE[0]);
});

test("icon builds a decorative svg", () => {
  const svg = icon("M0 0");
  assert.equal(svg.getAttribute("aria-hidden"), "true");
  assert.equal(svg.children.length, 1);
});
