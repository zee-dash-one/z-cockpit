// Project flow on screen: create a project, activate with a swap (rule of 3) and the "next step" panel
// (run with OpenCode -> approve -> follow). Logic lives in project-flow.js (pure).
import { followJob } from "./job-toast.js";
import { lastError, isScheduled } from "./job-progress.js";
import { askAgent } from "./ask-panel.js";
import { projectContext } from "./agent-ask.js";
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "./dom.js";
import { formDialog, doWrite } from "./crud.js";
import { errorMessage } from "./errors.js";
import { alertBox, button, panel, empty, withBusy } from "./ui.js";
import { flowState } from "./status-ui.js";
import { agoText } from "./format.js";
import { projectSlug, nextStep, jobOfTask, needsSwap, runAgentFor } from "./project-flow.js";
import { taskRefOf } from "./refs.js";

const enc = encodeURIComponent;
const CATEGORIES = [["outro", "Outro"], ["bot", "Bot"], ["saas", "SaaS"], ["game", "Jogo"], ["infra", "Infra"], ["devocional", "Devocional"]];
const NEW = "__nova__";
const OPEN = "__abrir__:";
const activeOf = (projects) => (projects || []).filter((p) => p.is_active);

/** "Novo projeto": a name (folder made from it) or an existing folder; optional activation with a swap. */
export async function newProjectDialog(ctx, { projects, folders, registered = [], base = "/data/git/z-one" }) {
  const swap = needsSwap(projects);
  const active = activeOf(projects);
  const res = await formDialog({
    title: "Novo projeto",
    intro: "O cockpit cria o projeto com a sequência padrão (brainstorming, PRD, plano de tarefas). A pasta é preparada sozinha na primeira execução.",
    submitLabel: "Criar projeto",
    values: { folder: NEW, name: "", category: "outro", activate: false, replaces: active[0] ? active[0].slug : "" },
    fields: [
      { name: "folder", label: `Pasta (em ${base})`, type: "select", hint: "Pastas já no cockpit abrem o projeto, sem criar outro.",
        options: [{ value: NEW, label: "Criar uma pasta nova" },
          ...(folders || []).map((f) => ({ value: f, label: `${base}/${f}` })),
          ...(registered || []).map((f) => ({ value: `${OPEN}${f}`, label: `${base}/${f}  (já no cockpit: abrir)` }))] },
      { name: "name", label: "Nome do projeto", show: (v) => !v.folder.startsWith(OPEN), maxlength: 80, placeholder: "Ex.: Bots do Discord", hint: "A pasta nova leva este nome em minúsculas, com hífens." },
      { name: "category", label: "Tipo", show: (v) => !v.folder.startsWith(OPEN), type: "select", options: CATEGORIES.map(([value, label]) => ({ value, label })) },
      { name: "activate", label: "Já deixar ativo", type: "checkbox", show: (v) => !v.folder.startsWith(OPEN) },
      { name: "replaces", label: "Qual ativo vai para o parking lot?", type: "select", options: active.map((p) => ({ value: p.slug, label: p.name || p.slug })), show: (v) => swap && v.activate && !v.folder.startsWith(OPEN) },
    ],
    validate: (v) => {
      if (v.folder.startsWith(OPEN)) return {};
      if (v.folder === NEW && !projectSlug(v.name)) return { name: "Escreva o nome do projeto." };
      return {};
    },
    onSubmit: (v) => {
      if (v.folder.startsWith(OPEN)) return { open: v.folder.slice(OPEN.length) };
      const slug = v.folder === NEW ? projectSlug(v.name) : v.folder;
      const body = { slug, name: (v.name || "").trim() || slug, category: v.category, activate: !!v.activate };
      if (v.activate && swap) body.replaces = v.replaces;
      return api("projects", { method: "POST", body });
    },
  });
  if (res && res.open) { location.hash = `#/portfolio/${enc(res.open)}`; return; }
  if (res && res.project) {
    ctx.notify("ok", "Projeto criado", `${res.project.name}: a tarefa 01 já está pronta para executar.`);
    location.hash = `#/portfolio/${enc(res.project.slug)}`;
  }
}

/** "Ativar": one click; with 3 active, one choice of which leaves. */
export function activateButton(ctx, p, projects) {
  const b = button("Ativar", { onclick: async () => {
    if (!needsSwap(projects)) {
      await doWrite(ctx, b, () => api(`projects/${enc(p.slug)}`, { method: "PATCH", body: { is_active: true } }), "Projeto ativo", `${p.name || p.slug} está nos ativos.`);
      return;
    }
    const active = activeOf(projects);
    const res = await formDialog({
      title: `Ativar ${p.name || p.slug}`, intro: "Já há 3 projetos ativos. Escolha qual vai para o parking lot.", submitLabel: "Trocar",
      values: { out: active[0] ? active[0].slug : "" },
      fields: [{ name: "out", label: "Sai dos ativos", type: "select", options: active.map((a) => ({ value: a.slug, label: a.name || a.slug })) }],
      onSubmit: async (v) => {
        await api(`projects/${enc(v.out)}`, { method: "PATCH", body: { is_active: false } });
        return api(`projects/${enc(p.slug)}`, { method: "PATCH", body: { is_active: true } });
      },
    });
    if (res) { ctx.notify("ok", "Troca feita", `${p.name || p.slug} está nos ativos.`); ctx.reload(); }
  } });
  return b;
}

const JOB_WORD = { requested: ["aguarda sua aprovação", "warn"], approved: ["na fila", "active"], running: ["executando", "active"],
  done: ["terminou", null], failed: ["falhou", "fail"], rejected: ["recusada", null], expired: ["expirou sem aprovação", null] };

/** A write whose news is the run toast: busy button, error toast, screen reload. */
const tracked = (ctx, btn, work) => withBusy(btn, async () => {
  try { await work(); ctx.reload(); } catch (err) { ctx.notify("fail", "Não deu certo", errorMessage(err)); }
});

/** The project's next step: one task, one button. Approve inline; follow the state; proposals to approve below. */
export function nextStepPanel(ctx, p, { tasks, jobs, repo }) {
  const { task, proposals } = nextStep(tasks, jobs);
  const repoLine = repo ? h("p", { class: "app-sub" }, repo.ready ? "Pasta do projeto: pronta."
    : `Pasta do projeto: será preparada na primeira execução (falta: ${(repo.missing || []).join(", ")}).`) : null;
  const body = [];
  if (!task) {
    body.push(empty(proposals.length ? "Nada para executar agora: aprove as propostas abaixo." : "Nenhuma tarefa aberta pronta para executar."));
  } else {
    const job = jobOfTask(jobs, task.id);
    const [word, tone] = isScheduled(job) ? ["agendada", null] : job ? JOB_WORD[job.state] || [job.state, null] : ["ainda não executada", null];
    body.push(h("div", { class: "app-row" }, h("strong", { class: "app-grow" }, `${task.code} · ${task.title}`), flowState(word, tone)));
    if (job && job.error && job.state === "failed") body.push(alertBox("fail", "A última execução falhou", lastError(job.error)));
    if (job && job.ended_at) body.push(h("p", { class: "app-sub" }, `Última execução ${agoText(job.ended_at)}.`));
    const actions = [];
    if (!job || ["done", "failed", "rejected", "expired"].includes(job.state)) {
      const { value: agent, label: agentName } = runAgentFor(task, job);
      const run = button(job && job.state === "failed" ? "Verificar entrega e retomar" : `Executar com ${agentName}`, { kind: "primary", onclick: () =>
        tracked(ctx, run, async () => {
          const out = await api(`tasks/${task.id}/dispatch`, { method: "POST", body: { agent, tier: "light" } });
          followJob(out.job, { taskId: task.id, agent, label: `Tarefa ${taskRefOf(task)}: ${task.title}` });
        }) });
      actions.push(run);
    }
    if (job && job.state === "requested") {
      const ok = button("Aprovar execução", { kind: "primary", onclick: () =>
        tracked(ctx, ok, async () => {
          await api(`jobs/${job.id}/approve`, { method: "POST" });
          followJob(job, { taskId: task.id, label: `Tarefa ${taskRefOf(task)}: ${task.title}` });
        }) });
      const no = button("Recusar", { onclick: () => doWrite(ctx, no, () => api(`jobs/${job.id}/reject`, { method: "POST" }), "Recusada", "A tarefa continua aberta.") });
      actions.push(ok, no);
    }
    if (actions.length) body.push(h("div", { class: "app-actions" }, actions));
  }
  if (proposals.length) {
    body.push(h("h3", null, `Propostas do agente (${proposals.length})`),
      h("ul", { class: "app-items" }, proposals.map((t) => {
        const ok = button("Aprovar", { onclick: () => doWrite(ctx, ok, () => api(`tasks/${t.id}/approve`, { method: "POST" }), "Tarefa aprovada", `${t.code} entrou na fila.`) });
        const no = button("Descartar", { onclick: () => doWrite(ctx, no, () => api(`tasks/${t.id}`, { method: "PATCH", body: { status: "descartada" } }), "Descartada", `${t.code} saiu da lista.`) });
        return h("li", null, h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, `${t.code} · ${t.title}`), ok, no));
      })));
  }
  body.push(h("div", { class: "app-actions" }, button("Pedir a um agente", { onclick: () => askAgent(projectContext({ slug: p.slug, name: p.name }), { notify: ctx.notify }) })));
  return panel({ title: "Próximo passo", meta: task ? `tarefa ${task.code}` : null }, repoLine, ...body);
}

export { errorMessage };
