import assert from "node:assert/strict";
import test from "node:test";
import { sinais } from "../lib/db-signals.js";

const texts = (stats) => sinais({ stats }).map((s) => s.text);

test("a missing file is not called an empty database", () => {
  assert.deepEqual(texts({ total_bytes: 0, error: "arquivo não existe" }), ["o arquivo não está neste caminho"]);
  assert.deepEqual(texts({ total_bytes: 0, error: null }), ["vazio: candidato a limpeza"]);
  assert.deepEqual(texts({ total_bytes: 4096, error: null }), []);
});
