import test from "node:test";
import assert from "node:assert/strict";
import { TABS, kindOf, isSubtask, tabFor, tabRows, subtasksOf, progressText, progressPct, scheduleText } from "../views/tarefas.js";
import { validateTask, taskCreateBody } from "../lib/forms.js";

const simple = { id: 1, kind: "tarefa", parent_id: null, code: "01" };
const legacy = { id: 2, code: "02" }; // API antiga: sem kind
const parent = { id: 3, kind: "complexa", code: "03", progress: { total: 3, done: 1, next: { id: 6, code: "03.02", title: "B" } } };
const kidA = { id: 5, kind: "tarefa", parent_id: 3, code: "03.01" };
const kidB = { id: 6, kind: "tarefa", parent_id: 3, code: "03.02" };
const rec = { id: 7, kind: "recorrente", code: "04", routine: { name: "reset-cotas", enabled: true, trigger: { kind: "cron", expr: "5 0 * * *" } } };
const all = [simple, legacy, parent, kidB, kidA, rec];

test("quatro abas (tarefas, complexas, recorrentes, prompts), a primeira sem sufixo na rota", () => {
  assert.deepEqual(TABS.map((t) => t.id), [null, "complexas", "recorrentes", "prompts"]);
  assert.equal(tabFor({ section: "prompts" }), "prompts");
  assert.equal(tabFor({ section: "complexas" }), "complexas");
  assert.equal(tabFor({ section: "recorrentes" }), "recorrentes");
  assert.equal(tabFor({ section: "outra" }), null);
  assert.equal(tabFor(undefined), null);
});

test("cada tarefa cai numa aba só; subtarefa fica dentro da complexa", () => {
  assert.deepEqual(tabRows(all, null).map((t) => t.id), [1, 2]);
  assert.deepEqual(tabRows(all, "complexas").map((t) => t.id), [3]);
  assert.deepEqual(tabRows(all, "recorrentes").map((t) => t.id), [7]);
  assert.equal(kindOf(legacy), "tarefa");
  assert.ok(isSubtask(kidA) && !isSubtask(simple));
});

test("subtarefas na ordem de criação e progresso legível", () => {
  assert.deepEqual(subtasksOf(all, parent).map((t) => t.code), ["03.01", "03.02"]);
  assert.equal(progressText(parent), "1 de 3");
  assert.equal(Math.round(progressPct(parent)), 33);
  assert.equal(progressText({}), "sem subtarefas");
  assert.equal(progressPct({ progress: { total: 0, done: 0 } }), 0);
});

test("rotina da recorrente em texto", () => {
  assert.equal(scheduleText(rec), "reset-cotas · cron 5 0 * * *");
  assert.equal(scheduleText({ routine: { name: "r", enabled: false, trigger: { kind: "intervalo", expr: "30" } } }), "r · a cada 30 min (pausada)");
  assert.equal(scheduleText({}), "sem rotina ligada");
});

test("formulário: tipo, subtarefa e rotina", () => {
  const base = { scope: "servidor", project: "", title: "Zerar cotas", status: "aberta" };
  assert.deepEqual(validateTask({ ...base, kind: "recorrente", routine: "reset-cotas" }), {});
  assert.ok(validateTask({ ...base, kind: "complexa", parent: "03" }).parent);
  assert.ok(validateTask({ ...base, kind: "tarefa", routine: "r" }).routine);
  assert.ok(validateTask({ ...base, kind: "estranha" }).kind);
  assert.deepEqual(taskCreateBody({ ...base, kind: "tarefa" }), { scope: "servidor", title: "Zerar cotas", status: "aberta" });
  assert.equal(taskCreateBody({ ...base, kind: "recorrente", routine: "reset-cotas" }).routine, "reset-cotas");
  assert.equal(taskCreateBody({ ...base, kind: "tarefa", parent: "03" }).parent, "03");
});

test("task ref is one name everywhere and the search understands it", async () => {
  const { taskRef, refKey } = await import("../views/tarefas.js");
  const { matchItem } = await import("../lib/smart-search.js");
  const t = { code: "05", title: "Revisar css", project: "devotio", scope: "projeto", status: "aberta" };
  assert.equal(taskRef(t), "devotio#05");
  assert.equal(taskRef({ code: "S-02", scope: "servidor" }), "servidor#S-02");
  assert.equal(taskRef({ ...t, ref: "devotio#05" }), "devotio#05");
  const terms = (x) => [x.code, String(Number(x.code)), taskRef(x), x.title, x.project];
  for (const q of ["devotio#05", "devotio/5", "#05", "5", "devotio 05", "05"]) assert.equal(matchItem(t, q, terms), true, q);
  assert.equal(matchItem(t, "outro#05", terms), false);
  // natural order: 2 before 10, S-02.02 before S-02.10
  const keys = ["devotio#10", "devotio#2", "devotio#9"].map((r) => refKey({ ref: r })).sort();
  assert.deepEqual(keys.map((k) => Number(k.split("#")[1])), [2, 9, 10]);
  assert.ok(refKey({ ref: "servidor#S-02.02" }) < refKey({ ref: "servidor#S-02.10" }));
});

test("IDs visíveis ajudam a localizar tarefas por número e preservam a busca por referência", async () => {
  const { tabOfRef, taskMatches, taskCodeCell } = await import("../views/tarefas.js");
  const { installFakeDom } = await import("./fake-dom.js");
  installFakeDom();
  const malice = { id: 73, code: "12", project: "news-portal", scope: "projeto", title: "Estudo com MALICE" };
  const hy4 = { ...rec, id: 74, project: "news-portal", scope: "projeto", code: "13", title: "Estudo com Hy4" };
  assert.equal(taskMatches(malice, "73"), true);
  assert.equal(taskMatches(hy4, "74"), true);
  assert.equal(taskMatches(malice, "74"), false);
  assert.equal(taskMatches(malice, "news-portal#12"), true);
  assert.equal(tabOfRef([malice, hy4], "74"), "recorrentes");
  assert.match(taskCodeCell(malice).textContent, /news-portal#12.*ID 73/);
});
