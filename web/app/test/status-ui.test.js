import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
const { statusOf, statusOfLevel, status, whenBadge, countBadge, flowState, STATUS_WORD, STATUS_GLYPH } = await import("../lib/status-ui.js");
const { ageText } = await import("../lib/format.js");

// the fake DOM has no lastChild/querySelector: tiny local equivalents
const last = (el) => el.childNodes[el.childNodes.length - 1];
const find = (el, pred) => { for (const c of el.childNodes) { if (c.nodeType !== 1) continue; if (pred(c)) return c; const r = find(c, pred); if (r) return r; } return null; };
const byClass = (el, cls) => find(el, (n) => (n.getAttribute("class") || "").split(" ").includes(cls));
const byTag = (el, tag) => find(el, (n) => String(n.tagName || n.nodeName).toLowerCase() === tag);

const STATES = ["ok", "unknown", "stale", "failed", "na"];
const LEVELS = ["green", "yellow", "red", "unknown"];

test("statusOf: only state ok with a green or absent level is ok", () => {
  const oks = [];
  for (const state of STATES) for (const level of [...LEVELS, undefined]) if (statusOf({ state, level }) === "ok") oks.push(`${state}/${level}`);
  assert.deepEqual(oks, ["ok/green", "ok/undefined"]);
  assert.equal(statusOf({ state: "ok", level: "yellow" }), "warn");
  assert.equal(statusOf({ state: "ok", level: "red" }), "fail");
  assert.equal(statusOf({ state: "ok", level: "unknown" }), "unknown");
  for (const level of LEVELS) {
    assert.equal(statusOf({ state: "stale", level }), "stale");
    assert.equal(statusOf({ state: "failed", level }), "fail");
    assert.equal(statusOf({ state: "unknown", level }), "unknown");
    assert.equal(statusOf({ state: "na", level }), "na");
  }
  assert.equal(statusOf({}), "unknown");
  assert.equal(statusOf({ state: "???" }), "unknown");
  assert.equal(statusOf(), "unknown");
});

test("statusOfLevel and the word/glyph tables", () => {
  assert.deepEqual(["green", "yellow", "red", "unknown", "x", undefined].map(statusOfLevel), ["ok", "warn", "fail", "unknown", "unknown", "unknown"]);
  assert.equal(STATUS_WORD.ok, "em dia");
  assert.equal(STATUS_WORD.fail, "falha");
  assert.deepEqual(Object.values(STATUS_GLYPH), ["✓", "△", "×", "△", "○", "–"]);
});

test("status: role img, aria-label with the word, last child is a text node, data-age attributes", () => {
  const el = status({ kind: "fail", ageS: 120, label: "coleta " });
  assert.equal(el.getAttribute("role"), "img");
  assert.match(el.getAttribute("aria-label"), /^falha; última leitura há coleta 2 min$/);
  assert.equal(el.getAttribute("data-kind"), "fail");
  assert.equal(last(el).nodeType, 3);
  assert.equal(last(el).data, "há coleta 2 min");
  assert.equal(el.getAttribute("data-age-s"), "120");
  assert.equal(el.getAttribute("data-age-prefix"), "há ");
  assert.equal(el.getAttribute("data-age-label"), "coleta ");
  assert.ok(Number.isFinite(Number(el.getAttribute("data-rendered"))));
  assert.equal(el.getAttribute("data-age-live"), null);
  assert.equal(status({ kind: "ok", ageS: 5, live: true }).getAttribute("data-age-live"), "");
});

test("status: no time reads 'sem horário'; ok writes no word; fail writes 'falha'", () => {
  const none = status({ kind: "ok" });
  assert.equal(last(none).data, "sem horário");
  assert.equal(none.getAttribute("data-age-s"), null);
  const ok = status({ kind: "ok", ageS: 30 });
  assert.equal(byClass(ok, "st__word"), null);
  assert.equal(last(ok).data, "há 30 s");
  const fail = status({ kind: "fail", ageS: 30 });
  assert.equal(byClass(fail, "st__word").textContent, "falha");
  assert.equal(last(fail).nodeType, 3);
  const noAge = status({ kind: "stale", ageS: 30, showAge: false });
  assert.equal(last(noAge).nodeType, 3);
  assert.equal(last(noAge).data, "desatualizado");
  assert.equal(noAge.getAttribute("data-age-s"), null);
});

test("status: hostile label and words stay text", () => {
  const el = status({ kind: "warn", ageS: 10, label: "<b>x</b>", words: "<i>crítico</i>" });
  assert.equal(byTag(el, "b"), null);
  assert.equal(byTag(el, "i"), null);
  assert.equal(last(el).data, "há <b>x</b>10 s");
  assert.equal(byClass(el, "st__word").textContent, "<i>crítico</i>");
});

test("countBadge: null for zero or missing; otherwise the only chip", () => {
  assert.equal(countBadge(0), null);
  assert.equal(countBadge(undefined), null);
  const c = countBadge(3, "fail");
  assert.equal(c.getAttribute("data-tone"), "fail");
  assert.equal(c.getAttribute("aria-label"), "3 itens");
  assert.equal(c.textContent, "3");
});

test("whenBadge keeps qa-when and the stale marker", () => {
  const ok = whenBadge(new Date(Date.now() - 120000).toISOString(), false);
  assert.match(ok.getAttribute("class"), /qa-when/);
  assert.equal(ok.getAttribute("data-bad"), null);
  const bad = whenBadge(null, true);
  assert.equal(bad.getAttribute("data-bad"), "");
  assert.equal(bad.getAttribute("data-kind"), "stale");
  assert.equal(last(bad).data, "sem horário");
});

test("flowState: text always, icon only for warn|fail|active", () => {
  assert.equal(byTag(flowState("pronto", "ok"), "svg"), null);
  assert.ok(byTag(flowState("falhou", "fail"), "svg"));
  assert.equal(last(flowState("falhou", "fail")).data, "falhou");
});

test("app.js ageing rewrite keeps working on status()", () => {
  const el = status({ kind: "stale", ageS: 60, live: true });
  const now = Date.now() + 5 * 60000;
  const base = Number(el.getAttribute("data-age-s")), at = Number(el.getAttribute("data-rendered"));
  last(el).data = `${el.getAttribute("data-age-prefix")}${el.getAttribute("data-age-label")}${ageText(base + (now - at) / 1000)}`;
  assert.equal(last(el).data, "há 6 min");
  assert.equal(byClass(el, "st__word").textContent, "desatualizado");
});
