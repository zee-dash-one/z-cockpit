import test from "node:test";
import assert from "node:assert/strict";
import { getDescription, setDescription, matchesStatus, summary, requestChange } from "../lib/skills-ui.js";

const block = "---\nname: x\ndescription: >-\n  primeira linha\n  segunda\nversion: 1\n---\n# corpo\ndescription: não é do cabeçalho\n";

test("a descrição do cabeçalho é lida (simples, aspas ou bloco) e trocada sem tocar no resto", () => {
  assert.equal(getDescription(block), "primeira linha segunda");
  const out = setDescription(block, 'nova "com aspas"\nem duas linhas');
  assert.equal(getDescription(out), 'nova "com aspas" em duas linhas');
  assert.ok(out.includes("version: 1") && out.endsWith("# corpo\ndescription: não é do cabeçalho\n"));
  assert.equal(setDescription("sem cabeçalho", "x"), "sem cabeçalho");
  assert.equal(getDescription("---\nname: x\n---\n"), "");
  assert.equal(getDescription(setDescription("---\nname: x\n---\n", "criada")), "criada");
});

test("situação: desatualizada, sem agente e fora do z-skills", () => {
  const skills = [
    { source: "z-skills", installed: [{ state: "diferente" }] }, { source: "z-skills", installed: [] },
    { source: "z-skills", installed: [{ state: "em_dia" }] }, { source: "fora", installed: [{ state: "fora" }] },
  ];
  assert.deepEqual(summary(skills), { total: 3, diferente: 1, sem: 1, fora: 1, fluxos: 0 });
  assert.ok(matchesStatus(skills[0], "diferente") && !matchesStatus(skills[2], "diferente"));
});

test("o pedido é acompanhado até terminar; recusa vira erro com o motivo", async () => {
  let polls = 0;
  const api = async (path) => (path === "skills/requests" ? { id: "a" } : (polls += 1) < 2 ? { state: "pending" } : { state: "done", message: "gravado" });
  assert.equal(await requestChange(api, {}, { every: 1 }), "gravado");
  const no = async (path) => (path === "skills/requests" ? { id: "a" } : { state: "failed", message: "mudou desde que você abriu" });
  await assert.rejects(requestChange(no, {}, { every: 1 }), /mudou desde/);
});

test("fluxos: `quando` é escrito sem aspas e não conta como skill sem agente", () => {
  const flow = "---\ntitulo: T\nquando: antes\n---\n1. a\n";
  const out = setDescription(flow, "depois: com dois pontos", "quando");
  assert.ok(out.includes("\nquando: depois: com dois pontos\n"));
  assert.equal(getDescription(out, "quando"), "depois: com dois pontos");
  const counts = summary([{ source: "z-skills", kind: "fluxo", installed: [] }]);
  assert.deepEqual([counts.total, counts.sem, counts.fluxos], [0, 0, 1]);
});
