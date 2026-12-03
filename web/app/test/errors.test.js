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
