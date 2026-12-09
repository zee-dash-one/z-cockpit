// Toasts of agent runs: stay until closed, follow the run live, link to the task and to what to do next.
import { h } from "./dom.js";
import { refreshKnowledge, createDoneGate } from "./kn-saved.js";
import { alertBox, button, nextId } from "./ui.js";
import { errorMessage } from "./errors.js";
import { progress } from "./job-progress.js";
import { reportView } from "./run-report-ui.js";
import { createWatcher } from "./job-watch.js";

const JOB_WORD = { requested: "aguardando aprovação", approved: "na fila", running: "em execução", done: "terminou", failed: "falhou", rejected: "recusada", expired: "expirou" };

function goTo(href) {
  if (location.hash === href) window.dispatchEvent(new Event("hashchange")); // same screen: load it again
  else location.hash = href;
}

/** Dialog with the final report of one run. */
export function reportDialog(job, item = {}) {
  const tid = nextId("job-r");
  const dlg = h("dialog", { class: "z-dialog app-dialog", "aria-labelledby": tid },
    h("form", { method: "dialog", class: "z-dialog__form" },
      h("h4", { class: "z-dialog__title", id: tid }, `Relatório da execução #${job.id}${item.agent ? ` · ${item.agent}` : ""}`),
      h("div", { class: "z-dialog__body z-stack z-gap-3" }, reportView(job.report)),
      h("div", { class: "z-dialog__actions" }, h("button", { type: "submit", class: "z-btn" }, "Fechar"))));
  dlg.addEventListener("close", () => dlg.remove());
  document.body.appendChild(dlg);
  dlg.showModal();
}

/** Dialog with the task text, the run and (when it failed) the end of the error. */
async function taskDialog(api, item) {
  let task = null, problem = null, reports = [];
  try { task = await api(`tasks/${item.taskId}`); } catch (err) { problem = errorMessage(err); }
  try { reports = (await api(`tasks/${item.taskId}/reports`)).reports || []; } catch (_) { reports = []; }
  const job = item.job;
  const tid = nextId("job-t");
  const dlg = h("dialog", { class: "z-dialog app-dialog", "aria-labelledby": tid },
    h("form", { method: "dialog", class: "z-dialog__form" },
      h("h4", { class: "z-dialog__title", id: tid }, task ? `Tarefa ${task.code} · ${task.title}` : "Tarefa"),
      h("div", { class: "z-dialog__body z-stack z-gap-3" },
        problem ? alertBox("fail", "Não deu para ler a tarefa", problem) : null,
        task ? h("p", { class: "app-sub" }, `Situação da tarefa: ${task.status.replace("_", " ")}.`) : null,
        job ? h("p", { class: "app-sub" }, `Execução #${job.id}: ${JOB_WORD[job.state] || job.state}.`) : null,
        job && job.error ? h("pre", { class: "app-job-log" }, job.error) : null,
        reports.map((r) => reportView(r.report, { title: `Relatório da execução #${r.job_id} · ${r.agent || "agente"}` })),
        task && task.body ? h("pre", { class: "app-job-log" }, task.body) : null,
        h("p", { class: "app-sub" }, h("a", { href: "#/agentes/fila", onclick: () => dlg.close() }, "Ver na fila de execuções"))),
      h("div", { class: "z-dialog__actions" }, h("button", { type: "submit", class: "z-btn" }, "Fechar"))));
  dlg.addEventListener("close", () => dlg.remove());
  document.body.appendChild(dlg);
  dlg.showModal();
}

export function createJobToasts({ container, api, storage, setTimeout: later, go = goTo, now = () => Date.now(), onDone = () => refreshKnowledge() }) {
  const justDone = createDoneGate();
  const nodes = new Map(); // key -> { node, signature }
  let watcher = null;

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
      const b = button("Executar de novo", { kind: "primary", onclick: () => run(b, item, () => again(item)) });
      return b;
    }
    if (kind === "report") return button("Ver relatório", { kind: "primary", onclick: () => reportDialog(item.job, item) });
    if (kind === "refresh") return button("Atualizar documento", { kind: "primary", onclick: () => go(item.docHref) });
    return button("Ver falha", { onclick: () => taskDialog(api, item) });
  }

  function build(item, p) {
    const text = h("span", { class: "z-alert__text app-break", "aria-live": "off" }, p.text);
    const problem = h("span", { class: "z-alert__text", role: "alert" });
    const box = alertBox(p.tone, p.title, null, { role: "status" });
    const actions = p.actions.map((a) => actionButton(a, item));
    if (item.taskId && !p.actions.includes("failure")) actions.push(button("Ver tarefa", { onclick: () => taskDialog(api, item) }));
    for (const el of [h("span", { class: "z-alert__text app-break app-sub" }, [item.agent, item.label].filter(Boolean).join(" · ")),
      text, problem, h("div", { class: "app-actions" }, actions)]) box.children[1].appendChild(el);
    box.appendChild(h("button", { type: "button", class: "z-btn z-btn--sm app-toast-close", "aria-label": "Fechar aviso", title: "Fechar aviso", onclick: () => watcher.close(item.key) }, "×"));
    return { box, text, problem };
  }

  function paint(items) {
    for (const [key, n] of nodes) if (!items.some((i) => i.key === key)) { container.removeChild(n.node); nodes.delete(key); }
    for (const item of items) {
      if (justDone(item)) onDone(item);
      const p = progress({ job: item.job, sending: item.sending, sendError: item.sendError, offline: item.offline, hasDoc: !!item.docHref, now: now() });
      const signature = [p.title, p.tone, p.actions.join(), item.taskId].join("|");
      const old = nodes.get(item.key);
      if (old && old.signature === signature) { old.text.textContent = p.text; continue; } // keep focus and buttons
      const holder = old ? old.node : container.appendChild(h("div", { class: "app-toast" }));
      const fresh = build(item, p);
      holder.replaceChildren(fresh.box);
      nodes.set(item.key, { node: holder, text: fresh.text, problem: fresh.problem, signature });
    }
  }

  watcher = createWatcher({ api, storage, setTimeout: later, onChange: paint });
  return watcher;
}

/** Asks a run of a task and approves it (the user's click is the approval). Returns the job. */
export async function runTask(api, taskId, { agent = "opencode", tier = "light" } = {}) {
  const out = await api(`tasks/${taskId}/dispatch`, { method: "POST", body: { agent, tier } });
  if (out.job.state === "requested") await api(`jobs/${out.job.id}/approve`, { method: "POST" });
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
  const container = document.getElementById("toasts");
  if (!container) return null;
  // loaded on demand: keeps this module importable in the node tests
  const api = (...args) => import("/cockpit/lib/cockpit-api.js").then((m) => m.api(...args));
  shared = createJobToasts({ container, api, storage: window.localStorage, setTimeout: (fn, ms) => window.setTimeout(fn, ms) });
  return shared;
}
