// Tarefas: list with smart search and filters (project, status, origin) kept in sessionStorage; create / edit / change status / approve.
// Loaded lazily so the pure helpers can be imported by the node tests (the /cockpit path only exists in the browser).
const api = (...args) => import("/cockpit/lib/cockpit-api.js").then((m) => m.api(...args));
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { blockError, dataTable, button, alertBox } from "../lib/ui.js";
import { runForm, doWrite, filterSelect } from "../lib/crud.js";
import { validateTask, taskCreateBody, taskPatchBody, TASK_STATUS, TASK_PRIORITY } from "../lib/forms.js";
import { agoText } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";
import { countBadge, flowState, status } from "../lib/status-ui.js";
import { assignInline, agentSlugs, canRun, runAgentDefault, orderAgents, dispatchOffered, DISPATCH_TIERS, LAST_KEY } from "../lib/assign-ui.js";
import { runTask, followJob } from "../lib/job-toast.js";
import { searchBox, filterList, makeViewStore, installSlashShortcut, TASK_STATUS_TERMS } from "../lib/smart-search.js";

export const refresh = { intervalMs: REFRESH.slowMs };

const viewStore = makeViewStore("cockpit.tarefas.view", { q: "", project: "", status: "", origin: "" }); // "" = all
const storage = () => { try { return sessionStorage; } catch (_) { return null; } };
let searchEl = null; // current search input, for the "/" shortcut
const STATUS_WORD = { proposta: "proposta", aberta: "aberta", em_andamento: "em andamento", feita: "feita", descartada: "descartada" };
const STATUS_FLOW_TONE = { proposta: "info", em_andamento: "active" }; // colour only for these two
const TERM_KEY = { em_andamento: "andamento" };

const originKind = (t) => String(t.origin || "").split(":")[0] || "?";
/** Short origin: "import:.todo/01-fundacao.md" -> "import · 01-fundacao" (full value goes to title). */
export const shortOrigin = (origin) => {
  const o = String(origin || "");
  const i = o.indexOf(":");
  if (i < 0) return o;
  const rest = o.slice(i + 1).split("/").pop().replace(/\.md$/i, "");
  return rest ? `${o.slice(0, i)} · ${rest}` : o.slice(0, i);
};
/** Dash for empty values (secondary colour, named for screen readers); text only when there is a value. */
const dashCell = (label) => h("span", { class: "app-sub", role: "img", "aria-label": label, title: label }, "—");
export const priorityCell = (t) => (t.priority ? t.priority : dashCell("sem prioridade"));
export const responsibleCell = (t) => (t.assigned_to ? h("span", { class: "app-mono" }, t.assigned_to) : dashCell("sem responsável"));
export const originCell = (t) => h("div", { class: "z-stack z-gap-1" },
  h("span", { class: "app-nowrap", title: t.origin || "sem dado" }, t.origin ? shortOrigin(t.origin) : "sem dado"),
  t.proposed_by ? h("span", { class: "app-sub" }, `proposta de ${t.proposed_by}`) : null);
/** replaceChildren() turns null into the text "null": keep only real nodes. */
export const slotChildren = (...children) => children.filter((c) => c !== null && c !== undefined && c !== false);
const taskRef = (t) => (t.scope === "servidor" ? t.code : `${t.project}/${t.code}`);
const termsOf = (t) => [t.code, t.title, t.project || "", t.scope === "servidor" ? "servidor" : "", ...(TASK_STATUS_TERMS[TERM_KEY[t.status] || t.status] || []), t.priority || "", originKind(t), t.origin || "", t.assigned_to || "", t.assigned_to ? "responsavel atribuida" : "sem responsavel"];

export default {
  title: "Tarefas",
  load() { return loadAll({ tasks: () => api("tasks"), projects: () => api("projects"), agents: () => api("agents") }); },

  render(r, route, ctx) {
    if (!r.tasks.ok) return h("div", { class: "app-screen" }, blockError("Tarefas indisponíveis", r.tasks.error));
    const view = viewStore.load(storage()); // re-read on every draw: survives the 30 s refresh and tab switches
    const all = r.tasks.data.tasks || [];
    const slugs = r.projects.ok ? r.projects.data.projects.map((p) => p.slug).sort() : [...new Set(all.map((t) => t.project).filter(Boolean))].sort();
    const origins = [...new Set(all.map(originKind))].sort();
    const propostas = all.filter((t) => t.status === "proposta").length;
    const agents = agentSlugs(r.agents.ok ? r.agents.data.agents : []);
    const slot = h("div", { class: "z-stack z-gap-3" });
    const set = (patch) => { Object.assign(view, patch); viewStore.save(storage(), view); paint(); };
    const paint = () => {
      const shown = filterList(all.filter((t) => (!view.project || (view.project === "__servidor" ? t.scope === "servidor" : t.project === view.project))
        && (!view.status || t.status === view.status) && (!view.origin || originKind(t) === view.origin)), view.q, termsOf);
      slot.replaceChildren(...slotChildren(
        h("p", { class: "app-sub", "aria-live": "polite" }, `${shown.length} de ${all.length}`),
        shown.length || !all.length ? null : button("Limpar filtros", { onclick: () => set({ q: "", project: "", status: "", origin: "" }) }),
        dataTableNoSearch({
          title: "Tarefas", label: "Tabela de tarefas", searchLabel: "Buscar tarefa", keep: "tasks", rows: shown, pageSize: 25, emptyText: "Nenhuma tarefa com esses filtros.",
          columns: [
            { label: "Código", value: (t) => taskRef(t), cell: (t) => h("span", { class: "app-mono app-nowrap" }, taskRef(t)) },
            { label: "Título", value: (t) => t.title, cell: (t) => h("span", { class: "app-break" }, t.title) },
            { label: "Estado", value: (t) => t.status, cell: (t) => flowState(STATUS_WORD[t.status] || t.status, STATUS_FLOW_TONE[t.status]) },
            { label: "Prioridade", value: (t) => ({ alta: 0, media: 1, baixa: 2 }[t.priority] ?? 3), cell: priorityCell },
            { label: "Responsável", value: (t) => t.assigned_to || "", cell: responsibleCell },
            { label: "Origem", value: (t) => t.origin || "", cell: originCell },
            { label: "Atualizado", value: (t) => t.updated_at || "", cell: (t) => agoText(t.updated_at) },
            { label: "Ações", sort: false, cell: (t) => h("div", { class: "app-actions" },
              canRun(t) ? button("Executar", { kind: "primary", onclick: () => runDialog(ctx, t, agents) }) : null,
              button("Editar", { onclick: () => editTask(ctx, t) }),
              taskMenu(ctx, t, agents)) },
          ],
        })));
    };
    const search = searchBox({ id: "tarefas-busca", value: view.q, placeholder: "Buscar tarefa (código, título, projeto, estado, prioridade, origem, responsável)", onInput: (q) => set({ q }) });
    searchEl = search;
    installSlashShortcut(() => (searchEl && searchEl.isConnected !== false ? searchEl : null));
    paint();
    return h("div", { class: "app-screen" },
      h("div", { class: "app-toolbar" },
        h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: "tarefas-busca" }, "Busca (/ foca, Esc limpa)"), h("span", { class: "z-input" }, search)),
        filterSelect({ label: "Projeto", value: view.project, onChange: (v) => { set({ project: v }); }, options: [{ value: "", label: "todos" }, { value: "__servidor", label: "servidor (sem projeto)" }, ...slugs.map((s) => ({ value: s, label: s }))] }),
        filterSelect({ label: "Estado", value: view.status, onChange: (v) => { set({ status: v }); }, options: [{ value: "", label: "todos" }, ...TASK_STATUS.map((s) => ({ value: s, label: STATUS_WORD[s] }))] }),
        filterSelect({ label: "Origem", value: view.origin, onChange: (v) => { set({ origin: v }); }, options: [{ value: "", label: "todas" }, ...origins.map((o) => ({ value: o, label: o }))] }),
        h("span", { class: "app-grow" }), countBadge(propostas, "info"), r.tasks.data.sampled_at ? status({ kind: "ok", at: r.tasks.data.sampled_at, live: true }) : null,
        button("Nova tarefa", { kind: "primary", small: false, onclick: () => createTask(ctx, slugs) })),
      r.projects.ok ? null : alertBox("warn", "Lista de projetos indisponível", "A lista de projetos do formulário usa só os que já têm tarefa."),
      slot,
      h("p", { class: "app-sub" }, "A API não guarda nem devolve o histórico de alterações da tarefa; só quem criou (origem) e quando mudou."));
  },
};

/** dataTable with its own search hidden: the search box above the toolbar is the only one (ui.js is not touched). */
function dataTableNoSearch(opts) {
  const panel = dataTable(opts);
  panel.classList.add("app-tasks-table"); // hook for the column rules in app.css
  const embedded = panel.querySelector(".z-table__search");
  if (embedded) embedded.style.display = "none";
  return panel;
}

const statusOptions = (list) => list.map((s) => ({ value: s, label: STATUS_WORD[s] }));
const priorityOptions = [{ value: "", label: "sem prioridade" }, ...TASK_PRIORITY.map((p) => ({ value: p, label: p }))];

/** "Mais" menu: approve (when proposed), change state, and the assignee menu (task 31). */
function taskMenu(ctx, t, agents) {
  const write = (fn, okTitle) => (e) => doWrite(ctx, e.currentTarget, fn, okTitle, `${taskRef(t)} ${t.title}`);
  const setStatus = (status) => api(`tasks/${t.id}`, { method: "PATCH", body: taskPatchBody(t, { title: t.title, body: t.body || "", status, priority: t.priority || "", depends_on: (t.depends_on || []).join(", ") }) });
  const others = TASK_STATUS.filter((s) => s !== t.status && s !== "proposta");
  return h("details", { class: "app-menu" }, h("summary", { class: "z-btn z-btn--sm", "aria-label": "Mais ações", title: "Mais ações" }, "..."),
    h("div", { class: "app-menu__list" },
      t.status === "proposta" ? button("Aprovar", { kind: "primary", onclick: write(() => api(`tasks/${t.id}/approve`, { method: "POST" }), "Tarefa aprovada") }) : null,
      others.map((s) => button(`Mudar para ${STATUS_WORD[s]}`, { onclick: write(() => setStatus(s), "Estado mudado") })),
      h("div", { "data-slot": "assign" }, assignInline(ctx, t, agents))));
}

/** "Executar": asks an agent to work on the task and approves it right away (the click is the human approval); the toast follows the run. */
async function runDialog(ctx, t, agents) {
  const last = (() => { try { return sessionStorage.getItem(LAST_KEY) || ""; } catch (_) { return ""; } })();
  const slugs = orderAgents(agentSlugs(agents), last).filter(dispatchOffered);
  let job = null, chosen = "";
  const result = await runForm(ctx, {
    title: `Executar ${taskRef(t)}`, intro: `${t.title}. O agente começa em até 1 minuto e você acompanha no robô ao lado do sino.`, submitLabel: "Executar agora",
    values: { agent: runAgentDefault(t, slugs, last), tier: "light" },
    fields: [
      { name: "agent", label: "Agente", type: "select", options: slugs.map((s) => ({ value: s, label: s })) },
      { name: "tier", label: "Peso", type: "select", options: DISPATCH_TIERS },
    ],
    validate: (v) => (v.agent ? {} : { agent: "Escolha o agente." }),
    onSubmit: async (v) => { chosen = v.agent; job = await runTask(api, t.id, { agent: v.agent, tier: v.tier }); return job; },
  }, "Execução pedida", () => `${taskRef(t)} entrou na fila.`);
  if (result !== null && job) followJob(job, { taskId: t.id, agent: chosen });
}

function createTask(ctx, slugs) {
  const project = viewStore.load(storage()).project;
  return runForm(ctx, {
    title: "Nova tarefa", submitLabel: "Criar tarefa", values: { scope: "projeto", status: "aberta", project: project && project !== "__servidor" ? project : "" },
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
