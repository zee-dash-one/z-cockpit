import { test } from "node:test";
import "./registry-fixture.js"; // the shared agent lists come from the registry
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
const { createAskPanel } = await import("../lib/ask-panel.js");
const { docContext } = await import("../lib/agent-ask.js");

const walk = (n, out = []) => { if (n.nodeType === 1) { out.push(n); n.childNodes.forEach((c) => walk(c, out)); } return out; };
const all = (root, tag) => walk(root).filter((n) => n.tagName === tag);
const button = (root, label) => all(root, "BUTTON").find((b) => b.textContent === label || b.getAttribute("aria-label") === label);
const fire = async (el, type = "click") => { for (const fn of el.listeners[type] || []) await fn({ type, target: el, currentTarget: el, preventDefault() {} }); };
const control = (root, name) => walk(root).find((n) => n.getAttribute("name") === name);

const CTX = () => docContext({ project: "bots", meta: { path: ".docs/a.md", title: "A" }, section: "s", sectionTitle: "S", href: "#/conhecimento/a" });

function setup({ fail = {} } = {}) {
  const container = document.createElement("div");
  const calls = [], notes = [], toasts = [];
  const api = async (path, opts) => {
    calls.push([path, opts?.body ?? null]);
    if (fail[path]) throw new Error(fail[path]);
    if (path === "tasks") return { id: 3, code: "07", title: opts.body.title };
    if (path.endsWith("/dispatch")) return { job: { id: 9, state: "requested" } };
    return {};
  };
  const watcher = { start: (meta) => { const t = { meta, sent: null, failed: null }; toasts.push(t); return { sent: (v) => { t.sent = v; }, failed: (m) => { t.failed = m; } }; } };
  const panel = createAskPanel({ container, api, toasts: () => watcher, notify: (...a) => notes.push(a), now: () => new Date("2026-12-08T12:00:00").getTime() });
  const type = (name, value) => { control(container, name).value = value; };
  const mode = (value) => { for (const r of walk(container).filter((n) => n.getAttribute("name") === "ask-mode")) r.checked = r.getAttribute("value") === value; };
  const send = () => fire(button(container, "Enviar"));
  return { container, panel, calls, notes, toasts, type, mode, send };
}

test("panel: shows the context, lets an item go and cancels without writing", async () => {
  const s = setup();
  s.panel.open(CTX());
  assert.match(s.container.textContent, /Pedir a um agente/);
  assert.match(s.container.textContent, /\.docs\/a\.md/);
  await fire(button(s.container, "Tirar do contexto: Seção"));
  assert.equal(button(s.container, "Tirar do contexto: Seção"), undefined);
  assert.match(s.container.textContent, /MALICE/);
  await fire(button(s.container, "Cancelar"));
  assert.equal(s.container.children.length, 0);
  assert.deepEqual(s.calls, []);
});

test("panel: run now creates the task, asks the run, approves and hands over to the tracking toast", async () => {
  const s = setup();
  s.panel.open(CTX());
  s.type("agent", "malice");
  s.type("request", "completar os objetivos");
  await s.send();
  assert.deepEqual(s.calls.map((c) => c[0]), ["tasks", "tasks/3/dispatch", "jobs/9/approve"]);
  assert.deepEqual(s.calls[1][1], { agent: "malice", tier: "padrao" });
  assert.equal(s.toasts[0].meta.docHref, "#/conhecimento/a");
  assert.deepEqual(s.toasts[0].sent, { jobId: 9, taskId: 3 });
  assert.equal(s.container.children.length, 0);
});

test("panel: register only writes the task", async () => {
  const s = setup();
  s.panel.open(CTX());
  s.type("request", "completar os objetivos");
  s.mode("register");
  await s.send();
  assert.deepEqual(s.calls.map((c) => c[0]), ["tasks"]);
  assert.equal(s.notes[0][1], "Tarefa registrada");
});

test("panel: schedule sends the instant in UTC and approves it", async () => {
  const s = setup();
  s.panel.open(CTX());
  s.type("request", "completar os objetivos");
  s.mode("schedule");
  s.type("when", "2026-12-09T08:00");
  await s.send();
  assert.equal(s.calls[1][1].not_before, new Date("2026-12-09T08:00").toISOString().slice(0, 19) + "Z");
  assert.equal(s.calls[2][0], "jobs/9/approve");
});

test("panel: an error before the task exists keeps the window and the text", async () => {
  const s = setup({ fail: { tasks: "Sem permissão" } });
  s.panel.open(CTX());
  s.type("request", "completar os objetivos");
  await s.send();
  assert.equal(s.container.children.length, 1);
  assert.equal(control(s.container, "request").value, "completar os objetivos");
  assert.match(s.container.textContent, /Sem permissão/);
});

test("panel: after the task exists an error goes to the toast, never a second task", async () => {
  const s = setup({ fail: { "tasks/3/dispatch": "Fila cheia" } });
  s.panel.open(CTX());
  s.type("request", "completar os objetivos");
  await s.send();
  assert.equal(s.container.children.length, 0);
  assert.match(s.toasts[0].failed, /07.*Fila cheia/);
});

test("panel: opening it again keeps what was already typed", () => {
  const s = setup();
  s.panel.open(CTX());
  s.type("request", "meu texto");
  s.panel.open(CTX());
  assert.equal(s.container.children.length, 1);
  assert.equal(control(s.container, "request").value, "meu texto");
});

test("panel: date and time are only enabled while Agendar is chosen", async () => {
  const s = setup();
  s.panel.open(CTX());
  const when = control(s.container, "when");
  const choose = async (value) => { s.mode(value); for (const r of walk(s.container).filter((n) => n.getAttribute("name") === "ask-mode" && n.checked)) await fire(r, "change"); };
  assert.equal(when.disabled, true);
  await choose("schedule");
  assert.equal(when.disabled, false);
  when.value = "2026-12-09T08:00";
  await choose("now");
  assert.equal(when.disabled, true);
  await choose("register");
  assert.equal(when.disabled, true);
});

test("panel: the text box sits inside the design system frame, like every other field", () => {
  const s = setup();
  s.panel.open(CTX());
  const box = control(s.container, "request");
  assert.equal(box.getAttribute("class"), null);
  assert.equal(box.parentNode.getAttribute("class"), "z-textarea");
});

test("o texto que veio pronto não prende a janela: outro pedido toma o lugar dele", () => {
  const { panel, container, type } = setup();
  panel.open({ ...CTX(), request: "Explique e resolva o conflito." });
  assert.equal(control(container, "request").value, "Explique e resolva o conflito.");
  panel.open({ ...CTX(), subject: "outro pedido" });
  assert.equal(control(container, "request").value, "");
  type("request", "digitado pela pessoa");
  panel.open({ ...CTX(), subject: "terceiro" });
  assert.equal(control(container, "request").value, "digitado pela pessoa");
});
