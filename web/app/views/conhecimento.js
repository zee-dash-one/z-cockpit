// Conhecimento: searchable index of ADRs/docs/runbooks, plus incidents and recent events with "resolver".
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll, errorMessage } from "../lib/errors.js";
import { panel, chip, ageBadge, blockError, empty, dataTable, button, withBusy, nextId } from "../lib/ui.js";
import { agoText, dateTimeText, sizeText } from "../lib/format.js";

const filters = { project: "", kind: "", q: "" }; // survive refreshes
const KIND_WORD = { adr: "ADR", doc: "doc", runbook: "runbook" };
const SEV_TONE = { critical: "fail", warning: "warn", info: "info" };

function knowledgeUrl() {
  const p = new URLSearchParams({ limit: "500" });
  if (filters.project) p.set("project", filters.project);
  if (filters.kind) p.set("kind", filters.kind);
  if (filters.q.trim()) p.set("q", filters.q.trim().slice(0, 100));
  return `knowledge?${p}`;
}

export default {
  title: "Conhecimento",

  load() {
    return loadAll({ knowledge: () => api(knowledgeUrl()), projects: () => api("projects"), events: () => api("events?limit=60") });
  },

  render(r, route, ctx) {
    return h("div", { class: "app-screen" }, filterForm(r, ctx), knowledgeTable(r), h("div", { class: "app-cols app-cols--wide" }, incidentsPanel(r, ctx), eventsPanel(r)));
  },
};

function filterForm(r, ctx) {
  const ids = [nextId("kp"), nextId("kk"), nextId("kq")];
  const slugs = r.projects.ok ? r.projects.data.projects.map((p) => p.slug).sort() : [];
  const project = h("select", { id: ids[0] }, h("option", { value: "" }, "todos"), slugs.map((s) => h("option", { value: s, selected: s === filters.project }, s)));
  const kind = h("select", { id: ids[1] }, [["", "todos"], ["adr", "ADR"], ["doc", "doc (.docs)"], ["runbook", "runbook"]].map(([v, l]) => h("option", { value: v, selected: v === filters.kind }, l)));
  const q = h("input", { id: ids[2], type: "search", maxlength: "100", placeholder: "parte do título", autocomplete: "off" });
  q.value = filters.q;
  const apply = (e) => { if (e) e.preventDefault(); filters.project = project.value; filters.kind = kind.value; filters.q = q.value; ctx.reload(); };
  project.addEventListener("change", apply); kind.addEventListener("change", apply);
  return h("form", { class: "app-filters", role: "search", "aria-label": "Filtros do índice", onsubmit: apply },
    h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: ids[0] }, "Projeto"), h("span", { class: "z-input z-select" }, project)),
    h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: ids[1] }, "Tipo"), h("span", { class: "z-input z-select" }, kind)),
    h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: ids[2] }, "Título"), h("span", { class: "z-input" }, q)),
    button("Buscar", { kind: "primary", small: false, type: "submit" }));
}

function knowledgeTable(r) {
  if (!r.knowledge.ok) return panel({ title: "Índice" }, blockError("Índice indisponível", r.knowledge.error));
  const docs = r.knowledge.data.docs || [];
  return dataTable({
    title: "Índice de conhecimento", label: "Índice de conhecimento", searchLabel: "Filtrar nesta lista", keep: "knowledge-search", rows: docs, pageSize: 25, emptyText: "Nenhum documento com esses filtros.",
    columns: [
      { label: "Título", value: (d) => d.title || "", cell: (d) => h("span", { class: "app-break" }, d.title || "(sem título)") },
      { label: "Caminho", value: (d) => d.path || "", cell: (d) => h("span", { class: "app-mono app-sub" }, d.path) },
      { label: "Tipo", value: (d) => d.kind || "", cell: (d) => chip("info", KIND_WORD[d.kind] || d.kind || "?") },
      { label: "Projeto", value: (d) => d.project || "", cell: (d) => (d.project ? h("a", { class: "app-link", href: `#/portfolio/${encodeURIComponent(d.project)}` }, d.project) : "") },
      { label: "Tamanho", num: true, value: (d) => d.size ?? -1, cell: (d) => sizeText(d.size) },
      { label: "Atualizado", value: (d) => d.mtime || "", cell: (d) => agoText(d.mtime) },
    ],
  });
}

function incidentsPanel(r, ctx) {
  if (!r.events.ok) return panel({ title: "Incidentes" }, blockError("Eventos indisponíveis", r.events.error));
  const open = (r.events.data.events || []).filter((e) => (e.kind === "incident" || e.kind === "alert") && !e.resolved_at);
  const resolve = (e, btn) => withBusy(btn, async () => {
    try { await api(`events/${e.id}/resolve`, { method: "POST" }); ctx.notify("ok", "Resolvido", `Evento #${e.id}`); ctx.reload(); }
    catch (err) { ctx.notify("fail", "Não resolveu", errorMessage(err)); }
  });
  return panel({ title: "Incidentes abertos", meta: open.length ? chip("fail", String(open.length)) : chip("ok", "0") },
    open.length ? h("ul", { class: "app-items" }, open.map((e) => h("li", null,
      h("div", { class: "app-row" }, chip(SEV_TONE[e.severity] || "neutral", e.severity || "?"), chip("neutral", e.kind), e.project ? h("span", { class: "app-sub" }, e.project) : null, h("span", { class: "app-grow" }), button("Resolver", { onclick: (ev) => resolve(e, ev.currentTarget) })),
      h("span", { class: "app-break" }, e.body), h("span", { class: "app-sub" }, `${dateTimeText(e.ts)} (${agoText(e.ts)})`)))) : empty("Nenhum incidente aberto."));
}

function eventsPanel(r) {
  if (!r.events.ok) return panel({ title: "Eventos recentes" }, blockError("Eventos indisponíveis", r.events.error));
  const list = (r.events.data.events || []).slice(0, 30);
  return panel({ title: "Eventos recentes", meta: ageBadge({ at: r.events.data.sampled_at }) },
    list.length ? h("ul", { class: "app-items" }, list.map((e) => h("li", null,
      h("div", { class: "app-row" }, chip(SEV_TONE[e.severity] || "neutral", e.kind), e.project ? h("span", { class: "app-sub" }, e.project) : null, h("span", { class: "app-sub" }, agoText(e.ts)), e.resolved_at ? chip("ok", "resolvido") : null),
      h("span", { class: "app-break app-clamp" }, e.body)))) : empty("Nenhum evento."));
}
