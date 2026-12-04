import { test } from "node:test";
import assert from "node:assert/strict";
import { errorMessage, loadAll, fingerprint } from "../lib/errors.js";

test("errorMessage by status", () => {
  assert.match(errorMessage({ status: 401, message: "x" }), /sessão/);
  assert.equal(errorMessage({ status: 403, detail: "falta a ação editar em servidor", message: "m" }), "sem permissão: falta a ação editar em servidor");
  assert.match(errorMessage({ status: 409, detail: "já decidido", message: "" }), /conflito: já decidido/);
  assert.match(errorMessage({ status: 500, message: "boom" }), /erro do servidor \(500\)/);
  assert.equal(errorMessage(new Error("rede caiu")), "rede caiu");
  assert.equal(errorMessage(null), "erro desconhecido");
});

test("422 detail lists render field and message", () => {
  const e = { status: 422, detail: [{ field: "quota.warn_pct", message: "fora da faixa" }, { loc: ["body", "x"], msg: "obrigatório" }] };
  assert.equal(errorMessage(e), "valor recusado: quota.warn_pct: fora da faixa; x: obrigatório");
});

test("loadAll isolates failures", async () => {
  const r = await loadAll({ a: async () => 1, b: async () => { throw new Error("x"); }, c: () => { throw new Error("sync"); } });
  assert.equal(r.a.ok, true);
  assert.equal(r.a.data, 1);
  assert.equal(r.b.ok, false);
  assert.equal(r.b.error.message, "x");
  assert.equal(r.c.ok, false);
});

test("fingerprint ignores sampled_at and ages but sees real changes", () => {
  const a = { sampled_at: "1", age_s: 5, x: { age_s: 9, v: 1 } };
  const b = { sampled_at: "2", age_s: 99, x: { age_s: 1, v: 1 } };
  assert.equal(fingerprint(a), fingerprint(b));
  assert.notEqual(fingerprint(a), fingerprint({ ...a, x: { v: 2 } }));
});

import { mergeResults, allBlocksFailed } from "../lib/errors.js";

test("mergeResults keeps the last good data of a block that failed now and reports it as stale", () => {
  const prev = { a: { ok: true, data: 1, error: null }, b: { ok: true, data: 2, error: null }, slug: "x" };
  const next = { a: { ok: true, data: 10, error: null }, b: { ok: false, data: null, error: new Error("x") }, slug: "x" };
  const { merged, stale } = mergeResults(prev, next);
  assert.equal(merged.a.data, 10);
  assert.equal(merged.b.data, 2);
  assert.deepEqual(stale, ["b"]);
  assert.deepEqual(mergeResults(null, next).stale, []);
  assert.equal(mergeResults({ a: prev.a }, { b: { ok: false, data: null, error: 1 } }).merged.b.ok, false, "no earlier data: the error stays visible");
});

test("allBlocksFailed only fires when every block failed", () => {
  const bad = (m) => ({ ok: false, data: null, error: new Error(m) });
  assert.equal(allBlocksFailed({ a: bad("x"), b: bad("y") }).message, "x");
  assert.equal(allBlocksFailed({ a: bad("x"), b: { ok: true, data: 1, error: null } }), null);
  assert.equal(allBlocksFailed({ slug: "a" }), null);
  assert.equal(allBlocksFailed(null), null);
});
