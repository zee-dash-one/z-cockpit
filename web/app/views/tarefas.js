// Tarefas: list with filters (project, status, origin) and create / edit / change status / approve.
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { chip, ageBadge, blockError, dataTable, button, alertBox } from "../lib/ui.js";
import { runForm, doWrite, filterSelect } from "../lib/crud.js";
import { validateTask, taskCreateBody, taskPatchBody, TASK_STATUS, TASK_PRIORITY } from "../lib/forms.js";
import { agoText } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.slowMs };

const filters = { project: "", status: "", origin: "" }; // survive refreshes ("" = all)
const STATUS_WORD = { proposta: "proposta", aberta: "aberta", em_andamento: "em andamento", feita: "feita", descartada: "descartada" };
const STATUS_TONE = { proposta: "info", aberta: "neutral", em_andamento: "active", feita: "ok", descartada: "neutral" };

const originKind = (t) => String(t.origin || "").split(":")[0] || "?";
const taskRef = (t) => (t.scope === "servidor" ? t.code : `${t.project}/${t.code}`);

export default {
  title: "Tarefas",
  load() { return loadAll({ tasks: () => api("tasks"), projects: () => api("projects") }); },

  render(r, route, ctx) {
    if (!r.tasks.ok) return h("div", { class: "app-screen" }, blockError("Tarefas indisponíveis", r.tasks.error));
    const all = r.tasks.data.tasks || [];
    const slugs = r.projects.ok ? r.projects.data.projects.map((p) => p.slug).sort() : [...new Set(all.map((t) => t.project).filter(Boolean))].sort();
    const origins = [...new Set(all.map(originKind))].sort();
    const shown = all.filter((t) => (!filters.project || (filters.project === "__servidor" ? t.scope === "servidor" : t.project === filters.project))
      && (!filters.status || t.status === filters.status) && (!filters.origin || originKind(t) === filters.origin));
    const rerender = () => ctx.reload();
    return h("div", { class: "app-screen" },
      h("div", { class: "app-toolbar" },
        filterSelect({ label: "Projeto", value: filters.project, onChange: (v) => { filters.project = v; rerender(); }, options: [{ value: "", label: "todos" }, { value: "__servidor", label: "servidor (sem projeto)" }, ...slugs.map((s) => ({ value: s, label: s }))] }),
        filterSelect({ label: "Estado", value: filters.status, onChange: (v) => { filters.status = v; rerender(); }, options: [{ value: "", label: "todos" }, ...TASK_STATUS.map((s) => ({ value: s, label: STATUS_WORD[s] }))] }),
        filterSelect({ label: "Origem", value: filters.origin, onChange: (v) => { filters.origin = v; rerender(); }, options: [{ value: "", label: "todas" }, ...origins.map((o) => ({ value: o, label: o }))] }),
        h("span", { class: "app-grow" }), r.tasks.data.sampled_at ? ageBadge({ at: r.tasks.data.sampled_at, live: true }) : null,
        button("Nova tarefa", { kind: "primary", small: false, onclick: () => createTask(ctx, slugs) })),
      r.projects.ok ? null : alertBox("warn", "Lista de projetos indisponível", "A lista de projetos do formulário usa só os que já têm tarefa."),
      dataTable({
        title: "Tarefas", label: "Tabela de tarefas", searchLabel: "Buscar tarefa", keep: "tasks", rows: shown, pageSize: 25, emptyText: "Nenhuma tarefa com esses filtros.",
        columns: [
          { label: "Código", value: (t) => taskRef(t), cell: (t) => h("span", { class: "app-mono app-nowrap" }, taskRef(t)) },
          { label: "Título", value: (t) => t.title, cell: (t) => h("span", { class: "app-break" }, t.title) },
          { label: "Estado", value: (t) => t.status, cell: (t) => chip(STATUS_TONE[t.status] || "neutral", STATUS_WORD[t.status] || t.status) },
          { label: "Prioridade", value: (t) => ({ alta: 0, media: 1, baixa: 2 }[t.priority] ?? 3), cell: (t) => t.priority || "sem prioridade" },
          { label: "Origem", value: (t) => t.origin || "", cell: (t) => h("div", { class: "app-stack-tight" }, h("span", { class: "app-break" }, t.origin || "sem dado"), t.proposed_by ? h("span", { class: "app-sub" }, `proposta de ${t.proposed_by}`) : null) },
          { label: "Atualizado", value: (t) => t.updated_at || "", cell: (t) => agoText(t.updated_at) },
          { label: "Ações", sort: false, cell: (t) => h("div", { class: "app-actions" },
            button("Editar", { onclick: () => editTask(ctx, t) }),
            t.status === "proposta" ? button("Aprovar", { kind: "primary", onclick: (e) => doWrite(ctx, e.currentTarget, () => api(`tasks/${t.id}/approve`, { method: "POST" }), "Tarefa aprovada", `${taskRef(t)} ${t.title}`) }) : null) },
        ],
      }),
      h("p", { class: "app-sub" }, "A API não guarda nem devolve o histórico de alterações da tarefa; só quem criou (origem) e quando mudou."));
  },
};

const statusOptions = (list) => list.map((s) => ({ value: s, label: STATUS_WORD[s] }));
const priorityOptions = [{ value: "", label: "sem prioridade" }, ...TASK_PRIORITY.map((p) => ({ value: p, label: p }))];

function createTask(ctx, slugs) {
  return runForm(ctx, {
    title: "Nova tarefa", submitLabel: "Criar tarefa", values: { scope: "projeto", status: "aberta", project: filters.project && filters.project !== "__servidor" ? filters.project : "" },
    fields: [
      { name: "scope", label: "Escopo", type: "select", options: [{ value: "projeto", label: "projeto" }, { value: "servidor", label: "servidor (sem projeto)" }] },
      { name: "project", label: "Projeto", type: "select", options: [{ value: "", label: "escolha..." }, ...slugs.map((s) => ({ value: s, label: s }))], show: (v) => v.scope === "projeto" },
      { name: "title", label: "Título", type: "text", maxlength: 200, hint: "3 a 200 caracteres." },
      { name: "body", label: "Objetivo e checklist (markdown, opcional)", type: "textarea", rows: 6, counter: true },
      { name: "status", label: "Estado inicial", type: "select", options: statusOptions(["aberta", "proposta"]), hint: "Proposta espera aprovação." },
      { name: "priority", label: "Prioridade", type: "select", options: priorityOptions },
      { name: "depends_on", label: "Depende dos códigos (separe por vírgula)", type: "text", placeholder: "01, 02" },
    ],
    validate: (v) => validateTask(v),
    onSubmit: (v) => api("tasks", { method: "POST", body: taskCreateBody(v) }),
  }, "Tarefa criada", (t) => `${taskRef(t)} ${t.title}`);
}

function editTask(ctx, t) {
  return runForm(ctx, {
    title: `Editar ${taskRef(t)}`, intro: `${t.scope === "servidor" ? "Tarefa de servidor" : `Projeto ${t.project}`} · origem ${t.origin || "sem dado"}`, submitLabel: "Salvar",
    values: { title: t.title, body: t.body || "", status: t.status, priority: t.priority || "", depends_on: (t.depends_on || []).join(", ") },
    fields: [
      { name: "title", label: "Título", type: "text", maxlength: 200 },
      { name: "body", label: "Objetivo e checklist (markdown)", type: "textarea", rows: 8, counter: true },
      { name: "status", label: "Estado", type: "select", options: statusOptions(TASK_STATUS) },
      { name: "priority", label: "Prioridade", type: "select", options: priorityOptions },
      { name: "depends_on", label: "Depende dos códigos (vírgula)", type: "text" },
    ],
    validate: (v) => {
      const e = validateTask(v, { editing: true });
      if (!Object.keys(e).length && !Object.keys(taskPatchBody(t, v)).length) e.title = "Nada mudou.";
      return e;
    },
    onSubmit: (v) => api(`tasks/${t.id}`, { method: "PATCH", body: taskPatchBody(t, v) }),
  }, "Tarefa salva", () => `${taskRef(t)} ${t.title}`);
}

