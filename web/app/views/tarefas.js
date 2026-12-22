// Tarefas: list with smart search and filters (project, status, origin) kept in sessionStorage; create / edit / change status / approve.
// Loaded lazily so the pure helpers can be imported by the node tests (the /cockpit path only exists in the browser).
const api = (...args) => import("/cockpit/lib/cockpit-api.js").then((m) => m.api(...args));
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { blockError, dataTable, button, alertBox, routeTabs } from "../lib/ui.js";
import { SECTIONS } from "../lib/sections.js";
import { runForm, doWrite, filterSelect } from "../lib/crud.js";
import { validateTask, taskCreateBody, taskPatchBody, TASK_STATUS, TASK_PRIORITY, TASK_KINDS } from "../lib/forms.js";
import { agoText, dateTimeText } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";
import { countBadge, flowState, status } from "../lib/status-ui.js";
import { assignInline, agentSlugs, canRun, runAgentDefault, orderAgents, dispatchOffered, DEFAULT_TIER, LAST_KEY } from "../lib/assign-ui.js";
import { AGENT_TIERS } from "../lib/agents-view.js";
import { openRunPopover } from "../lib/run-popover.js";
import { bindDetailsMenu } from "../lib/menu-dismiss.js";
import { runTask, followJob } from "../lib/job-toast.js";
import { openTaskEditor } from "../lib/task-editor.js";
import { askAgent } from "../lib/ask-panel.js";
import { taskRefOf } from "../lib/refs.js";
import { promptsView, promptCount } from "../lib/prompts-ui.js";
import { searchBox, filterList, makeViewStore, installSlashShortcut, TASK_STATUS_TERMS } from "../lib/smart-search.js";
import { complexCards } from "../lib/complex-ui.js";
import { STATUS_WORD, STATUS_ORDER, STATUS_FLOW_TONE, linkChips } from "../lib/delegation-ui.js";

export const refresh = { intervalMs: REFRESH.slowMs };

const viewStore = makeViewStore("cockpit.tarefas.view", { q: "", project: "", status: "", origin: "", linked: "", showDone: false }); // "" = all
const storage = () => { try { return sessionStorage; } catch (_) { return null; } };
let searchEl = null; // current search input, for the "/" shortcut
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
/** The tab that shows the task with this exact ref or ID ("" = the simple list), or undefined when there is none. */
const taskById = (all, query) => {
  const id = String(query || "").trim();
  return /^\d+$/.test(id) ? all.find((t) => String(t.id) === id) : undefined;
};
export const tabOfRef = (all, ref) => {
  const t = taskById(all, ref) || all.find((x) => taskRef(x).toLowerCase() === String(ref).toLowerCase());
  return !t ? undefined : (isSubtask(t) || kindOf(t) === "complexa") ? "complexas" : kindOf(t) === "recorrente" ? "recorrentes" : "";
};
/** Terms of a code: itself and, when numeric, without leading zeros, so "5" finds "05". */
const codeTerms = (code) => { const c = String(code || ""); return /^\d+$/.test(c) ? [c, String(Number(c))] : [c]; };
const termsOf = (t) => [String(t.id ?? ""), ...codeTerms(t.code), taskRef(t), t.title, t.project || "", t.scope === "servidor" ? "servidor" : "", ...(TASK_STATUS_TERMS[TERM_KEY[t.status] || t.status] || []), t.priority || "", originKind(t), t.origin || "", t.assigned_to || "", t.assigned_to ? "responsavel atribuida" : "sem responsavel", KIND_LABEL[kindOf(t)], t.parent || "", t.routine ? t.routine.name : "", t.delegated_from || "", ...(t.blocked_by || [])];
export const taskMatches = (t, query) => filterList([t], query, termsOf).length > 0;
export const taskCodeCell = (t) => h("div", null,
  h("span", { class: "app-mono" }, taskRef(t)),
  t.id == null ? null : h("small", { class: "app-sub" }, " · ID " + t.id));

const PRIORITY_ORDER = { alta: 0, media: 1, baixa: 2 };
export const PAGE_SIZE = 25;

/** A done task stays off the list unless the switch is on, the status filter is "feita", or the query names that task. */
export const taskListed = (t, view, exact = false) => t.status !== "feita" || Boolean(view && view.showDone) || (view && view.status === "feita") || exact;

/** Default ordering: active tasks first (em_andamento -> aberta -> proposta -> feita -> descartada), then priority, then newest. */
export const sortTasks = (rows) => (rows || []).slice().sort((a, b) =>
  (STATUS_ORDER[a.status] ?? 9) - (STATUS_ORDER[b.status] ?? 9)
  || (PRIORITY_ORDER[a.priority] ?? 3) - (PRIORITY_ORDER[b.priority] ?? 3)
  || String(b.updated_at || "").localeCompare(String(a.updated_at || ""))
  || refKey(a).localeCompare(refKey(b)));

/** Client-side slice so only one page of rows (and its buttons) enters the DOM. */
export function paginateRows(rows, page = 1, pageSize = PAGE_SIZE) {
  const list = rows || [];
  const total = list.length;
  const size = Math.max(1, Number(pageSize) || PAGE_SIZE);
  const totalPages = Math.max(1, Math.ceil(total / size));
  const cur = Math.min(Math.max(1, Number(page) || 1), totalPages);
  const from = (cur - 1) * size;
  const items = list.slice(from, from + size);
  return { items, page: cur, totalPages, total, start: total ? from + 1 : 0, end: total ? from + items.length : 0 };
}

/** Labeled proposal counter badge next to "Nova tarefa". */
export function proposalBadge(count) {
  if (!count) return null;
  const word = count === 1 ? "proposta" : "propostas";
  const label = `${count} ${count === 1 ? "proposta pendente" : "propostas pendentes"}`;
  return h("span", { class: "st-count", "data-tone": "info", title: label, "aria-label": label }, `${count} ${word}`);
}

function pagerBar(pg, onPage) {
  if (pg.totalPages <= 1) return null;
  return h("nav", { class: "app-pager", "aria-label": "Paginação de tarefas" },
    h("span", { class: "app-sub app-num", "aria-live": "polite" }, `Página ${pg.page} de ${pg.totalPages} (${pg.start}–${pg.end} de ${pg.total})`),
    h("div", { class: "app-pager__btns" },
      button("Anterior", { disabled: pg.page <= 1, onclick: () => onPage(pg.page - 1) }),
      button("Próxima", { disabled: pg.page >= pg.totalPages, onclick: () => onPage(pg.page + 1) })));
}


function scheduledRoutines(all, routines, view) {
  const linked = new Set(all.map((task) => task.routine_id));
  const rows = filterList(routines.filter((routine) => !linked.has(routine.id)), view.q,
    (routine) => [routine.name, routine.description, routine.trigger.expr]);
  if (view.project || view.status || view.origin || !rows.length) return null;
  return dataTableNoSearch({
    title: "Rotinas sem tarefa vinculada", label: "Rotinas agendadas", rows, pageSize: 25,
    columns: [
      { label: "Rotina", value: (r) => r.name, cell: (r) => h("a", { href: `#/rotinas/${r.id}` }, r.name) },
      { label: "Agendamento", cell: (r) => scheduleText({ routine: r }) },
      { label: "Último disparo", cell: (r) => dateTimeText(r.last_run_at) },
      { label: "Próximo disparo", cell: (r) => dateTimeText(r.next_due_at) },
    ],
  });
}

export default {
  title: "Tarefas",
  titleFor: (route) => (tabFor(route) ? `Tarefas · ${TABS.find((x) => x.id === tabFor(route)).label}` : "Tarefas"),
  load() { return loadAll({ tasks: () => api("tasks"), projects: () => api("projects"), agents: () => api("agents"), prompts: () => api("prompts"), routines: () => api("routines") }); },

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
      Object.assign(view, { q: link, project: "", status: "", origin: "", linked: link, showDone: false }); viewStore.save(storage(), view);
    }
    else if (!link && view.linked) { view.linked = ""; viewStore.save(storage(), view); }
    const all = r.tasks.data.tasks || [];
    const slugs = r.projects.ok ? r.projects.data.projects.map((p) => p.slug).sort() : [...new Set(all.map((t) => t.project).filter(Boolean))].sort();
    const origins = [...new Set(all.map(originKind))].sort();
    const tab = tabFor(route);
    const propostas = all.filter((t) => t.status === "proposta").length;
    const agents = agentSlugs(r.agents.ok ? r.agents.data.agents : []);
    const slot = h("div", { class: "z-stack z-gap-3" });
    let page = 1;
    const set = (patch) => { page = 1; Object.assign(view, patch); viewStore.save(storage(), view); paint(); };
    const goPage = (next) => { page = next; paint(); };
    const paint = () => {
      const q = view.q;
      const idMatch = taskById(all, q);
      const matches = (t) => idMatch ? t.id === idMatch.id : taskMatches(t, q);
      const kidMatch = (t) => tab === "complexas" && subtasksOf(all, t).some(matches);
      const matchesFilters = (t) => (!view.project || (view.project === "__servidor" ? t.scope === "servidor" : t.project === view.project))
        && (!view.status || t.status === view.status) && (!view.origin || originKind(t) === view.origin);
      const exact = (t) => Boolean(idMatch && t.id === idMatch.id) || Boolean(q.trim() && taskRef(t).toLowerCase() === q.trim().toLowerCase());
      const shown = sortTasks(tabRows(all, tab)
        .filter((t) => taskListed(t, view, exact(t)) && (idMatch || matchesFilters(t)) && (!q.trim() || matches(t) || kidMatch(t))));
      const doneSwitch = document.getElementById("tarefas-feitas");
      if (doneSwitch) {
        doneSwitch.checked = Boolean(view.showDone) || view.status === "feita";
        doneSwitch.disabled = Boolean(view.status);
      }
      const pool = tabRows(all, tab).filter((t) => taskListed(t, view, exact(t)));
      syncTabCounts(all, view);
      const userFilter = Boolean(view.q || view.project || view.status || view.origin || view.showDone);
      const pg = paginateRows(shown, page, PAGE_SIZE);
      page = pg.page;
      slot.replaceChildren(...slotChildren(
        h("p", { class: "app-sub", "aria-live": "polite" }, `${shown.length} de ${pool.length}`),
        shown.length || !userFilter ? null : button("Limpar filtros", { onclick: () => set({ q: "", project: "", status: "", origin: "", showDone: false }) }),
        tab === "complexas" ? complexList(ctx, shown, all, agents, slugs, pool.length)
          : tab === "recorrentes" ? h("div", { class: "z-stack z-gap-3" },
              recurringTable(ctx, pg.items, agents),
              r.routines?.ok ? scheduledRoutines(all, r.routines.data.routines, view) : null)
          : dataTableNoSearch({
          title: "Tarefas", label: "Tabela de tarefas", searchLabel: "Buscar tarefa", keep: "tasks", rows: pg.items, pageSize: PAGE_SIZE, emptyText: "Nenhuma tarefa com esses filtros.",
          columns: [
            { label: "Código", value: refKey, cell: taskCodeCell },
            { label: "Título", value: (t) => t.title, cell: (t) => h("div", { class: "z-stack z-gap-1" }, h("span", { class: "app-break" }, t.title), linkChips(t)) },
            { label: "Estado", value: (t) => t.status, cell: (t) => flowState(STATUS_WORD[t.status] || t.status, STATUS_FLOW_TONE[t.status]) },
            { label: "Prioridade", value: (t) => ({ alta: 0, media: 1, baixa: 2 }[t.priority] ?? 3), cell: priorityCell },
            { label: "Responsável", value: (t) => t.assigned_to || "", cell: responsibleCell },
            { label: "Origem", value: (t) => t.origin || "", cell: originCell },
            { label: "Atualizado", value: (t) => t.updated_at || "", cell: (t) => agoText(t.updated_at) },
            { label: "Ações", sort: false, cell: (t) => h("div", { class: "app-actions" },
              assignInline(ctx, t, agents, { label: t.assigned_to ? "Reatribuir" : "Atribuir" }),
              button("Editar", { onclick: () => editTask(ctx, t) }),
              taskMenu(ctx, t, agents)) },
          ],
        }),
        tab === "complexas" ? null : pagerBar(pg, goPage)));
    };
    if (tab === "prompts") {
      return h("div", { class: "app-screen" }, tabBar(all, tab, r.prompts, view),
        panelOf(tab, r.prompts.ok ? promptsView(r.prompts.data) : blockError("Prompts indisponíveis", r.prompts.error)));
    }
    const search = searchBox({ id: "tarefas-busca", value: view.q, placeholder: "Buscar tarefa...", onInput: (q) => set({ q }) });
    searchEl = search;
    installSlashShortcut(() => (searchEl && searchEl.isConnected !== false ? searchEl : null));
    const doneInput = h("input", { id: "tarefas-feitas", type: "checkbox", role: "switch" });
    doneInput.checked = Boolean(view.showDone) || view.status === "feita";
    doneInput.disabled = Boolean(view.status);
    doneInput.addEventListener("change", () => set({ showDone: doneInput.checked }));
    paint();
    return h("div", { class: "app-screen" },
      tabBar(all, tab, r.prompts, view),
      panelOf(tab,
      h("div", { class: "app-toolbar app-filters" },
        h("div", { class: "z-field app-filters__search" }, h("label", { class: "z-field__label", for: "tarefas-busca" }, "Busca (/ foca, Esc limpa)"), h("span", { class: "z-input" }, search)),
        filterSelect({ label: "Projeto", value: view.project, onChange: (v) => { set({ project: v }); }, options: [{ value: "", label: "todos" }, { value: "__servidor", label: "servidor (sem projeto)" }, ...slugs.map((s) => ({ value: s, label: s }))] }),
        filterSelect({ label: "Estado", value: view.status, onChange: (v) => { set({ status: v }); }, options: [{ value: "", label: "todos" }, ...TASK_STATUS.map((s) => ({ value: s, label: STATUS_WORD[s] }))] }),
        filterSelect({ label: "Origem", value: view.origin, onChange: (v) => { set({ origin: v }); }, options: [{ value: "", label: "todas" }, ...origins.map((o) => ({ value: o, label: o }))] }),
        h("label", { class: "z-switch app-filters__done", for: "tarefas-feitas" }, doneInput, h("span", null, "Mostrar feitas")),
        h("span", { class: "app-grow" }), proposalBadge(propostas), r.tasks.data.sampled_at ? status({ kind: "ok", at: r.tasks.data.sampled_at, live: true }) : null,
        button("Nova tarefa", { kind: "primary", small: false, onclick: () => createTask(ctx, slugs, { kind: tab === "complexas" ? "complexa" : tab === "recorrentes" ? "recorrente" : "tarefa" }) })),
      r.projects.ok ? null : alertBox("warn", "Lista de projetos indisponível", "A lista de projetos do formulário usa só os que já têm tarefa."),
      slot,
      tab === "complexas" ? null : h("p", { class: "app-sub" }, "A API não guarda nem devolve o histórico de alterações da tarefa; só quem criou (origem) e quando mudou.")));
  },
};

const PANEL_ID = "tarefas-painel";
/** The four pages of Tarefas as ZUI tabs (routed by the hash); the content that follows is their one panel. */
function syncTabCounts(all, view) {
  for (const t of TABS) {
    if (t.id === "prompts") continue;
    const el = document.getElementById(`${PANEL_ID}-tab-${t.id || "inicio"}`);
    const badge = el && el.querySelector(".app-sub");
    if (badge) badge.textContent = ` ${tabRows(all, t.id).filter((row) => taskListed(row, view)).length}`;
  }
}

function tabBar(all, active, prompts, view) {
  const count = (id) => (id === "prompts" ? (prompts && prompts.ok ? promptCount(prompts.data) : null) : tabRows(all, id).filter((row) => taskListed(row, view)).length);
  return routeTabs({ label: "Abas de Tarefas", active, panelId: PANEL_ID,
    tabs: TABS.map((t) => ({ id: t.id, label: t.label, href: t.id ? `#/tarefas/${t.id}` : "#/tarefas", count: count(t.id) })) });
}
const panelOf = (tab, ...children) => h("div", { class: "z-tabs__panel z-stack z-gap-3", role: "tabpanel", id: PANEL_ID, "aria-labelledby": `${PANEL_ID}-tab-${tab || "inicio"}` }, ...children);

/** Complex tasks: one card each (lib/complex-ui.js draws it); here only the actions are wired. */
function complexList(ctx, shown, all, agents, slugs, poolCount = 0) {
  if (!shown.length && poolCount) return h("p", { class: "app-sub" }, "Nenhuma tarefa complexa com esses filtros.");
  if (!shown.length) return h("p", { class: "app-sub" }, "Nenhuma tarefa complexa. Em «Nova tarefa», escolha o tipo complexa; depois acrescente as subtarefas, que são feitas em sequência, uma por vez.");
  return complexCards(shown, (p) => subtasksOf(all, p), {
    ref: taskRef, statusWord: (s) => STATUS_WORD[s] || s, ago: agoText, button, canRun,
    assign: (t) => assignInline(ctx, t, agents),
    menu: (t) => taskMenu(ctx, t, agents),
    onOpen: (t) => editTask(ctx, t),
    onRun: (t, anchor) => runDialog(ctx, t, agents, anchor),
    onNew: (p) => createTask(ctx, slugs, { kind: "tarefa", parent: p.code, scope: p.scope, project: p.project || "" }),
  });
}

/** Recurring tasks: the routine (cron) that fires each one, by name, with its schedule. */
function recurringTable(ctx, shown, agents) {
  return h("div", { class: "z-stack z-gap-2" },
    h("p", { class: "app-sub" }, "A rotina (cron) é o relógio central do servidor: ela dispara a tarefa no horário. Veja e crie rotinas em ", h("a", { href: "#/rotinas" }, "Rotinas"), "."),
    dataTableNoSearch({
      title: "Tarefas recorrentes", label: "Tabela de tarefas recorrentes", searchLabel: "Buscar tarefa recorrente", keep: "tasks-rec", rows: shown, pageSize: 25, emptyText: "Nenhuma tarefa recorrente. Em «Nova tarefa», escolha o tipo recorrente e a rotina que a dispara.",
      columns: [
        { label: "Código", value: refKey, cell: taskCodeCell },
        { label: "Título", value: (t) => t.title, cell: (t) => h("span", { class: "app-break" }, t.title) },
        { label: "Estado", value: (t) => t.status, cell: (t) => flowState(STATUS_WORD[t.status] || t.status, STATUS_FLOW_TONE[t.status]) },
        { label: "Rotina (cron)", value: (t) => (t.routine ? t.routine.name : ""), cell: (t) => (t.routine ? h("a", { class: "app-break", href: "#/rotinas" }, scheduleText(t)) : dashCell("sem rotina ligada")) },
        { label: "Responsável", value: (t) => t.assigned_to || "", cell: responsibleCell },
        { label: "Atualizado", value: (t) => t.updated_at || "", cell: (t) => agoText(t.updated_at) },
        { label: "Ações", sort: false, cell: (t) => h("div", { class: "app-actions" }, assignInline(ctx, t, agents, { label: t.assigned_to ? "Reatribuir" : "Atribuir" }), button("Editar", { onclick: () => editTask(ctx, t) }), taskMenu(ctx, t, agents)) },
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
  const summary = h("summary", { class: "z-btn z-btn--sm", "aria-label": "Mais ações", title: "Mais ações" }, "...");
  const details = h("details", { class: "app-menu" }, summary,
    h("div", { class: "app-menu__list" },
      canRun(t) && kindOf(t) !== "complexa" ? button("Executar", { kind: "primary", onclick: () => { runDialog(ctx, t, agents, summary); } }) : null,
      t.status === "proposta" ? button("Aprovar", { kind: "primary", onclick: write(() => api(`tasks/${t.id}/approve`, { method: "POST" }), "Tarefa aprovada") }) : null,
      others.map((s) => button(`Mudar para ${STATUS_WORD[s]}`, { onclick: write(() => setStatus(s), "Estado mudado") }))));
  bindDetailsMenu(details);
  return details;
}

/** "Executar": compact floating submenu (agent + junior/padrao/senior) that approves right away; the toast follows the run. */
function runDialog(ctx, t, agents, anchor = null) {
  const last = (() => { try { return sessionStorage.getItem(LAST_KEY) || ""; } catch (_) { return ""; } })();
  const slugs = orderAgents(agentSlugs(agents), last).filter(dispatchOffered);
  const tiersByAgent = Object.fromEntries(AGENT_TIERS.entries());
  openRunPopover({
    title: `Executar ${taskRef(t)}`,
    agents: slugs,
    agent: runAgentDefault(t, slugs, last),
    tier: DEFAULT_TIER,
    tiersByAgent,
    anchor,
    onSubmit: async (v) => {
      const job = await runTask(api, t.id, { agent: v.agent, tier: v.tier });
      try { sessionStorage.setItem(LAST_KEY, v.agent); } catch (_) { /* private mode */ }
      ctx.notify("ok", "Execução pedida", `${taskRef(t)} entrou na fila.`);
      if (job) followJob(job, { taskId: t.id, agent: v.agent });
      ctx.reload();
    },
  });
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
