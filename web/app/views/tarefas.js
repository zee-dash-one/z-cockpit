// Tarefas: list with smart search and filters (project, status, origin) kept in sessionStorage; create / edit / change status / approve.
// Loaded lazily so the pure helpers can be imported by the node tests (the /cockpit path only exists in the browser).
const api = (...args) => import("/cockpit/lib/cockpit-api.js").then((m) => m.api(...args));
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { blockError, dataTable, button, alertBox, meter, routeTabs } from "../lib/ui.js";
import { SECTIONS } from "../lib/sections.js";
import { runForm, doWrite, filterSelect } from "../lib/crud.js";
import { validateTask, taskCreateBody, taskPatchBody, TASK_STATUS, TASK_PRIORITY, TASK_KINDS } from "../lib/forms.js";
import { agoText } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";
import { countBadge, flowState, status } from "../lib/status-ui.js";
import { assignInline, agentSlugs, canRun, runAgentDefault, orderAgents, dispatchOffered, DISPATCH_TIERS, LAST_KEY } from "../lib/assign-ui.js";
import { runTask, followJob } from "../lib/job-toast.js";
import { openTaskEditor } from "../lib/task-editor.js";
import { askAgent } from "../lib/ask-panel.js";
import { taskRefOf } from "../lib/refs.js";
import { promptsView, promptCount } from "../lib/prompts-ui.js";
import { searchBox, filterList, makeViewStore, installSlashShortcut, TASK_STATUS_TERMS } from "../lib/smart-search.js";

export const refresh = { intervalMs: REFRESH.slowMs };

const viewStore = makeViewStore("cockpit.tarefas.view", { q: "", project: "", status: "", origin: "", linked: "" }); // "" = all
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

// ---- três visões: tarefas (simples), complexas (subtarefas em sequência) e recorrentes (ligadas a uma rotina)
export const TABS = [{ id: null, label: "Tarefas" }, { id: "complexas", label: "Complexas" }, { id: "recorrentes", label: "Recorrentes" }, { id: "prompts", label: "Prompts" }];
const KIND_LABEL = { tarefa: "tarefa", complexa: "complexa", recorrente: "recorrente" };
export const kindOf = (t) => t.kind || "tarefa";
export const isSubtask = (t) => t.parent_id !== null && t.parent_id !== undefined;
export const tabFor = (route) => (route && route.section && SECTIONS.tarefas.includes(route.section) ? route.section : null);
/** Rows of a tab: simple tasks (no subtasks of others), complex tasks, recurring tasks. Subtasks live inside their complex task. */
export const tabRows = (all, tab) => all.filter((t) => (tab === "complexas" ? kindOf(t) === "complexa" : tab === "recorrentes" ? kindOf(t) === "recorrente" : kindOf(t) === "tarefa" && !isSubtask(t)));
export const subtasksOf = (all, parent) => all.filter((t) => t.parent_id === parent.id).sort((a, b) => a.id - b.id);
export const progressText = (t) => (t.progress && t.progress.total ? `${t.progress.done} de ${t.progress.total}` : "sem subtarefas");
export const progressPct = (t) => (t.progress && t.progress.total ? (100 * t.progress.done) / t.progress.total : 0);
export const scheduleText = (t) => {
  const r = t.routine;
  if (!r) return "sem rotina ligada";
  const when = r.trigger && r.trigger.kind === "intervalo" ? `a cada ${r.trigger.expr} min` : `cron ${r.trigger ? r.trigger.expr : "?"}`;
  return `${r.name} · ${when}${r.enabled ? "" : " (pausada)"}`;
};
/** The one name of a task everywhere (list, jobs, reports, agents): project#code, or servidor#code. */
export const taskRef = taskRefOf;
/** Sort key: numbers inside the code compare as numbers ("05" < "10", "S-02.01" < "S-02.10"). */
export const refKey = (t) => taskRef(t).replace(/\d+/g, (n) => n.padStart(6, "0"));
/** The tab that shows the task with this exact ref ("" = the simple list), or undefined when there is none. */
export const tabOfRef = (all, ref) => {
  const t = all.find((x) => taskRef(x).toLowerCase() === String(ref).toLowerCase());
  return !t ? undefined : (isSubtask(t) || kindOf(t) === "complexa") ? "complexas" : kindOf(t) === "recorrente" ? "recorrentes" : "";
};
/** Terms of a code: itself and, when numeric, without leading zeros, so "5" finds "05". */
const codeTerms = (code) => { const c = String(code || ""); return /^\d+$/.test(c) ? [c, String(Number(c))] : [c]; };
const termsOf = (t) => [...codeTerms(t.code), taskRef(t), t.title, t.project || "", t.scope === "servidor" ? "servidor" : "", ...(TASK_STATUS_TERMS[TERM_KEY[t.status] || t.status] || []), t.priority || "", originKind(t), t.origin || "", t.assigned_to || "", t.assigned_to ? "responsavel atribuida" : "sem responsavel", KIND_LABEL[kindOf(t)], t.parent || "", t.routine ? t.routine.name : ""];

export default {
  title: "Tarefas",
  titleFor: (route) => (tabFor(route) ? `Tarefas · ${TABS.find((x) => x.id === tabFor(route)).label}` : "Tarefas"),
  load() { return loadAll({ tasks: () => api("tasks"), projects: () => api("projects"), agents: () => api("agents"), prompts: () => api("prompts") }); },

  render(r, route, ctx) {
    if (!r.tasks.ok) return h("div", { class: "app-screen" }, blockError("Tarefas indisponíveis", r.tasks.error));
    const view = viewStore.load(storage()); // re-read on every draw: survives the 30 s refresh and tab switches
    const link = route && route.params && route.params.q; // #/tarefas?q=devotio%2305: opens searching for that task, once
    if (link && view.linked !== link) {
      const want = tabOfRef(r.tasks.data.tasks || [], link); // the task may live in another tab: go there, same link
      if (want !== undefined && (want || null) !== (tabFor(route) || null)) {
        location.replace(`#/tarefas${want ? `/${want}` : ""}?q=${encodeURIComponent(link)}`);
        return h("div", { class: "app-screen" });
      }
      Object.assign(view, { q: link, project: "", status: "", origin: "", linked: link }); viewStore.save(storage(), view);
    }
    else if (!link && view.linked) { view.linked = ""; viewStore.save(storage(), view); }
    const all = r.tasks.data.tasks || [];
    const slugs = r.projects.ok ? r.projects.data.projects.map((p) => p.slug).sort() : [...new Set(all.map((t) => t.project).filter(Boolean))].sort();
    const origins = [...new Set(all.map(originKind))].sort();
    const tab = tabFor(route);
    const propostas = all.filter((t) => t.status === "proposta").length;
    const agents = agentSlugs(r.agents.ok ? r.agents.data.agents : []);
    const slot = h("div", { class: "z-stack z-gap-3" });
    const set = (patch) => { Object.assign(view, patch); viewStore.save(storage(), view); paint(); };
    const paint = () => {
      const q = view.q;
      const kidMatch = (t) => tab === "complexas" && subtasksOf(all, t).some((k) => filterList([k], q, termsOf).length); // a complex task also answers for its subtasks
      const shown = tabRows(all, tab).filter((t) => (!view.project || (view.project === "__servidor" ? t.scope === "servidor" : t.project === view.project))
        && (!view.status || t.status === view.status) && (!view.origin || originKind(t) === view.origin))
        .filter((t) => !q.trim() || filterList([t], q, termsOf).length > 0 || kidMatch(t));
      slot.replaceChildren(...slotChildren(
        h("p", { class: "app-sub", "aria-live": "polite" }, `${shown.length} de ${tabRows(all, tab).length}`),
        shown.length || !all.length ? null : button("Limpar filtros", { onclick: () => set({ q: "", project: "", status: "", origin: "" }) }),
        tab === "complexas" ? complexList(ctx, shown, all, agents, slugs)
          : tab === "recorrentes" ? recurringTable(ctx, shown, agents)
          : dataTableNoSearch({
          title: "Tarefas", label: "Tabela de tarefas", searchLabel: "Buscar tarefa", keep: "tasks", rows: shown, pageSize: 25, emptyText: "Nenhuma tarefa com esses filtros.",
          columns: [
            { label: "Código", value: refKey, cell: (t) => h("span", { class: "app-mono app-nowrap" }, taskRef(t)) },
            { label: "Título", value: (t) => t.title, cell: (t) => h("span", { class: "app-break" }, t.title) },
            { label: "Estado", value: (t) => t.status, cell: (t) => flowState(STATUS_WORD[t.status] || t.status, STATUS_FLOW_TONE[t.status]) },
            { label: "Prioridade", value: (t) => ({ alta: 0, media: 1, baixa: 2 }[t.priority] ?? 3), cell: priorityCell },
            { label: "Responsável", value: (t) => t.assigned_to || "", cell: responsibleCell },
            { label: "Origem", value: (t) => t.origin || "", cell: originCell },
            { label: "Atualizado", value: (t) => t.updated_at || "", cell: (t) => agoText(t.updated_at) },
            { label: "Ações", sort: false, cell: (t) => h("div", { class: "app-actions" },
              assignInline(ctx, t, agents),
              button("Editar", { onclick: () => editTask(ctx, t) }),
              taskMenu(ctx, t, agents)) },
          ],
        })));
    };
    if (tab === "prompts") {
      return h("div", { class: "app-screen" }, tabBar(all, tab, r.prompts),
        panelOf(tab, r.prompts.ok ? promptsView(r.prompts.data) : blockError("Prompts indisponíveis", r.prompts.error)));
    }
    const search = searchBox({ id: "tarefas-busca", value: view.q, placeholder: "Buscar tarefa (código, título, projeto, estado, prioridade, origem, responsável)", onInput: (q) => set({ q }) });
    searchEl = search;
    installSlashShortcut(() => (searchEl && searchEl.isConnected !== false ? searchEl : null));
    paint();
    return h("div", { class: "app-screen" },
      tabBar(all, tab, r.prompts),
      panelOf(tab,
      h("div", { class: "app-toolbar" },
        h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: "tarefas-busca" }, "Busca (/ foca, Esc limpa)"), h("span", { class: "z-input" }, search)),
        filterSelect({ label: "Projeto", value: view.project, onChange: (v) => { set({ project: v }); }, options: [{ value: "", label: "todos" }, { value: "__servidor", label: "servidor (sem projeto)" }, ...slugs.map((s) => ({ value: s, label: s }))] }),
        filterSelect({ label: "Estado", value: view.status, onChange: (v) => { set({ status: v }); }, options: [{ value: "", label: "todos" }, ...TASK_STATUS.map((s) => ({ value: s, label: STATUS_WORD[s] }))] }),
        filterSelect({ label: "Origem", value: view.origin, onChange: (v) => { set({ origin: v }); }, options: [{ value: "", label: "todas" }, ...origins.map((o) => ({ value: o, label: o }))] }),
        h("span", { class: "app-grow" }), countBadge(propostas, "info"), r.tasks.data.sampled_at ? status({ kind: "ok", at: r.tasks.data.sampled_at, live: true }) : null,
        button("Nova tarefa", { kind: "primary", small: false, onclick: () => createTask(ctx, slugs, { kind: tab === "complexas" ? "complexa" : tab === "recorrentes" ? "recorrente" : "tarefa" }) })),
      r.projects.ok ? null : alertBox("warn", "Lista de projetos indisponível", "A lista de projetos do formulário usa só os que já têm tarefa."),
      slot,
      h("p", { class: "app-sub" }, "A API não guarda nem devolve o histórico de alterações da tarefa; só quem criou (origem) e quando mudou.")));
  },
};

const PANEL_ID = "tarefas-painel";
/** The four pages of Tarefas as ZUI tabs (routed by the hash); the content that follows is their one panel. */
function tabBar(all, active, prompts) {
  const count = (id) => (id === "prompts" ? (prompts && prompts.ok ? promptCount(prompts.data) : null) : tabRows(all, id).length);
  return routeTabs({ label: "Abas de Tarefas", active, panelId: PANEL_ID,
    tabs: TABS.map((t) => ({ id: t.id, label: t.label, href: t.id ? `#/tarefas/${t.id}` : "#/tarefas", count: count(t.id) })) });
}
const panelOf = (tab, ...children) => h("div", { class: "z-tabs__panel z-stack z-gap-3", role: "tabpanel", id: PANEL_ID, "aria-labelledby": `${PANEL_ID}-tab-${tab || "inicio"}` }, ...children);

/** Complex tasks: one panel each, with progress and the subtasks in the order they must be done (one by one). */
function complexList(ctx, shown, all, agents, slugs) {
  if (!shown.length) return h("p", { class: "app-sub" }, "Nenhuma tarefa complexa. Em «Nova tarefa», escolha o tipo complexa; depois acrescente as subtarefas, que são feitas em sequência, uma por vez.");
  return h("div", { class: "z-stack z-gap-3" }, shown.map((p) => {
    const kids = subtasksOf(all, p);
    const nextId = p.progress && p.progress.next ? p.progress.next.id : null;
    return h("section", { class: "z-panel app-complex", "data-task": String(p.id), "aria-label": `Tarefa complexa ${taskRef(p)}` },
      h("div", { class: "app-toolbar" },
        h("strong", { class: "app-mono app-nowrap" }, taskRef(p)), h("span", { class: "app-break" }, p.title),
        flowState(STATUS_WORD[p.status] || p.status, STATUS_FLOW_TONE[p.status]), h("span", { class: "app-grow" }),
        button("Nova subtarefa", { onclick: () => createTask(ctx, slugs, { kind: "tarefa", parent: p.code, scope: p.scope, project: p.project || "" }) }),
        button("Editar", { onclick: () => editTask(ctx, p) })),
      meter({ label: "Progresso", pct: progressPct(p), text: progressText(p) }),
      kids.length
        ? h("ol", { class: "app-subtasks" }, kids.map((s) => h("li", { class: "app-toolbar", "data-task": String(s.id), "aria-current": s.id === nextId ? "step" : null },
          h("span", { class: "app-mono app-nowrap" }, s.code), h("span", { class: "app-break" }, s.title),
          flowState(STATUS_WORD[s.status] || s.status, STATUS_FLOW_TONE[s.status]),
          s.id === nextId ? h("span", { class: "app-sub" }, "próxima") : null,
          h("span", { class: "app-grow" }), responsibleCell(s),
          assignInline(ctx, s, agents), button("Editar", { onclick: () => editTask(ctx, s) }), taskMenu(ctx, s, agents))))
        : h("p", { class: "app-sub" }, "Sem subtarefas ainda. Use «Nova subtarefa»: elas são feitas em sequência, uma por vez."));
  }));
}

/** Recurring tasks: the routine (cron) that fires each one, by name, with its schedule. */
function recurringTable(ctx, shown, agents) {
  return h("div", { class: "z-stack z-gap-2" },
    h("p", { class: "app-sub" }, "A rotina (cron) é o relógio central do servidor: ela dispara a tarefa no horário. Veja e crie rotinas em ", h("a", { href: "#/rotinas" }, "Rotinas"), "."),
    dataTableNoSearch({
      title: "Tarefas recorrentes", label: "Tabela de tarefas recorrentes", searchLabel: "Buscar tarefa recorrente", keep: "tasks-rec", rows: shown, pageSize: 25, emptyText: "Nenhuma tarefa recorrente. Em «Nova tarefa», escolha o tipo recorrente e a rotina que a dispara.",
      columns: [
        { label: "Código", value: refKey, cell: (t) => h("span", { class: "app-mono app-nowrap" }, taskRef(t)) },
        { label: "Título", value: (t) => t.title, cell: (t) => h("span", { class: "app-break" }, t.title) },
        { label: "Estado", value: (t) => t.status, cell: (t) => flowState(STATUS_WORD[t.status] || t.status, STATUS_FLOW_TONE[t.status]) },
        { label: "Rotina (cron)", value: (t) => (t.routine ? t.routine.name : ""), cell: (t) => (t.routine ? h("a", { class: "app-break", href: "#/rotinas" }, scheduleText(t)) : dashCell("sem rotina ligada")) },
        { label: "Responsável", value: (t) => t.assigned_to || "", cell: responsibleCell },
        { label: "Atualizado", value: (t) => t.updated_at || "", cell: (t) => agoText(t.updated_at) },
        { label: "Ações", sort: false, cell: (t) => h("div", { class: "app-actions" }, assignInline(ctx, t, agents), button("Editar", { onclick: () => editTask(ctx, t) }), taskMenu(ctx, t, agents)) },
      ],
    }));
}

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

/** "..." menu: run (when runnable), approve (when proposed), and change state. */
function taskMenu(ctx, t, agents) {
  const write = (fn, okTitle) => (e) => doWrite(ctx, e.currentTarget, fn, okTitle, `${taskRef(t)} ${t.title}`);
  const setStatus = (status) => api(`tasks/${t.id}`, { method: "PATCH", body: taskPatchBody(t, { title: t.title, body: t.body || "", status, priority: t.priority || "", depends_on: (t.depends_on || []).join(", ") }) });
  const others = TASK_STATUS.filter((s) => s !== t.status && s !== "proposta");
  return h("details", { class: "app-menu" }, h("summary", { class: "z-btn z-btn--sm", "aria-label": "Mais ações", title: "Mais ações" }, "..."),
    h("div", { class: "app-menu__list" },
      canRun(t) && kindOf(t) !== "complexa" ? button("Executar", { kind: "primary", onclick: () => runDialog(ctx, t, agents) }) : null,
      t.status === "proposta" ? button("Aprovar", { kind: "primary", onclick: write(() => api(`tasks/${t.id}/approve`, { method: "POST" }), "Tarefa aprovada") }) : null,
      others.map((s) => button(`Mudar para ${STATUS_WORD[s]}`, { onclick: write(() => setStatus(s), "Estado mudado") }))));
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

async function createTask(ctx, slugs, preset = {}) {
  const project = viewStore.load(storage()).project;
  const routines = await api("routines").then((x) => (Array.isArray(x) ? x : (x && x.routines) || [])).catch(() => []);
  return runForm(ctx, {
    title: preset.parent ? `Nova subtarefa de ${preset.parent}` : "Nova tarefa", submitLabel: preset.parent ? "Criar subtarefa" : "Criar tarefa",
    values: { scope: preset.scope || "projeto", status: "aberta", kind: preset.kind || "tarefa", parent: preset.parent || "", routine: "", project: preset.project || (project && project !== "__servidor" ? project : "") },
    fields: [
      { name: "kind", label: "Tipo", type: "select", options: TASK_KINDS.map((k) => ({ value: k, label: { tarefa: "tarefa", complexa: "complexa (com subtarefas em sequência)", recorrente: "recorrente (disparada por uma rotina)" }[k] })), show: () => !preset.parent },
      { name: "parent", label: "Subtarefa de (código)", type: "text", readonly: true, show: () => Boolean(preset.parent), hint: "Entra no fim da fila: só começa quando a anterior estiver feita." },
      { name: "routine", label: "Rotina (cron) que a dispara", type: "select", options: [{ value: "", label: "ligar depois" }, ...routines.map((r) => ({ value: r.name, label: r.name }))], show: (v) => v.kind === "recorrente" },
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
  openTaskEditor(t, { api, notify: ctx.notify, reload: ctx.reload, askAgent });
}
