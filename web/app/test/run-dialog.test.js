import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
const body = document.createElement("body");
body.appendChild = body.appendChild.bind(body);
document.body = body;
const make = document.createElement;
document.createElement = (t) => {
  const el = make(t);
  if (t === "dialog") { el.closed = false; el.showModal = () => { el.opened = true; }; el.close = () => { el.closed = true; for (const fn of el.listeners.close || []) fn({}); }; el.remove = () => {}; }
  return el;
};
const { openRunDialog, canSendAgain, INSTRUCTION_MAX } = await import("../lib/run-dialog.js");

const walk = (n, out = []) => { if (n.nodeType === 1) { out.push(n); n.childNodes.forEach((c) => walk(c, out)); } return out; };
const byText = (root, t) => walk(root).filter((n) => n.tagName === "BUTTON").find((b) => b.textContent === t);
const click = async (el) => { for (const fn of el.listeners.click || []) await fn({ currentTarget: el, target: el, preventDefault() {} }); };
const type = (el, value) => { el.value = value; for (const fn of el.listeners.input || []) fn({ target: el }); };
const textOf = (n) => (n.nodeType === 3 ? n.data : n.childNodes.map(textOf).join(""));

test("canSendAgain: open and finished tasks yes; discarded and proposal no", () => {
  for (const s of ["aberta", "em_andamento", "feita"]) assert.equal(canSendAgain({ status: s }), true);
  for (const s of ["descartada", "proposta"]) assert.equal(canSendAgain({ status: s }), false);
  assert.equal(canSendAgain(null), false);
});

test("without send: only Fechar in the footer, title in the header", () => {
  const dlg = openRunDialog({ title: "Tarefa 01", body: "x" });
  assert.ok(byText(dlg, "Fechar"));
  assert.equal(byText(dlg, "Enviar novo pedido…"), undefined);
  assert.match(textOf(dlg), /Tarefa 01/);
});

test("send: the request button is disabled while empty and sends the trimmed text with agent and weight", async () => {
  const got = [];
  const dlg = openRunDialog({ title: "T", body: "x", send: { agents: ["codex", "claude"], agent: "claude", tier: "heavy", onSend: async (v) => { got.push(v); } } });
  await click(byText(dlg, "Enviar novo pedido…"));
  const go = byText(dlg, "Enviar pedido");
  const area = walk(dlg).find((n) => n.tagName === "TEXTAREA");
  // the fake DOM has no default option logic: set what the browser would show (the real default is checked in the browser)
  const selects = walk(dlg).filter((n) => n.tagName === "SELECT");
  const opt = (sel) => sel.childNodes.find((o) => o.getAttribute("selected") !== null && o.getAttribute("selected") !== "false" || o.selected === true);
  assert.deepEqual(selects.map((s) => (opt(s) || { value: "" }).value || textOf(opt(s) || { nodeType: 3, data: "" })), ["claude", "sênior"]);
  selects[0].value = "claude"; selects[1].value = "senior";
  assert.equal(go.disabled, true);
  type(area, "   ");
  assert.equal(go.disabled, true);
  type(area, "  Pode preservar as alterações locais.  ");
  assert.equal(go.disabled, false);
  await click(go);
  assert.deepEqual(got, [{ agent: "claude", tier: "senior", instruction: "Pode preservar as alterações locais." }]);
  assert.equal(dlg.closed, true);
});

test("send failure keeps the dialog open and the typed text", async () => {
  const dlg = openRunDialog({ title: "T", body: "x", send: { agents: ["codex"], agent: "codex", tier: "light", onSend: async () => { throw new Error("HTTP 409"); } } });
  await click(byText(dlg, "Enviar novo pedido…"));
  const area = walk(dlg).find((n) => n.tagName === "TEXTAREA");
  type(area, "tente de outro jeito");
  await click(byText(dlg, "Enviar pedido"));
  assert.equal(dlg.closed, false);
  assert.match(textOf(dlg), /Não foi enviado/);
  assert.equal(area.value, "tente de outro jeito");
  assert.equal(area.disabled, false);
});

test("Voltar keeps the text for the next time", async () => {
  const dlg = openRunDialog({ title: "T", body: "x", send: { agents: ["codex"], agent: "codex", onSend: async () => {} } });
  await click(byText(dlg, "Enviar novo pedido…"));
  type(walk(dlg).find((n) => n.tagName === "TEXTAREA"), "meu texto");
  await click(byText(dlg, "Voltar"));
  assert.ok(byText(dlg, "Enviar novo pedido…"));
  await click(byText(dlg, "Enviar novo pedido…"));
  assert.equal(walk(dlg).find((n) => n.tagName === "TEXTAREA").value, "meu texto");
});

test("the text limit matches the server", () => assert.equal(INSTRUCTION_MAX, 800));

test("report #427 signs off in Precisa de você and shows the end of the sequence", async () => {
  const { reportDialog } = await import("../lib/job-toast.js");
  const task = { id: 136, ref: "news-portal#24.05", title: "Ranking", status: "aberta", parent_id: 131, completion_job_id: 427 };
  const api = async path => ({
    "tasks/136": task, "tasks/136/complete-run/427": { ...task, status: "feita" },
    "tasks/131": { progress: { next: null } }, agents: [],
  })[path];
  await reportDialog({ id: 427, state: "done", payload: { task_id: 136 },
    report: { structured: true, precisa: ["Aprovar a conclusão de news-portal#24.05 no Cockpit."] } }, {}, api);
  const dlg = document.body.children.at(-1);
  const section = walk(dlg).find(el => el.getAttribute("data-sec") === "precisa");
  await click(byText(section, "Aprovar conclusão"));
  assert.match(textOf(dlg), /Tarefa concluída/);
  assert.match(textOf(dlg), /Nenhuma próxima subtarefa/);
  assert.doesNotMatch(textOf(dlg), /Precisa de você|Aprovar conclusão|Rodar/);
});

test("task conversation shows requests, keeps the reply field open and follows the same task", async () => {
  const { reportDialog } = await import("../lib/job-toast.js");
  const task = { id: 9, ref: "alpha#09", title: "Capa", body: "Criar a capa", status: "aberta", kind: "tarefa" };
  const report = { structured: true, feito: ["Cor ajustada"] };
  const writes = [];
  const api = async (path, opts) => {
    if (opts) writes.push([path, opts.body]);
    return { "tasks/9": task, agents: ["codex"], "tasks/9/reports?conversation=true": {
      reports: [{ job_id: 12, agent: "codex", state: "done", report, instruction: "Trocar a cor" }] },
      "tasks/9/dispatch": { job: { id: 13, state: "approved" } },
    }[path];
  };
  await reportDialog({ id: 12, state: "done", payload: { agent: "codex", task_id: 9 }, report }, {}, api);
  const dlg = document.body.children.at(-1);
  assert.match(textOf(dlg), /Criar a capa.*Trocar a cor.*Cor ajustada/s);
  assert.ok(byText(dlg, "Concluir tarefa"));
  const area = walk(dlg).find(n => n.tagName === "TEXTAREA");
  type(area, "Mais contraste");
  await click(byText(dlg, "Enviar"));
  assert.equal(writes[0][0], "tasks/9/dispatch");
  assert.equal(writes[0][1].instruction, "Mais contraste");
  assert.match(textOf(dlg), /Mais contraste/);
  assert.equal(dlg.closed, false);
  dlg.close();
});

test("task conversation opens before the first run and sends the first request", async () => {
  const { SCREEN_AGENTS } = await import("../lib/agents-view.js");
  SCREEN_AGENTS.splice(0, SCREEN_AGENTS.length, "grok");
  const { taskConversation } = await import("../lib/task-conversation.js");
  const task = { id: 4, ref: "servidor#S-02", title: "Alerta: contêiner fora", body: "Explique o alerta", status: "aberta", kind: "tarefa" };
  const writes = [];
  const api = async (path, opts) => {
    if (opts) writes.push([path, opts.body]);
    return { "tasks/4": task, agents: ["grok"], "tasks/4/reports?conversation=true": { reports: [] },
      "tasks/4/dispatch": { job: { id: 21, state: "requested" } },
      "jobs/21/approve": { id: 21, state: "approved" },
    }[path];
  };
  await taskConversation({ task, job: null, agent: "", api, follow() {}, sync() {},
    runTask: async (apiFn, id, opts) => {
      const out = await apiFn(`tasks/${id}/dispatch`, { method: "POST", body: { agent: opts.agent, tier: opts.tier, instruction: opts.instruction } });
      return out.job;
    } });
  const dlg = document.body.children.at(-1);
  assert.match(textOf(dlg), /Explique o alerta/);
  const area = walk(dlg).find((n) => n.tagName === "TEXTAREA");
  type(area, "Explique e diga o que fazer");
  await click(byText(dlg, "Enviar"));
  assert.equal(writes[0][0], "tasks/4/dispatch");
  assert.equal(writes[0][1].instruction, "Explique e diga o que fazer");
  assert.equal(dlg.closed, false);
  dlg.close();
});

