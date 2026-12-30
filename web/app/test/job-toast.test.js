import "./registry-fixture.js";
import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
const { createJobToasts } = await import("../lib/job-toast.js");

const walk = (n, out = []) => { if (n.nodeType === 1) { out.push(n); n.childNodes.forEach((c) => walk(c, out)); } return out; };
const buttons = (root) => walk(root).filter((n) => n.tagName === "BUTTON");
const byLabel = (root, label) => buttons(root).find((b) => b.textContent === label || b.getAttribute("aria-label") === label);
const click = async (el) => { for (const fn of el.listeners.click || []) await fn({ currentTarget: el, target: el, preventDefault() {} }); };

function setup({ states = [], reply = {}, api = null } = {}) {
  const container = document.createElement("div");
  const timers = [], calls = [], went = [];
  const store = new Map();
  const toasts = createJobToasts({
    container,
    api: api || (async (path, opts) => {
      calls.push(`${opts?.method || "GET"} ${path}`);
      if (reply[path]) return reply[path];
      if (String(path).startsWith("tasks/")) return { id: 3, status: reply.taskStatus || "em_andamento", title: "x", body: "" };
      return { id: 7, state: states.shift() || "running", error: "Error: HTTP 530", payload: { agent: "codex", tier: "heavy" } };
    }),
    storage: { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) },
    setTimeout: (fn) => { timers.push(fn); return 1; },
    go: (href) => went.push(href),
  });
  const tick = async () => { for (const fn of timers.splice(0)) await fn(); };
  const stack = () => walk(container).find((n) => (n.getAttribute("class") || "").split(/\s+/).includes("app-watch__stack"));
  const cards = () => (stack() ? stack().children.filter((n) => (n.getAttribute("class") || "").includes("app-toast")) : []);
  const toggle = () => walk(container).find((n) => n.tagName === "BUTTON" && (n.getAttribute("class") || "").includes("app-watch__toggle"));
  return { container, toasts, calls, went, tick, stack, cards, toggle };
}

test("toast: stays until closed, follows the state and links to the task", async () => {
  const s = setup({ states: ["running", "done"] });
  const h = s.toasts.start({ label: "Atualizar Brainstorming", docHref: "#/conhecimento/x", agent: "opencode" });
  assert.match(s.container.textContent, /Enviando tarefa/);
  assert.match(s.container.textContent, /Atualizar Brainstorming/);
  h.sent({ jobId: 7, taskId: 3 });
  await s.tick();
  assert.match(s.container.textContent, /Em execução/);
  assert.ok(byLabel(s.container, "Ver tarefa"));
  await s.tick();
  assert.match(s.container.textContent, /Execução encerrada/);
  await click(byLabel(s.container, "Atualizar documento"));
  assert.deepEqual(s.went, ["#/conhecimento/x"]);
  await click(byLabel(s.container, "Fechar aviso"));
  assert.equal(s.cards().length, 0);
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
  assert.equal(s.cards().length, 1);
});

test("toast: a finished run with the task done says the task is complete", async () => {
  const s = setup({ states: ["done"], reply: { taskStatus: "feita" } });
  s.toasts.follow({ jobId: 7, taskId: 3, label: "x" });
  await s.tick();
  assert.match(s.container.textContent, /Tarefa concluída/);
});

test("toast: a request waiting for approval can be approved there", async () => {
  const s = setup({ states: ["requested"], reply: { "jobs/7/approve": {} } });
  s.toasts.follow({ jobId: 7, taskId: 3, label: "x" });
  await s.tick();
  assert.match(s.container.textContent, /Aguardando aprovação/);
  await click(byLabel(s.container, "Aprovar execução"));
  assert.ok(s.calls.includes("POST jobs/7/approve"));
});

test("toast: says when the previous report was summarized to fit the request, and only then", async () => {
  for (const flag of [true, false]) {
    const s = setup({ reply: { "jobs/7": { id: 7, state: "running", previous_summarized: flag, payload: { agent: "codex" } } } });
    s.toasts.follow({ jobId: 7, taskId: 3, label: "x" });
    await s.tick();
    assert.equal(/relatório anterior .* foi resumido/.test(s.container.textContent), flag);
  }
});

test("toast: collapse hides the stack without closing or starting a run; expand restores it", async () => {
  const s = setup({ states: ["running", "running", "running"] });
  s.toasts.follow({ jobId: 7, taskId: 3, label: "um" });
  s.toasts.follow({ jobId: 8, taskId: 4, label: "dois" });
  await s.tick();
  assert.equal(s.cards().length, 2);
  const hide = s.toggle();
  assert.ok(hide);
  assert.equal(hide.getAttribute("aria-expanded"), "true");
  await click(hide);
  assert.equal(s.container.getAttribute("data-collapsed"), "true");
  assert.equal(s.stack().getAttribute("aria-hidden"), "true");
  assert.ok(s.stack().getAttribute("inert") !== null);
  assert.equal(s.cards().length, 2);
  assert.equal(s.toasts.items().length, 2);
  assert.match(`${s.toggle().textContent} ${s.toggle().getAttribute("aria-label") || ""}`, /2/);
  assert.match(s.toggle().getAttribute("aria-label") || "", /Mostrar acompanhamento/);
  assert.equal(s.toggle().getAttribute("aria-expanded"), "false");
  const before = s.calls.filter((c) => c.startsWith("POST")).length;
  s.toasts.follow({ jobId: 9, taskId: 5, label: "tres" });
  assert.equal(s.container.getAttribute("data-collapsed"), "true");
  assert.equal(s.cards().length, 3);
  assert.equal(s.calls.filter((c) => c.startsWith("POST")).length, before);
  await click(s.toggle());
  assert.equal(s.container.getAttribute("data-collapsed"), "false");
  assert.equal(s.stack().getAttribute("aria-hidden"), null);
  assert.equal(s.cards().length, 3);
});

test("toast: closing one card leaves the others; collapse is a separate action", async () => {
  const s = setup({ states: ["running", "running"] });
  s.toasts.follow({ jobId: 7, taskId: 3, label: "um" });
  s.toasts.follow({ jobId: 8, taskId: 4, label: "dois" });
  await s.tick();
  await click(byLabel(s.container, "Fechar aviso"));
  assert.equal(s.cards().length, 1);
  assert.equal(s.toasts.items().length, 1);
  await click(s.toggle());
  assert.equal(s.toasts.items().length, 1);
  assert.equal(s.cards().length, 1);
});


test("toast: a finished run with a delivery action can publish the front in one click and follows the action job", async () => {
  const calls = [];
  let approveCalls = 0;
  const source = {
    id: 7, kind: "run_agent", state: "done", payload: { agent: "codex", tier: "light" },
    report: { structured: true, feito: ["front pronto"], nao_feito: [], precisa: [],
      actions: [{ id: "publish_front", label: "Publicar front", kind: "deploy", target: "z-cockpit-front",
        commit: "a".repeat(40), commit_short: "aaaaaaa", effect: "Publicar o front sem reiniciar a API.",
        steps: ["Publicar"], available: true, reason: null, job_id: null }] },
  };
  const actionJob = { id: 8, kind: "deploy", state: "approved", summary: "Publicar front — aaaaaaa", payload: { target: "z-cockpit-front", commit: "a".repeat(40) } };
  const api = async (path, opts = {}) => {
    const method = opts.method || "GET";
    calls.push(`${method} ${path}${opts.body ? " " + JSON.stringify(opts.body) : ""}`);
    if (method === "GET" && path === "jobs/7") return source;
    if (method === "GET" && path === "jobs/8") return { ...actionJob, state: "running" };
    if (method === "POST" && path === "jobs/7/actions/publish_front") return { id: 8, kind: "deploy", state: "requested", summary: "Publicar front — aaaaaaa" };
    if (method === "POST" && path === "jobs/8/approve") {
      approveCalls += 1;
      if (approveCalls === 1) throw Object.assign(new Error("428"), { status: 428, data: { confirm_token: "tok" } });
      return actionJob;
    }
    if (method === "GET" && path === "tasks/3") return { id: 3, status: "em_andamento", title: "x", body: "" };
    throw new Error(`chamada inesperada: ${method} ${path}`);
  };
  const s = setup({ api });
  s.toasts.follow({ jobId: 7, taskId: 3, label: "Tarefa x", agent: "codex" });
  await s.tick();
  assert.match(s.container.textContent, /Publicar front/);
  assert.match(s.container.textContent, /z-cockpit-front/);
  assert.match(s.container.textContent, /aaaaaaa/);
  await s.toasts.syncTasks([{ id: 7, task_status: "feita" }]);
  assert.match(s.container.textContent, /Tarefa concluída/);
  assert.doesNotMatch(s.container.textContent, /Publicar front|próximos passos/);
  await s.toasts.syncTasks([{ id: 7, task_status: "aberta" }]);
  assert.match(s.container.textContent, /Publicar front/);
  await click(byLabel(s.container, "Publicar front"));
  assert.deepEqual(calls.filter((c) => c.startsWith("POST")), [
    "POST jobs/7/actions/publish_front",
    "POST jobs/8/approve {}",
    'POST jobs/8/approve {"confirm_token":"tok"}',
  ]);
  await s.tick();
  assert.match(s.container.textContent, /Ação|ação/);
});

test("approval on a card confirms completion and offers only the next ready step", async () => {
  const task = { id: 3, ref: "alpha#24.05", status: "aberta", completion_job_id: 7, parent_id: 2 };
  const s = setup({ reply: {
    "jobs/7": { id: 7, state: "done", report: { structured: true, precisa: ["Aprovar a conclusão"] } },
    "tasks/3": task,
    "tasks/3/complete-run/7": { ...task, status: "feita" },
    "tasks/2": { progress: { next: { id: 4 } } },
    "tasks/4": { id: 4, ref: "alpha#24.06", title: "Validar", status: "aberta", deps_ready: true, assigned_to: "codex" },
    "tasks/4/dispatch": { job: { id: 8, state: "requested" } },
    "jobs/8/approve": {},
  } });
  s.toasts.follow({ jobId: 7, taskId: 3, label: "alpha#24.05" });
  await s.tick();
  assert.match(s.container.textContent, /Aguardando sua aprovação/);
  await click(byLabel(s.container, "Aprovar conclusão"));
  assert.match(s.container.textContent, /Tarefa concluída/);
  assert.match(s.container.textContent, /alpha#24.06/);
  assert.ok(!s.calls.some(p => p.includes("dispatch")));
  await click(byLabel(s.container, "Rodar"));
  assert.ok(s.calls.includes("POST tasks/4/dispatch"));
  assert.ok(s.calls.includes("POST jobs/8/approve"));
});

test("a linked proposal opens in place and waits for a separate run click", async () => {
  const proposal = { id: 9, ref: "beta#02", title: "Gerar catálogo", status: "proposta" };
  const s = setup({ reply: {
    "jobs/7": { id: 7, state: "done", report: { structured: true, delegations: [{ task_id: 9, ref: proposal.ref }] } },
    "tasks/3": { id: 3, status: "aguardando", delegations: [proposal] },
    "tasks/9/approve": { ...proposal, status: "aberta", deps_ready: true },
  } });
  s.toasts.follow({ jobId: 7, taskId: 3 });
  await s.tick();
  assert.match(s.container.textContent, /beta#02/);
  await click(byLabel(s.container, "Aprovar tarefa"));
  assert.ok(byLabel(s.container, "Rodar"));
  assert.ok(!s.calls.some(p => p.includes("dispatch")));
});

test("a refused approval stays actionable and never signals completion", async () => {
  const s = setup({ api: async path => {
    if (path === "jobs/7") return { id: 7, state: "done" };
    if (path === "tasks/3") return { id: 3, status: "aberta", completion_job_id: 7 };
    throw new Error("A tarefa mudou");
  } });
  s.toasts.follow({ jobId: 7, taskId: 3 });
  await s.tick();
  await click(byLabel(s.container, "Aprovar conclusão"));
  assert.doesNotMatch(s.container.textContent, /Tarefa concluída/);
  assert.ok(byLabel(s.container, "Aprovar conclusão"));
});

test("a created run stays visible if its approval fails, without dispatching twice", async () => {
  const task = { id: 3, status: "proposta", ref: "alpha#03", title: "Teste" };
  const calls = [];
  const s = setup({ api: async path => {
    calls.push(path);
    if (path === "jobs/8/approve") throw new Error("Sem acesso");
    return {
      "jobs/7": { id: 7, state: "done" }, "tasks/3": task,
      "tasks/3/approve": { ...task, status: "aberta" },
      "tasks/3/dispatch": { job: { id: 8, state: "requested" } },
      "jobs/8": { id: 8, state: "requested" },
    }[path];
  } });
  s.toasts.follow({ jobId: 7, taskId: 3 });
  await s.tick();
  await click(byLabel(s.container, "Aprovar tarefa"));
  await click(byLabel(s.container, "Rodar"));
  await s.tick();
  assert.ok(byLabel(s.container, "Aprovar execução"));
  assert.ok(!byLabel(s.container, "Rodar"));
  assert.equal(calls.filter(p => p.endsWith("dispatch")).length, 1);
});
