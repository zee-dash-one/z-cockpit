import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { byTag, byClass, hrefs } from "./kn-helpers.js";
import { startSummary, startPanel } from "../lib/kn-start.js";

beforeEach(() => installFakeDom());

const t = (id, status, title, body = "", priority = null) => ({ id, status, title, body, priority, code: String(id) });
const TASKS = [
  t(1, "aberta", "Sem pressa"),
  t(2, "aberta", "Urgente", "Próximo passo: ligar o canal\nVez de: agente\nDoc: cockpit.agendamento", "alta"),
  t(3, "proposta", "Aprovar o nginx", "Próximo passo: dar o sim"),
  t(4, "aberta", "Testar a tela", "Vez de: Hil\nDoc: javascript:alert(1)"),
  t(5, "em_andamento", "Em curso"),
  t(6, "feita", "Antiga"),
];

test("startSummary: what waits for the owner, what runs, what comes next", () => {
  const s = startSummary(TASKS);
  assert.deepEqual(s.owner.map((x) => x.title), ["Aprovar o nginx", "Testar a tela"]);
  assert.deepEqual(s.running.map((x) => x.title), ["Em curso"]);
  assert.deepEqual(s.next.map((x) => x.title), ["Urgente", "Sem pressa"]);
  assert.equal(s.next[0].step, "ligar o canal");
  assert.equal(s.next[0].doc, "cockpit.agendamento");
  assert.equal(s.owner[1].doc, null, "only a well formed node id becomes a link");
});

test("startPanel: few lines, links to the doc, the rest one click away", () => {
  const p = startPanel(TASKS, { project: "z-cockpit" });
  const text = p.textContent;
  for (const piece of ["De onde partir agora", "Espera você (2)", "Em andamento (1)", "Próximo", "Urgente", "ligar o canal"]) assert.ok(text.includes(piece), piece);
  assert.ok(!text.includes("Antiga") && !text.includes("Sem pressa"), "only the first of what comes next is shown outside the menu");
  assert.ok(hrefs(p).includes("#/conhecimento/cockpit.agendamento"));
  assert.ok(hrefs(p).includes("#/tarefas"));
  assert.ok(!hrefs(p).some((h) => /javascript/.test(h)));
});

test("startPanel: nothing open says so; failure never invents", () => {
  assert.ok(startPanel([], { project: "p" }).textContent.includes("Nenhuma tarefa aberta"));
  assert.ok(startPanel(null, { project: "p" }).textContent.includes("Tarefas indisponíveis"));
});
