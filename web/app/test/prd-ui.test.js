import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { prdHref, prdRows, prdTable, STATUS_WORD } from "../lib/prd-ui.js";
import { byTag, all } from "./kn-helpers.js";

beforeEach(() => installFakeDom());
const P = { id: "alpha.prd", title: "PRD do Alpha", summary: "o que entrega", status: "stable", updated: "2026-12-09", sections: 8, path: ".docs/prd.md" };

test("a PRD opens in the Conhecimento screen, by its doc id", () => {
  assert.equal(prdHref("alpha", P), "#/conhecimento/alpha.prd?projeto=alpha");
});

test("rows come from the API answer and nothing else", () => {
  assert.deepEqual(prdRows({ prds: [P] }), [P]);
  assert.deepEqual(prdRows(null), []);
  assert.deepEqual(prdRows({ docs: [P] }), [], "the old shape is not read");
});

test("compact list: title as a link, state in words, summary and date", () => {
  const ul = prdTable([P, { ...P, id: "alpha.prd2", title: "Outro", status: "draft" }], "alpha", { compact: true });
  assert.equal(byTag(ul, "li").length, 2);
  const a = byTag(ul, "a")[0];
  assert.equal(a.textContent, "PRD do Alpha");
  assert.equal(a.getAttribute("href"), "#/conhecimento/alpha.prd?projeto=alpha");
  const text = ul.textContent;
  assert.ok(text.includes(STATUS_WORD.stable) && text.includes(STATUS_WORD.draft) && text.includes("o que entrega") && text.includes("2026-12-09"));
});

test("no PRD: says so and never invents one", () => {
  const empty = prdTable([], "alpha", { compact: true });
  assert.ok(empty.textContent.includes("não tem PRD"));
  assert.equal(all(empty, (n) => n.tagName === "A").length, 0);
});
