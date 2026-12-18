import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
const { createJobToasts } = await import("../lib/job-toast.js");

const walk = (n, out = []) => { if (n.nodeType === 1) { out.push(n); n.childNodes.forEach((c) => walk(c, out)); } return out; };
const buttons = (root) => walk(root).filter((n) => n.tagName === "BUTTON");
const byLabel = (root, label) => buttons(root).find((b) => b.textContent === label || b.getAttribute("aria-label") === label);
const click = async (el) => { for (const fn of el.listeners.click || []) await fn({ currentTarget: el, target: el, preventDefault() {} }); };

function setup({ states = [], reply = {} } = {}) {
  const container = document.createElement("div");
  const timers = [], calls = [], went = [];
  const store = new Map();
  const toasts = createJobToasts({
    container,
    api: async (path, opts) => {
      calls.push(`${opts?.method || "GET"} ${path}`);
      if (reply[path]) return reply[path];
      return { id: 7, state: states.shift() || "running", error: "Error: HTTP 530", payload: { agent: "codex", tier: "heavy" } };
    },
    storage: { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) },
    setTimeout: (fn) => { timers.push(fn); return 1; },
    go: (href) => went.push(href),
  });
  const tick = async () => { for (const fn of timers.splice(0)) await fn(); };
  return { container, toasts, calls, went, tick };
}

test("toast: stays until closed, follows the state and links to the task", async () => {
  const s = setup({ states: ["running", "done"] });
  const h = s.toasts.start({ label: "Atualizar Brainstorming", docHref: "#/conhecimento/x", agent: "opencode" });
  assert.match(s.container.textContent, /Enviando tarefa/);
  assert.match(s.container.textContent, /Atualizar Brainstorming/);
  h.sent({ jobId: 7, taskId: 3 });
  await s.tick();
  assert.match(s.container.textContent, /Agente trabalhando/);
  assert.ok(byLabel(s.container, "Ver tarefa"));
  await s.tick();
  assert.match(s.container.textContent, /Tarefa concluída/);
  await click(byLabel(s.container, "Atualizar documento"));
  assert.deepEqual(s.went, ["#/conhecimento/x"]);
  await click(byLabel(s.container, "Fechar aviso"));
  assert.equal(s.container.children.length, 0);
});

test("toast: a failed run shows the error and runs again with the same agent, approved", async () => {
  const s = setup({ states: ["failed"], reply: { "tasks/3/dispatch": { job: { id: 8, state: "requested" } }, "jobs/8/approve": {} } });
  s.toasts.follow({ jobId: 7, taskId: 3, label: "x" });
  await s.tick();
  assert.match(s.container.textContent, /A execução falhou/);
  assert.match(s.container.textContent, /HTTP 530/);
  assert.ok(byLabel(s.container, "Ver falha"));
  await click(byLabel(s.container, "Verificar entrega e retomar"));
  assert.ok(s.calls.includes("POST tasks/3/dispatch"));
  assert.ok(s.calls.includes("POST jobs/8/approve"));
  assert.equal(s.container.children.length, 1);
});

test("toast: a request waiting for approval can be approved there", async () => {
  const s = setup({ states: ["requested"], reply: { "jobs/7/approve": {} } });
  s.toasts.follow({ jobId: 7, taskId: 3, label: "x" });
  await s.tick();
  await click(byLabel(s.container, "Aprovar execução"));
  assert.ok(s.calls.includes("POST jobs/7/approve"));
});
