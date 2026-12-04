import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
const { pulseCard } = await import("../lib/pulse-ui.js");

const all = (n, f, out = []) => { if (n.tagName && f(n)) out.push(n); (n.childNodes || []).forEach((c) => all(c, f, out)); return out; };
const st = (root) => all(root, (n) => n.getAttribute("class") === "st");
const T = "2026-12-04T12:00:00Z";
const item = (o) => ({ id: "a", label: "A", state: "ok", level: "green", observed_at: T, ...o });
const card = (items) => pulseCard({ ok: true, data: { items } });

test("stale row with green level shows no check", () => {
  const rows = all(card([item({ state: "stale", level: "green" })]), (n) => n.getAttribute("data-pulse") === "a");
  const s = st(rows[0])[0];
  assert.equal(s.getAttribute("data-kind"), "stale");
  assert.equal(all(s, (n) => n.tagName === "PATH" && n.getAttribute("d") === "M5 12.5l4.5 4.5L19 7.5").length, 0);
});

test("top shows a fail count badge when one item failed", () => {
  const root = card([item({}), item({ id: "b", state: "failed", level: "unknown" })]);
  const badge = all(root, (n) => n.getAttribute("class") === "st-count");
  assert.equal(badge.length, 1);
  assert.equal(badge[0].getAttribute("data-tone"), "fail");
  assert.equal(badge[0].textContent, "1");
});

test("single age when times coincide, per-row ages when they diverge", () => {
  const ages = (root) => all(root, (n) => n.getAttribute("data-age-s") !== null).length;
  assert.equal(ages(card([item({}), item({ id: "b" })])), 1);
  assert.equal(ages(card([item({}), item({ id: "b", observed_at: "2026-12-04T11:00:00Z" })])), 2);
});
