import test from "node:test";
import assert from "node:assert/strict";
import { stepState, currentStep, excerpt, orderParents, isOpen } from "../lib/complex-ui.js";

const kids = [{ id: 1, status: "feita" }, { id: 2, status: "aberta" }, { id: 3, status: "aberta" }];
const parent = { id: 9, status: "aberta", progress: { next: { id: 2 } } };

test("cada passo diz onde está na sequência", () => {
  assert.deepEqual(kids.map((k) => stepState(k, 2)), ["feito", "proximo", "espera"]);
  assert.equal(stepState({ id: 3, status: "em_andamento" }, 2), "andamento");
  assert.equal(stepState({ id: 4, status: "descartada" }, 2), "fora");
});

test("o destaque é o passo em andamento, senão o próximo; nada quando acabou", () => {
  assert.equal(currentStep(parent, kids).id, 2);
  assert.equal(currentStep(parent, [...kids, { id: 4, status: "em_andamento" }]).id, 4);
  assert.equal(currentStep({ progress: { next: null } }, [kids[0]]), null);
});

test("o resumo é o primeiro parágrafo, sem títulos nem marcação, e é cortado", () => {
  assert.equal(excerpt("## Objetivo\n\nFazer o **relógio** em `um` lugar.\n\n- outro"), "Fazer o relógio em um lugar.");
  assert.equal(excerpt("- [ ] primeiro passo"), "primeiro passo");
  assert.equal(excerpt("x".repeat(400)).length, 220);
  assert.equal(excerpt(""), "");
});

test("abertas primeiro e expandidas; encerradas no fim e recolhidas", () => {
  const list = [{ id: 1, status: "feita" }, { id: 2, status: "aberta" }, { id: 3, status: "em_andamento" }];
  assert.deepEqual(orderParents(list).map((t) => t.id), [3, 2, 1]);
  assert.deepEqual(list.map(isOpen), [false, true, true]);
});
