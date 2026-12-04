// Conhecimento: #/conhecimento (busca inteligente no índice), #/conhecimento/incidentes (resolver) e #/conhecimento/eventos.
// Each tab loads only what it draws. The tab is route.section (see lib/sections.js).
import { api } from "/cockpit/lib/cockpit-api.js";
import { h, icon } from "../lib/dom.js";
import { loadAll, errorMessage } from "../lib/errors.js";
import { panel, empty, button, withBusy, blockError, nextId } from "../lib/ui.js";
import { status, countBadge } from "../lib/status-ui.js";
import { searchBox, highlightParts, makeViewStore, installSlashShortcut } from "../lib/smart-search.js";
import { runForm } from "../lib/crud.js";
import { validateEvent, eventBody, EVENT_KIND, EVENT_SEVERITY } from "../lib/forms.js";
import { agoText, dateTimeText, sizeText } from "../lib/format.js";
import { searchGroups, pageDocs, indexStats, loadOpen, saveOpen, KIND_WORD } from "../lib/knowledge-view.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.slowMs };

const TABS = [{ id: null, label: "Índice" }, { id: "incidentes", label: "Incidentes" }, { id: "eventos", label: "Eventos" }];
const TAB_LABEL = Object.fromEntries(TABS.filter((t) => t.id).map((t) => [t.id, t.label]));
const SEARCH_ID = "conhecimento-busca";
const SEV_KIND = { critical: "fail", high: "fail", medium: "warn", warning: "warn", warn: "warn" };
const SEV_WORD = { critical: "crítico", high: "alto", medium: "médio", warning: "aviso", warn: "aviso", info: "info" };
const WORD = { incident: "incidente", decision: "decisão", note: "nota", alert: "alerta", info: "info", warning: "aviso", critical: "crítico" };

const viewStore = makeViewStore("cockpit.conhecimento.view", { project: "", kind: "" }); // filters survive reloads and visits
const localStore = () => { try { return localStorage; } catch (_) { return null; } };
let query = ""; // search text survives refreshes (module state, like the old filters)

const sectionOf = (route) => (route && route.section) || null;

function knowledgeUrl(view) {
  const p = new URLSearchParams({ limit: "500" });
  if (view.project) p.set("project", view.project);
  if (view.kind) p.set("kind", view.kind);
  return `knowledge?${p}`;
}

export default {
  title: "Conhecimento",
  titleFor: (route) => (sectionOf(route) ? `Conhecimento · ${TAB_LABEL[sectionOf(route)]}` : "Conhecimento"),

  load(route) {
    const tab = sectionOf(route);
    const base = { projects: () => api("projects"), events: () => api("events?limit=60") }; // events: incidents count and the tabs
    const view = viewStore.load(localStore());
    return loadAll(tab ? base : { ...base, knowledge: () => api(knowledgeUrl(view)) });
  },

  render(r, route, ctx) {
    const tab = sectionOf(route);
    installSlashShortcut(tab ? null : () => document.getElementById(SEARCH_ID));
    const body = !tab ? indexTab(r, ctx) : tab === "incidentes" ? incidentsTab(r, ctx) : eventsTab(r);
    return h("div", { class: "app-screen" },
      h("nav", { class: "app-tabs", "aria-label": "Abas de Conhecimento" },
        TABS.map((t) => h("a", { class: "app-tab", href: t.id ? `#/conhecimento/${t.id}` : "#/conhecimento", "aria-current": (t.id || null) === (tab || null) ? "page" : null }, t.label))),
      h("div", { class: "app-toolbar" }, h("span", { class: "app-grow" }), button("Registrar evento", { kind: "primary", small: false, onclick: () => registerEvent(ctx, r) })),
      body);
  },
};

function openIncidents(r) {
  if (!r.events.ok) return [];
  return (r.events.data.events || []).filter((e) => (e.kind === "incident" || e.kind === "alert") && !e.resolved_at);
}

/** Index: 4 numbers, search + filters, then collapsed project groups (newest activity first). */
function indexTab(r, ctx) {
  const view = viewStore.load(localStore());
  const save = (patch) => { viewStore.save(localStore(), { ...view, ...patch }); ctx.reload(); };
  const open = openIncidents(r);
  if (!r.knowledge.ok) return h("div", { class: "z-stack z-gap-3" }, panel({ title: "Índice" }, blockError("Índice indisponível", r.knowledge.error)));

  const docs = r.knowledge.data.docs || [];
  const st = indexStats(docs, open.length);
  const stat = (label, value, href) => h(href ? "a" : "div", { class: "app-stat", href: href || null, "data-tone": "neutral" },
    h("span", { class: "app-stat__label" }, label), h("strong", { class: "app-stat__value" }, String(value)));
  const stats = h("div", { class: "app-stats" }, stat("Documentos", st.docs), stat("Projetos com docs", st.projects), stat("Atualizados em 7 dias", st.recent),
    stat("Incidentes abertos", st.incidents, "#/conhecimento/incidentes"));

  const slugs = r.projects.ok ? r.projects.data.projects.map((p) => p.slug).sort() : [];
  const ids = [nextId("kp"), nextId("kk")];
  const count = h("span", { class: "app-sub", role: "status", "aria-live": "polite" });
  const list = h("div", null);
  const openSet = loadOpen(sessionStore());
  const pages = new Map(); // project -> pages shown
  const paint = () => {
    const searching = query.trim() !== "";
    const { groups, shown, total } = searchGroups(docs, query);
    count.textContent = searching ? `${shown} de ${total}` : "";
    list.replaceChildren(groups.length ? h("div", { class: "z-stack z-gap-2" }, groups.map((g) => groupNode(g, searching, openSet, pages, paint))) : empty("Nenhum documento com esses filtros."));
  };
  const input = searchBox({ id: SEARCH_ID, value: query, placeholder: "título, projeto ou tipo (/)", onInput: (v) => { query = v; paint(); } });
  const project = h("select", { id: ids[0] }, h("option", { value: "" }, "todos"), slugs.map((s) => h("option", { value: s, selected: s === view.project }, s)));
  const kind = h("select", { id: ids[1] }, [["", "todos"], ["adr", "ADR"], ["doc", "doc (.docs)"], ["runbook", "runbook"]].map(([v, l]) => h("option", { value: v, selected: v === view.kind }, l)));
  project.addEventListener("change", () => save({ project: project.value }));
  kind.addEventListener("change", () => save({ kind: kind.value }));
  paint();

  const form = h("div", { class: "app-filters", role: "search", "aria-label": "Busca no índice" },
    field("Buscar", SEARCH_ID, input, true), field("Projeto", ids[0], project), field("Tipo", ids[1], kind), count);
  return h("div", { class: "z-stack z-gap-3" }, stats, form, list);
}

const sessionStore = () => { try { return sessionStorage; } catch (_) { return null; } };

function hl(text, q) { return highlightParts(text, q).map((p) => (p.hit ? h("mark", null, p.text) : p.text)); }

function groupNode(g, searching, openSet, pages, repaint) {
  const isOpen = searching || openSet.has(g.project); // a search opens every group with a hit
  const det = h("details", { class: "app-kn-group", open: isOpen },
    h("summary", { class: "app-kn-head" }, icon("M9 6l6 6-6 6"), h("strong", { class: "app-kn-name app-break" }, searching ? hl(g.project, query) : g.project),
      h("span", { class: "app-sub" }, `${g.docs.length} ${g.docs.length === 1 ? "documento" : "documentos"}`), h("span", { class: "app-sub app-kn-age" }, agoText(g.latestAt))));
  det.addEventListener("toggle", () => {
    if (searching) return; // searching forces open: do not overwrite the remembered state
    if (det.open) openSet.add(g.project); else openSet.delete(g.project);
    saveOpen(sessionStore(), openSet);
  });
  if (isOpen) {
    const { items, remaining } = pageDocs(g.docs, pages.get(g.project) || 1);
    det.append(h("ul", { class: "app-items" }, items.map((d) => docItem(d, searching))),
      remaining ? button(`Mostrar mais (${remaining})`, { small: true, onclick: () => { pages.set(g.project, (pages.get(g.project) || 1) + 1); openSet.add(g.project); repaint(); } }) : null);
  } else {
    // lazy: draw documents only when first opened
    det.addEventListener("toggle", () => { if (det.open && !det.querySelector("ul")) repaint(); }, { once: false });
  }
  return det;
}

function field(label, id, control, plain) {
  return h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: id }, label), h("span", { class: plain ? "z-input" : "z-input z-select" }, control));
}

function docItem(d, searching) {
  const title = d.title || "(sem título)";
  return h("li", { title: d.path || null },
    h("div", { class: "app-row" }, h("span", { class: "app-break" }, searching ? hl(title, query) : title), h("span", { class: "app-sub" }, KIND_WORD[d.kind] || d.kind || "?"),
      h("span", { class: "app-grow" }), h("span", { class: "app-sub" }, `${sizeText(d.size)} · ${agoText(d.mtime)}`)));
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
