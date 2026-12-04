// Assign a task to an agent: inline menu and short dialog. This only WRITES the assignee (PATCH/POST tasks with assigned_to).
// Nothing here runs anything; running is a separate, approved phase. Everything from the API enters the page through h().
import { h } from "./dom.js";
import { errorMessage } from "./errors.js";
import { button, withBusy } from "./ui.js";
import { EXEC_AGENTS } from "./agents-view.js";
import { taskCreateBody } from "./forms.js";
import { TASK_TEMPLATES, templateLabel, templateById } from "./task-templates.js";

export const LAST_KEY = "cockpit.assign.last";
export const OPEN_STATUS = ["proposta", "aberta", "em_andamento"];
const storage = () => { try { return sessionStorage; } catch (_) { return null; } };
const NOBODY = "Ninguém";

const readLast = () => { try { return storage()?.getItem(LAST_KEY) || ""; } catch (_) { return ""; } };
const writeLast = (slug) => { try { if (slug) storage()?.setItem(LAST_KEY, slug); } catch (_) { /* private mode */ } };
async function apiOf(ctx) { return ctx && ctx.api ? ctx.api : (await import("/cockpit/lib/cockpit-api.js")).api; }

/** Executable agents + active agents of `GET /api/agents` (revoked ones skipped), without duplicates. Accepts slugs or agent objects. */
export function agentSlugs(active = []) {
  const out = [...EXEC_AGENTS];
  for (const a of active || []) {
    const slug = typeof a === "string" ? a : a && !a.revoked_at ? a.slug : null;
    if (slug && !out.includes(slug)) out.push(slug);
  }
  return out;
}

/** Last used first (when it is one of the options), the rest in order, no duplicates. */
export function orderAgents(slugs, last) {
  const list = [...new Set(slugs)];
  return last && list.includes(last) ? [last, ...list.filter((s) => s !== last)] : list;
}

/** PATCH body of an assignment: only `assigned_to`; null clears it. */
export const assignBody = (agent) => ({ assigned_to: agent || null });

/** Task text of a template choice, with an optional typed title. Plain strings: the DOM layer renders them as text. */
export function templateTask(templateId, typedTitle = "") {
  const t = templateById(templateId);
  return { title: (typedTitle || "").trim() || (t ? t.title : ""), body: t ? t.body : "" };
}

/** `<details class="app-menu">` with one button per agent; "Ninguém" last. Esc closes and returns focus to the summary. */
export function agentMenu({ agents, current = null, onPick, label } = {}) {
  const summary = h("summary", null, label || (current ? `Atribuída a ${current}` : "Atribuir"));
  const details = h("details", { class: "app-menu", "data-assign": "menu" }, summary);
  const pick = (slug, e) => { const t = e && e.currentTarget; details.open = false; return onPick(slug, t ? { currentTarget: t } : e); };
  const items = orderAgents(agents || [], readLast()).map((slug) => button(slug, { kind: slug === current ? "primary" : "", onclick: (e) => pick(slug, e) }));
  items.push(button(NOBODY, { onclick: (e) => pick(null, e) }));
  details.appendChild(h("div", { class: "app-menu__list" }, items));
  details.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && details.open) { details.open = false; summary.focus(); }
  });
  return details;
}

/** Menu that saves on pick: PATCH tasks/{id} { assigned_to }, busy button, toast, reload. No confirmation (undo with "Ninguém"). */
export function assignInline(ctx, task, agents) {
  return agentMenu({
    agents, current: task.assigned_to || null,
    onPick: async (slug, e) => {
      const btn = (e && e.currentTarget) || h("button");
      const api = await apiOf(ctx);
      await withBusy(btn, async () => {
        try {
          await api(`tasks/${task.id}`, { method: "PATCH", body: assignBody(slug) });
          writeLast(slug);
          ctx.notify("ok", slug ? "Tarefa atribuída" : "Responsável removido", `${task.title}${slug ? ` → ${slug}` : ""}`);
          ctx.reload();
        } catch (err) {
          ctx.notify("fail", "Não deu certo", errorMessage(err));
        }
      });
    },
  });
}

const taskLabel = (t) => `${t.scope === "servidor" ? t.code : `${t.project}/${t.code}`} ${t.title}`;

/** Short dialog: existing open task or a new one from a template, plus the agent. Saves with PATCH or POST tasks. */
export async function assignDialog(ctx, { project = "", agent = "", tasks, projects, agents } = {}) {
  const api = await apiOf(ctx);
  let taskList = tasks, projectList = projects;
  try {
    if (!taskList) taskList = (await api("tasks")).tasks || [];
    if (!projectList) projectList = ((await api("projects")).projects || []).map((p) => p.slug);
  } catch (err) { ctx.notify("fail", "Não deu certo", errorMessage(err)); return null; }
  const open = taskList.filter((t) => OPEN_STATUS.includes(t.status) && (!project || t.project === project));
  const slugs = orderAgents(agentSlugs(agents), readLast());
  const { formDialog } = await import("./crud.js");
  const result = await formDialog({
    title: "Atribuir tarefa", intro: "Só grava o responsável. Nada é executado.", submitLabel: "Atribuir",
    values: { mode: open.length ? "existing" : "new", task: open[0] ? String(open[0].id) : "", template: "branco", project, title: "", agent: agent || "" },
    fields: [
      { name: "mode", label: "Tarefa", type: "select", options: [{ value: "existing", label: "Existente" }, { value: "new", label: "Nova a partir de modelo" }] },
      { name: "task", label: "Tarefa existente", type: "select", options: open.length ? open.map((t) => ({ value: String(t.id), label: taskLabel(t) })) : [{ value: "", label: "nenhuma tarefa aberta" }], show: (v) => v.mode === "existing" },
      { name: "template", label: "Modelo", type: "select", options: TASK_TEMPLATES.map((t) => ({ value: t.id, label: templateLabel(t) })), show: (v) => v.mode === "new" },
      { name: "project", label: "Projeto", type: "select", options: [{ value: "", label: "escolha..." }, ...projectList.map((s) => ({ value: s, label: s }))], show: (v) => v.mode === "new" },
      { name: "title", label: "Título", type: "text", maxlength: 200, hint: "Vazio usa o título do modelo.", show: (v) => v.mode === "new" },
      { name: "agent", label: "Agente", type: "select", options: [{ value: "", label: "escolha..." }, ...slugs.map((s) => ({ value: s, label: s }))] },
    ],
    validate: (v) => {
      const e = {};
      if (!v.agent) e.agent = "Escolha o agente.";
      if (v.mode === "existing" && !v.task) e.task = "Escolha a tarefa.";
      if (v.mode === "new") {
        if (!v.project) e.project = "Escolha o projeto.";
        const title = templateTask(v.template, v.title).title;
        if (Array.from(title).length < 3) e.title = "Título: no mínimo 3 caracteres.";
        else if (Array.from(title).length > 200) e.title = "Título: no máximo 200 caracteres.";
      }
      return e;
    },
    onSubmit: async (v) => {
      let saved;
      if (v.mode === "existing") saved = await api(`tasks/${encodeURIComponent(v.task)}`, { method: "PATCH", body: assignBody(v.agent) });
      else {
        const t = templateTask(v.template, v.title);
        saved = await api("tasks", { method: "POST", body: taskCreateBody({ scope: "projeto", project: v.project, title: t.title, body: t.body, status: "aberta", assigned_to: v.agent }) });
      }
      writeLast(v.agent);
      return saved;
    },
  });
  if (result !== null) {
    ctx.notify("ok", "Tarefa atribuída", result && result.title ? result.title : "");
    ctx.reload();
  }
  return result;
}
