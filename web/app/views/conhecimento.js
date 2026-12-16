// Conhecimento: #/conhecimento (a documentação em níveis: árvore, busca e leitor de nós), #/conhecimento/<id> (um nó),
// #/conhecimento/incidentes e #/conhecimento/eventos. Ler é livre; criar, editar, mover e excluir (gestão dos docs) só com a
// sessão local do hil (lib/kn-edit-ui.js); o editor vive em memória e sobrevive às atualizações da tela.
// Each tab loads only what it draws. The tab is route.section (see lib/sections.js); a node id travels in route.slug.
// api is imported lazily so the pure parts can be imported by the node tests.
const api = (...args) => import("/cockpit/lib/cockpit-api.js").then((m) => m.api(...args));
import { h } from "../lib/dom.js";
import { loadAll, errorMessage } from "../lib/errors.js";
import { panel, empty, button, withBusy, blockError } from "../lib/ui.js";
import { status, countBadge } from "../lib/status-ui.js";
import { installSlashShortcut } from "../lib/smart-search.js";
import { runForm } from "../lib/crud.js";
import { validateEvent, eventBody, EVENT_KIND, EVENT_SEVERITY } from "../lib/forms.js";
import { agoText, dateTimeText } from "../lib/format.js";
import { projectOptions, pickProject, requestOf, loadDoc, treePath, searchPath, collectTags, indexTree, initialOpen, docHash, tokensText } from "../lib/kn-data.js";
import { treeView, searchPanel, reader, consumePanel, moreMenu } from "../lib/kn-ui.js";
import { openWorkbench, newDocButton, changesPanel } from "../lib/kn-edit-ui.js";
import { docsAccess } from "../lib/kn-edit.js";
import { startPanel } from "../lib/kn-start.js";
import { leaveForNavigation } from "../lib/kn-nav.js";
import { followSave, refreshKnowledge } from "../lib/kn-saved.js";
import { askAgent } from "../lib/ask-panel.js";
import { docContext } from "../lib/agent-ask.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.slowMs };

const TABS = [{ id: null, label: "Documentos" }, { id: "incidentes", label: "Incidentes" }, { id: "eventos", label: "Eventos" }];
const TAB_LABEL = Object.fromEntries(TABS.filter((t) => t.id).map((t) => [t.id, t.label]));
const SEARCH_ID = "kn-q";
const SEV_KIND = { critical: "fail", high: "fail", medium: "warn", warning: "warn", warn: "warn" };
const SEV_WORD = { critical: "crítico", high: "alto", medium: "médio", warning: "aviso", warn: "aviso", info: "info" };
const WORD = { incident: "incidente", decision: "decisão", note: "nota", alert: "alerta", info: "info", warning: "aviso", critical: "crítico" };

// UI state that survives redraws and visits (module state + sessionStorage), never sent anywhere.
const searchState = { text: "", tags: new Set() };
const sort = { mode: "ordem" };
const sessionStore = () => { try { return sessionStorage; } catch (_) { return null; } };
const OPEN_KEY = (project) => `cockpit.conhecimento.tree.${project}`;
const CONSUME_KEY = "cockpit.conhecimento.consume";
function readSet(key) { try { const v = JSON.parse(sessionStore().getItem(key)); return new Set(Array.isArray(v) ? v.filter((x) => typeof x === "string") : []); } catch (_) { return new Set(); } }
function writeSet(key, set) { try { sessionStore().setItem(key, JSON.stringify([...set].slice(0, 500))); } catch (_) { /* ignore */ } }

// editor open now: { key, node, dispose } (never persisted: the text may hold anything)
let active = null;
let repaintCurrent = null; // paint of the latest docsTab: closing the editor must repaint what is on screen, not an old draw
let changesCache = null;
let listScroll = 0;
// closing or reloading the tab with unsent text asks first
if (typeof window !== "undefined" && window.addEventListener) {
  window.addEventListener("beforeunload", (ev) => { if (active && active.unsaved()) { ev.preventDefault(); ev.returnValue = ""; } });
}
/** For tests: drop the open editor and the cached list. */
export function resetEditor() { if (active) active.dispose(); active = null; repaintCurrent = null; changesCache = null; }

const sectionOf = (route) => (route && route.section) || null;

/** Guesses the project from a doc_id prefix (e.g. "dark-channel-pipeline.prd" -> "dark-channel-pipeline", "vault.x" -> "z-vault"). */
function projectFromDocId(options, docId) {
  if (!docId || !options.length) return null;
  const names = options.map((o) => o.project);
  const prefix = String(docId).split(".")[0];
  if (names.includes(prefix)) return prefix;
  if (names.includes(`z-${prefix}`)) return `z-${prefix}`;
  return null;
}

/** Loads the docs tab: project list (cheap), the project's tree and, when a node is asked for, its map and chosen section. */
export async function loadDocs(route, get = api) {
  const req = requestOf(route);
  const read = (path) => get(path, { redirectOn401: false });
  const first = await loadAll({ projects: () => read(treePath(null, 0)) });
  const options = first.projects.ok ? projectOptions(first.projects.data) : [];
  const explicit = !!(route.params && route.params.projeto);
  let project = explicit ? req.project : (projectFromDocId(options, req.id) || pickProject(options, null));
  let r = { ...req, project };
  // auth/me only decides whether the management buttons are on; reads never need it
  const loaders = { tree: () => read(treePath(project)), session: () => read("auth/me") };
  if (r.id || r.path) loaders.doc = () => loadDoc(read, r);
  else loaders.tasks = () => read(`tasks?project=${encodeURIComponent(project)}`);
  let rest = await loadAll(loaders);
  // Direct link without ?projeto= whose doc_id prefix didn't match its project slug: search across projects on 404.
  if (!explicit && r.id && rest.doc && !rest.doc.ok && rest.doc.error && rest.doc.error.status === 404) {
    try {
      const found = await read(searchPath({ text: r.id, limit: 20 }));
      const match = ((found && found.results) || []).find((x) => x && x.id === r.id && x.project && x.project !== project);
      if (match) {
        project = match.project;
        r = { ...req, project };
        const retry = await loadAll({ tree: () => read(treePath(project)), doc: () => loadDoc(read, r) });
        rest = { ...rest, ...retry };
      }
    } catch (_) { /* keep original 404 */ }
  }
  return { ...first, ...rest, view: { ok: true, data: { project, req: r }, error: null } };
}

export default {
  leaveForNavigation,
  title: "Conhecimento",
  titleFor: (route) => (sectionOf(route) ? `Conhecimento · ${TAB_LABEL[sectionOf(route)]}` : "Conhecimento"),

  load(route) {
    const tab = sectionOf(route);
    if (!tab) return loadDocs(route);
    return loadAll({ projects: () => api("projects"), events: () => api("events?limit=60") });
  },

  render(r, route, ctx) {
    const tab = sectionOf(route);
    installSlashShortcut(tab ? null : () => document.getElementById(SEARCH_ID));
    const body = !tab ? docsTab(r, { notify: ctx.notify }) : tab === "incidentes" ? incidentsTab(r, ctx) : eventsTab(r);
    return h("div", { class: "app-screen" },
      h("nav", { class: "app-tabs", "aria-label": "Abas de Conhecimento" },
        TABS.map((t) => h("a", { class: "app-tab", href: t.id ? `#/conhecimento/${t.id}` : "#/conhecimento", "aria-current": (t.id || null) === (tab || null) ? "page" : null }, t.label))),
      tab ? h("div", { class: "app-toolbar" }, h("span", { class: "app-grow" }), button("Registrar evento", { kind: "primary", small: false, onclick: () => registerEvent(ctx, r) })) : null,
      body);
  },
};

function openIncidents(r) {
  if (!r.events.ok) return [];
  return (r.events.data.events || []).filter((e) => (e.kind === "incident" || e.kind === "alert") && !e.resolved_at);
}

/** Documentos: "Como consumir", project + order controls, search with tags, the levels tree and (with an id) the reader. */
export function docsTab(r, deps = {}) {
  const { project, req } = r.view.data;
  const options = r.projects.ok ? projectOptions(r.projects.data) : [];
  if (!r.tree.ok) return h("div", { class: "z-stack z-gap-3" }, consumePanel(), panel({ title: "Documentação" }, blockError("Árvore indisponível", r.tree.error, errorMessage(r.tree.error))));

  const proj = (r.tree.data.projects || []).find((p) => p.project === project) || (r.tree.data.projects || [])[0] || null;
  const index = indexTree(proj);
  const openIds = initialOpen(index, req.id, readSet(OPEN_KEY(project)));
  const remembered = readSet(OPEN_KEY(project));
  const onToggle = (id, isOpen) => { if (isOpen) remembered.add(id); else remembered.delete(id); writeSet(OPEN_KEY(project), remembered); };

  const treeBox = h("div", null);
  const access = docsAccess(r.session);
  let onAction = null; // set below, once the editor can be started
  const paintTree = () => treeBox.replaceChildren(treeView(proj, { currentId: req.id, open: openIds, onToggle, mode: sort.mode, onAction: access.allowed ? (id, mode) => onAction(id, mode) : null }));
  paintTree();

  const projectSel = h("select", { id: "kn-project", "aria-label": "Projeto" },
    (options.some((o) => o.project === project) ? options : [{ project, count: 0, tokens: 0 }, ...options]).map((o) => h("option", { value: o.project, selected: o.project === project }, `${o.project} · ${o.count} nós`)));
  projectSel.addEventListener("change", () => { location.hash = docHash({ project: projectSel.value }); });
  const sortSel = h("select", { id: "kn-sort", "aria-label": "Ordem da árvore" }, [["ordem", "ordem do pai"], ["peso", "mais pesado primeiro"]].map(([v, l]) => h("option", { value: v, selected: v === sort.mode }, l)));
  sortSel.addEventListener("change", () => { sort.mode = sortSel.value; paintTree(); });

  const search = searchPanel({
    state: searchState, tags: collectTags(proj), project, id: SEARCH_ID,
    search: ({ text, tags }) => api(searchPath({ text, tags, project }), { redirectOn401: false }),
  });
  if (searchState.text.trim() || searchState.tags.size) search.run();

  const consume = consumePanel({ open: readSet(CONSUME_KEY).has("open"), onToggle: (o) => writeSet(CONSUME_KEY, o ? new Set(["open"]) : new Set()) });

  // at a glance: project, search and the tree; order, totals and the how-to are in the "⋯"
  const more = moreMenu("Mais opções da lista",
    h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: "kn-sort" }, "Ordem"), h("span", { class: "z-input z-select" }, sortSel)),
    proj ? h("span", { class: "app-sub" }, `${proj.count} nós · ~${tokensText(proj.tokens_total)} no total`) : null,
    consume);
  const newSlot = h("span", null);
  const controls = h("div", { class: "app-kn-controls" },
    h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: "kn-project" }, "Projeto"), h("span", { class: "z-input z-select" }, projectSel)),
    newSlot, more);

  // only on the list (an open document covers it): what to do next, from the project's tasks
  const start4 = r.tasks ? startPanel(r.tasks.ok ? (r.tasks.data.tasks || r.tasks.data) : null, { project }) : null;
  const side = h("div", { class: "z-stack z-gap-3" }, controls, start4, search.node, treeBox);

  // ---- gestão dos docs: botões só com a sessão local do hil; o editor vive em `active` (memória) e é reaproveitado a cada desenho
  const key = `${project}|${req.id || req.path || ""}`;
  // typed and unsent text is never dropped by navigating (back button, links): the editor stays on top until closed
  if (active && active.key !== key && !active.unsaved()) { active.dispose(); active = null; }
  const io = { api: deps.api || api, confirm: deps.confirm, timers: deps.timers, notify: deps.notify, access, askAgent: (context) => askAgent(context, { notify: deps.notify || (() => {}) }) };
  const hasNode = !!(req.id || req.path);
  const closeHref = docHash({ project });
  // HOT: after "Salvar" the change is followed here, with or without the editor on screen
  io.onApproved = (change) => followSave({ get: io.api, change, timers: io.timers, ui: {
    notify: (...a) => io.notify?.(...a),
    closeEditor: (id) => { if (active && active.changeId() === id) { active.dispose(); active = null; repaintCurrent?.(); } },
    refresh: () => refreshKnowledge(),
    leave: () => { location.hash = closeHref; },
  } });
  const windowBox = h("div", null);
  const stage = h("div", null, side, windowBox);
  const paint = () => {
    const content = active ? active.node : hasNode ? readerBlock(r, index, req, write, closeHref, io.notify) : null;
    windowBox.replaceChildren(content ? h("div", { class: "app-kn-window", role: "dialog", "aria-modal": "true", "aria-label": "Documento" }, content) : null);
  };
  // the list keeps its place: remember where it was when something is opened
  treeBox.addEventListener("click", () => { if (typeof window !== "undefined") listScroll = window.scrollY || 0; });
  if (!hasNode && listScroll && typeof window !== "undefined" && window.requestAnimationFrame) {
    const y = listScroll; listScroll = 0; window.requestAnimationFrame(() => window.scrollTo(0, y));
  }
  const start = (mode, extra = {}) => {
    if (active) active.dispose();
    const wb = openWorkbench({ mode, project, proj, index, ...io, ...extra, onClose: () => {
      const saved = wb.state.change && wb.state.change.state === "applied";
      active = null;
      if (repaintCurrent) repaintCurrent();
      // saved: read the document and the tree again
      if (saved && typeof window !== "undefined" && window.dispatchEvent) window.dispatchEvent(new Event("hashchange"));
    } });
    active = { key, node: wb.node, dispose: wb.dispose, unsaved: wb.unsaved, changeId: () => wb.state.change?.id };
    paint();
  };
  const meta = r.doc && r.doc.ok ? r.doc.data.meta : null;
  const write = { access, actions: {
    onEdit: () => start("update", { target: { id: meta && meta.id } }),
    onMove: () => start("move", { target: { id: meta && meta.id } }),
    onDelete: () => start("delete", { target: { id: meta && meta.id } }),
    onNew: () => start("create", { parentId: meta && meta.id }),
  } };
  repaintCurrent = paint;
  onAction = (id, mode) => start(mode, { target: { id } });
  newSlot.appendChild(newDocButton({ access, onNew: () => start("create", { parentId: meta && meta.id ? meta.id : null }) }));
  paint();

  if (!changesCache || changesCache.key !== `${project}|${access.allowed}`) changesCache = { key: `${project}|${access.allowed}`, panel: changesPanel({ project, deps: { ...io } }) };
  return h("div", { class: "z-stack z-gap-3" }, stage, changesCache.panel.node);
}

function readerBlock(r, index, req, write, closeHref, notify) {
  if (!r.doc || !r.doc.ok) {
    const err = r.doc && r.doc.error;
    const notFound = err && err.status === 404;
    return h("div", { class: "z-stack z-gap-2" }, blockError(notFound ? "Nó não encontrado" : "Documento indisponível", err, errorMessage(err)),
      h("p", { class: "app-sub" }, notFound ? "O id ou o caminho não está no índice (o coletor roda a cada hora). Escolha outro nó na árvore." : "Tente de novo em instantes."),
      h("a", { class: "z-btn z-btn--sm", href: closeHref }, "Fechar"));
  }
  const ask = write && req.project ? { allowed: !!write.access.allowed, open: (args) => askAgent(docContext({ ...args, href: location.hash }), { notify: notify || (() => {}) }) } : null;
  return reader({ doc: r.doc.data, index, req, write, closeHref, ask });
}

function incidentsTab(r, ctx) {
  if (!r.events.ok) return panel({ title: "Incidentes abertos" }, blockError("Eventos indisponíveis", r.events.error));
  const open = openIncidents(r);
  const resolve = (e, btn) => withBusy(btn, async () => {
    try { await api(`events/${e.id}/resolve`, { method: "POST" }); ctx.notify("ok", "Resolvido", `Evento #${e.id}`); ctx.reload(); }
    catch (err) { ctx.notify("fail", "Não resolveu", errorMessage(err)); }
  });
  return panel({ title: "Incidentes abertos", meta: countBadge(open.length, "fail") },
    open.length ? h("ul", { class: "app-items" }, open.map((e) => h("li", null,
      h("div", { class: "app-row" }, status({ kind: SEV_KIND[e.severity] || "unknown", words: SEV_WORD[e.severity] || e.severity || "?", showAge: false }), h("span", { class: "app-sub" }, WORD[e.kind] || e.kind), e.project ? h("span", { class: "app-sub" }, e.project) : null, h("span", { class: "app-grow" }), button("Resolver", { onclick: (ev) => resolve(e, ev.currentTarget) })),
      h("span", { class: "app-break" }, e.body), h("span", { class: "app-sub" }, `${dateTimeText(e.ts)} (${agoText(e.ts)})`)))) : empty("Nenhum incidente aberto."));
}

function eventsTab(r) {
  if (!r.events.ok) return panel({ title: "Eventos recentes" }, blockError("Eventos indisponíveis", r.events.error));
  const list = (r.events.data.events || []).slice(0, 30);
  return panel({ title: "Eventos recentes", meta: status({ kind: "ok", at: r.events.data.sampled_at, live: true }) },
    list.length ? h("ul", { class: "app-items" }, list.map((e) => h("li", null,
      h("div", { class: "app-row" }, status({ kind: SEV_KIND[e.severity] || "unknown", words: SEV_WORD[e.severity] || e.severity || "?", showAge: false }), h("span", { class: "app-sub" }, WORD[e.kind] || e.kind), e.project ? h("span", { class: "app-sub" }, e.project) : null, h("span", { class: "app-sub" }, agoText(e.ts)), e.resolved_at ? h("span", { class: "app-sub" }, "resolvido") : null),
      h("span", { class: "app-break app-clamp" }, e.body)))) : empty("Nenhum evento."));
}

function registerEvent(ctx, r) {
  const slugs = r.projects.ok ? r.projects.data.projects.map((p) => p.slug).sort() : [];
  return runForm(ctx, {
    title: "Registrar evento", submitLabel: "Registrar", values: { kind: "incident", severity: "warning" },
    fields: [
      { name: "kind", label: "Tipo", type: "select", options: EVENT_KIND.map((v) => ({ value: v, label: WORD[v] })) },
      { name: "severity", label: "Gravidade", type: "select", options: EVENT_SEVERITY.map((v) => ({ value: v, label: WORD[v] })) },
      { name: "project", label: "Projeto (opcional)", type: "select", options: [{ value: "", label: "sem projeto" }, ...slugs.map((s) => ({ value: s, label: s }))] },
      { name: "body", label: "O que aconteceu", type: "textarea", rows: 5, maxlength: 4000, counter: true, hint: "1 a 4000 caracteres. Segredos são removidos pelo servidor." },
    ],
    validate: validateEvent,
    onSubmit: (v) => api("events", { method: "POST", body: eventBody(v) }),
  }, "Evento registrado", (e) => `#${e.id} ${WORD[e.kind] || e.kind}`);
}
