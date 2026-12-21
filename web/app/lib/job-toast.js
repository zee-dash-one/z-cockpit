// Toasts of agent runs: stay until closed, follow the run live, link to the task and to what to do next.
import { h, icon } from "./dom.js";
import { refreshKnowledge, createDoneGate } from "./kn-saved.js";
import { alertBox, button, nextId } from "./ui.js";
import { errorMessage } from "./errors.js";
import { progress, taskStatusWord } from "./job-progress.js";
import { approvalPanel } from "./report-approval.js";
import { reportView } from "./run-report-ui.js";
import { deliveryActionsView } from "./delivery-actions-ui.js";
import { createWatcher } from "./job-watch.js";
import { openRunDialog, canSendAgain } from "./run-dialog.js";
import { linkifyRefs, taskRefOf, taskLink } from "./refs.js";

const JOB_WORD = { requested: "aguardando aprovação", approved: "na fila", running: "em execução", done: "terminou", failed: "falhou", rejected: "recusada", expired: "expirou" };
export const STACK_KEY = "cockpit.jobs.stack";
const CHEVRON_HIDE = "M9 6l6 6-6 6";
const CHEVRON_SHOW = "M15 6l-6 6 6 6";

function goTo(href) {
  if (location.hash === href) window.dispatchEvent(new Event("hashchange")); // same screen: load it again
  else location.hash = href;
}

// loaded on demand: keeps this module importable in the node tests
const defaultApi = (...args) => import("/cockpit/lib/cockpit-api.js").then((m) => m.api(...args));

/** Options of "Enviar novo pedido": the agents that can run, the one that ran last, and what sending does. Null = not offered. */
async function sendOptions(api, task, job, agent) {
  if (!canSendAgain(task)) return null;
  let slugs = [];
  try {
    const { agentSlugs, dispatchOffered } = await import("./assign-ui.js");
    const got = await api("agents");
    slugs = agentSlugs(Array.isArray(got) ? got : (got && got.agents) || []).filter(dispatchOffered);
  } catch (_) { slugs = []; }
  const payload = (job && job.payload) || {};
  const last = agent || payload.agent || "";
  if (last && !slugs.includes(last) && slugs.length) slugs = [last, ...slugs];
  if (!slugs.length) return null;
  return {
    agents: slugs, agent: slugs.includes(last) ? last : slugs[0], tier: payload.tier || "light",
    onSend: async ({ agent: chosen, tier, instruction }) => {
      const next = await runTask(api, task.id, { agent: chosen, tier, instruction });
      followJob(next, { taskId: task.id, agent: chosen });
    },
  };
}

async function taskOf(api, taskId) {
  if (!taskId) return null;
  try { return await api(`tasks/${taskId}`); } catch (_) { return null; }
}

/** Dialog with the final report of one run, with the footer to send a new request to the agent. */
export async function reportDialog(job, item = {}, api = defaultApi) {
  const task = await taskOf(api, item.taskId ?? (job && job.payload && job.payload.task_id));
  const agent = item.agent || (job && job.payload && job.payload.agent) || "";
  const status = h("span", null, taskStatusWord(task?.status) || task?.status || "");
  const body = h("div", { class: "z-stack z-gap-3" });
  const draw = (current, panel) => {
    status.textContent = taskStatusWord(current?.status) || current?.status || "";
    body.replaceChildren(reportView(job.report, {
      taskStatus: current?.status ?? job.task_status, jobId: job.id, api, follow: followJob, panel,
    }));
  };
  const panel = approvalPanel({
    task, job, api,
    onChange: (updated, controls) => {
      draw(updated, controls);
      (item.watcher || shared)?.syncTasks([{ id: job.id, task_status: updated.status }]);
    },
    run: async (next, options) => {
      const queued = await runTask(api, next.id, { ...options, followPending: true });
      followJob(queued, { taskId: next.id, agent: options.agent });
      return queued;
    },
  });
  draw(task, panel);
  openRunDialog({
    title: `Relatório da execução #${job.id}${agent ? ` · ${agent}` : ""}`,
    subtitle: task ? ["Tarefa ", taskLink(taskRefOf(task)), ` · ${task.title} · `, status] : "",
    body,
    send: await sendOptions(api, task, job, agent),
  });
}

/** Dialog with the task text, the runs and (when it failed) the end of the error. */
export async function taskDialog(api, item) {
  let task = null, problem = null, reports = [];
  try { task = await api(`tasks/${item.taskId}`); } catch (err) { problem = errorMessage(err); }
  try { reports = (await api(`tasks/${item.taskId}/reports`)).reports || []; } catch (_) { reports = []; }
  const job = item.job;
  const body = [
    problem ? alertBox("fail", "Não deu para ler a tarefa", problem) : null,
    task ? h("p", { class: "app-sub" }, `Situação da tarefa: ${task.status.replace("_", " ")}.`) : null,
    job ? h("p", { class: "app-sub" }, `Execução #${job.id}: ${JOB_WORD[job.state] || job.state}.`) : null,
    job && job.error ? h("pre", { class: "app-job-log app-run__text" }, job.error) : null,
    reports.map((r) => reportView(r.report, { taskStatus: task?.status, title: `Relatório da execução #${r.job_id} · ${r.agent || "agente"}`, jobId: r.job_id, api, follow: followJob })),
    task && task.body ? h("pre", { class: "app-job-log app-run__text" }, task.body) : null,
    h("p", { class: "app-sub" }, h("a", { href: "#/agentes/fila", onclick: (e) => { const d = e.target.closest("dialog"); if (d) d.close(); } }, "Ver na fila de execuções")),
  ];
  openRunDialog({
    title: task ? `Tarefa ${taskRefOf(task)} · ${task.title}` : "Tarefa",
    subtitle: task && task.project ? `Projeto ${task.project}` : "",
    body,
    send: await sendOptions(api, task, job, item.agent),
  });
}

export function createJobToasts({ container, api, storage, setTimeout: later, go = goTo, now = () => Date.now(), onDone = () => refreshKnowledge() }) {
  const justDone = createDoneGate();
  const nodes = new Map(); // key -> { node, signature }
  let watcher = null;
  let collapsed = false;
  try { collapsed = storage.getItem(STACK_KEY) === "1"; } catch (_) { collapsed = false; }

  const stackId = nextId("watch");
  const stack = h("div", { class: "app-watch__stack", id: stackId });
  const count = h("span", { class: "app-watch__count", "aria-hidden": "true" });
  const chevron = icon(CHEVRON_HIDE);
  const toggle = h("button", {
    type: "button", class: "app-watch__toggle", "aria-controls": stackId, "aria-expanded": "true",
    onclick: () => setCollapsed(!collapsed, { focusToggle: true }),
  }, chevron, count);
  const cls = container.getAttribute("class") || "";
  if (!/\bapp-watch\b/.test(cls)) container.setAttribute("class", `${cls} app-watch`.trim());
  if (!container.getAttribute("aria-label")) container.setAttribute("aria-label", "Acompanhamento de execuções");
  container.appendChild(stack);
  container.appendChild(toggle);
  container.setAttribute("hidden", "");
  setCollapsed(collapsed);

  function focusedInsideStack() {
    const active = typeof document !== "undefined" ? document.activeElement : null;
    return !!(active && stack.contains && stack.contains(active));
  }

  function paintToggle(n) {
    const many = n === 1 ? "1 execução" : `${n} execuções`;
    toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
    toggle.setAttribute("aria-label", collapsed ? `Mostrar acompanhamento, ${many}` : "Recolher acompanhamento");
    toggle.setAttribute("title", collapsed ? `Mostrar acompanhamento (${many})` : "Recolher acompanhamento");
    chevron.replaceChildren();
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", collapsed ? CHEVRON_SHOW : CHEVRON_HIDE);
    chevron.appendChild(path);
    count.textContent = collapsed && n ? String(n) : "";
  }

  function setCollapsed(next, { focusToggle = false } = {}) {
    const steal = next && focusedInsideStack();
    collapsed = !!next;
    try { storage.setItem(STACK_KEY, collapsed ? "1" : "0"); } catch (_) { /* private mode */ }
    container.setAttribute("data-collapsed", collapsed ? "true" : "false");
    if (collapsed) {
      stack.setAttribute("aria-hidden", "true");
      stack.setAttribute("inert", "");
    } else {
      stack.removeAttribute("aria-hidden");
      stack.removeAttribute("inert");
    }
    paintToggle(nodes.size);
    if ((focusToggle || steal) && toggle.focus) toggle.focus();
  }

  const run = async (btn, item, work) => {
    btn.disabled = true;
    try { await work(); } catch (err) {
      btn.disabled = false;
      const n = nodes.get(item.key);
      if (n) n.problem.textContent = `Não deu certo: ${errorMessage(err)}`;
    }
  };

  const approve = async (jobId) => api(`jobs/${jobId}/approve`, { method: "POST" });

  async function again(item) {
    const payload = (item.job && item.job.payload) || {};
    const agent = payload.agent || item.agent || "opencode";
    const job = await runTask(api, item.taskId, { agent, tier: payload.tier || "light" });
    const { label, docHref, taskId } = item;
    watcher.close(item.key);
    watcher.follow({ jobId: job.id, taskId, label, docHref, agent });
  }

  function actionButton(kind, item) {
    if (kind === "approve") {
      const b = button("Aprovar execução", { kind: "primary", onclick: () => run(b, item, () => approve(item.jobId)) });
      return b;
    }
    if (kind === "cancel") {
      const b = button("Cancelar agendamento", { onclick: () => run(b, item, () => api(`jobs/${item.jobId}/reject`, { method: "POST" })) });
      return b;
    }
    if (kind === "retry") {
      const b = button("Verificar entrega e retomar", { kind: "primary", onclick: () => run(b, item, () => again(item)) });
      return b;
    }
    if (kind === "report") return button("Ver relatório", { kind: "primary", onclick: () => reportDialog(item.job, { ...item, watcher }, api) });
    if (kind === "refresh") return button("Atualizar documento", { kind: "primary", onclick: () => go(item.docHref) });
    return button("Ver falha", { onclick: () => taskDialog(api, item) });
  }

  function followDelivery(job, extra = {}) {
    return watcher.follow({
      jobId: job.id, taskId: null, agent: null, docHref: null,
      label: extra.label || job.summary || `ação #${job.id}`,
    });
  }

  function build(item, p) {
    const text = h("span", { class: "z-alert__text app-break", "aria-live": "off" }, ...linkifyRefs(p.text));
    const problem = h("span", { class: "z-alert__text", role: "alert" });
    const box = alertBox(p.tone, p.title, null, { role: "status" });
    const actions = p.actions.map((a) => actionButton(a, item));
    if (item.taskId && !p.actions.includes("failure")) actions.push(button("Ver tarefa", { onclick: () => taskDialog(api, item) }));
    const panel = (item.continuationStatus === item.task?.status && item.continuation) || approvalPanel({
      task: item.task, job: item.job, api,
      onChange: (updated, controls) => {
        item.continuation = controls;
        item.continuationStatus = updated.status;
        item.task = updated;
        paint(watcher.items());
      },
      run: async (next, options) => {
        const queued = await runTask(api, next.id, { ...options, followPending: true });
        watcher.follow({ jobId: queued.id, taskId: next.id, agent: options.agent, label: next.ref });
        return queued;
      },
    });
    const delivery = (item.task?.status ?? item.job?.task_status) !== "feita" && item.job && item.job.report
      ? deliveryActionsView(item.job.report, { jobId: item.job.id, api, follow: followDelivery })
      : null;
    for (const el of [h("span", { class: "z-alert__text app-break app-sub" }, item.agent ? `${item.agent} · ` : "", ...linkifyRefs(item.label || "")),
      text, problem, panel, delivery, h("div", { class: "app-actions" }, actions)]) {
      if (el) box.children[1].appendChild(el);
    }
    box.appendChild(h("button", { type: "button", class: "app-toast-close", "aria-label": "Fechar aviso", title: "Fechar aviso", onclick: () => watcher.close(item.key) }, "×"));
    return { box, text, problem };
  }

  function paint(items) {
    for (const [key, n] of nodes) if (!items.some((i) => i.key === key)) { stack.removeChild(n.node); nodes.delete(key); }
    for (const item of items) {
      if (justDone(item)) onDone(item);
      const p = progress({ job: item.job, sending: item.sending, sendError: item.sendError, offline: item.offline, hasDoc: !!item.docHref, now: now(), taskStatus: item.task && item.task.status });
      if (item.task?.completion_job_id === item.job?.id && item.job?.state === "done" &&
          ["aberta", "em_andamento"].includes(item.task?.status)) {
        p.title = "Aguardando sua aprovação";
        p.text = "O agente pediu a conclusão da tarefa. Confira o relatório antes de aprovar.";
      }
      const deliverySig = item.job && item.job.report && Array.isArray(item.job.report.actions)
        ? item.job.report.actions.map((a) => [a && a.id, a && a.available, a && a.job_id, a && a.job_state].join(":")).join(",")
        : "";
      const signature = [p.title, p.tone, p.actions.join(), item.taskId, item.task && item.task.status, deliverySig].join("|");
      const old = nodes.get(item.key);
      if (old && old.signature === signature) { if (old.text.textContent !== p.text) old.text.replaceChildren(...linkifyRefs(p.text)); continue; } // keep focus and buttons
      const holder = old ? old.node : stack.appendChild(h("div", { class: "app-toast" }));
      const fresh = build(item, p);
      holder.replaceChildren(fresh.box);
      nodes.set(item.key, { node: holder, text: fresh.text, problem: fresh.problem, signature });
    }
    if (!items.length) container.setAttribute("hidden", "");
    else container.removeAttribute("hidden");
    setCollapsed(collapsed);
  }

  watcher = createWatcher({ api, storage, setTimeout: later, onChange: paint });
  return watcher;
}

/** Asks a run of a task and approves it (the user's click is the approval). Returns the job. */
export async function runTask(api, taskId, { agent = "opencode", tier = "light", instruction = "", followPending = false } = {}) {
  const text = String(instruction || "").trim();
  const out = await api(`tasks/${taskId}/dispatch`, { method: "POST", body: text ? { agent, tier, instruction: text } : { agent, tier } });
  if (out.job.state === "requested") {
    try { await api(`jobs/${out.job.id}/approve`, { method: "POST" }); }
    catch (err) {
      if (!followPending) throw err;
      return { ...out.job, approvalProblem: errorMessage(err) };
    }
  }
  return out.job;
}

/** Follows a run in the app's toasts. False when there is no toast area (tests). */
export function followJob(job, extra = {}) {
  const toasts = jobToasts();
  if (!toasts || !job || !job.id) return false;
  const payload = job.payload || {};
  toasts.follow({ jobId: job.id, taskId: payload.task_id ?? null, agent: payload.agent ?? null, label: job.summary || `execução #${job.id}`, docHref: null, ...extra });
  return true;
}

let shared = null;
/** The app's toasts (in #toasts), or null outside the browser. */
export function jobToasts() {
  if (shared || typeof document === "undefined" || !document.getElementById) return shared;
  const container = document.getElementById("watch") || document.getElementById("toasts");
  if (!container) return null;
  // loaded on demand: keeps this module importable in the node tests
  const api = (...args) => import("/cockpit/lib/cockpit-api.js").then((m) => m.api(...args));
  shared = createJobToasts({ container, api, storage: window.localStorage, setTimeout: (fn, ms) => window.setTimeout(fn, ms) });
  return shared;
}
