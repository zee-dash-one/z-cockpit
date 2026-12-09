// PRDs e especificações: versions per project, create a version, change status, read the content as plain text.
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { blockError, dataTable, button, alertBox, empty, confirmDialog } from "../lib/ui.js";
import { flowState, status } from "../lib/status-ui.js";
import { runForm, doWrite, projectPicker } from "../lib/crud.js";
import { validateDoc, docBody } from "../lib/forms.js";
import { dateTimeText, agoText } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.slowMs };

const STATUS_WORD = { rascunho: "rascunho", vigente: "vigente", substituido: "substituído" };
const KIND_WORD = { prd: "PRD", spec: "especificação" };

export default {
  title: "PRDs",
  async load(route) {
    const projects = await loadAll({ projects: () => api("projects") });
    if (!projects.projects.ok) return { projects: projects.projects };
    const list = projects.projects.data.projects || [];
    const slug = route.slug || (list.find((p) => p.is_active) || list[0] || {}).slug || null;
    if (!slug) return { projects: projects.projects, slug: null };
    const more = await loadAll({ docs: () => api(`projects/${encodeURIComponent(slug)}/docs`) });
    return { projects: projects.projects, slug, ...more };
  },

  render(r, route, ctx) {
    if (!r.projects.ok) return h("div", { class: "app-screen" }, blockError("Projetos indisponíveis", r.projects.error));
    const list = r.projects.data.projects || [];
    if (!r.slug) return h("div", { class: "app-screen" }, empty("Nenhum projeto cadastrado."));
    if (!list.some((p) => p.slug === r.slug)) return h("div", { class: "app-screen" }, projectPicker({ projects: list, slug: list[0].slug, base: "prds" }), alertBox("warn", "Projeto não encontrado", `Não há projeto "${r.slug}".`));
    const docs = r.docs.ok ? r.docs.data.docs || [] : [];
    return h("div", { class: "app-screen" },
      h("div", { class: "app-toolbar" }, projectPicker({ projects: list, slug: r.slug, base: "prds" }), h("span", { class: "app-grow" }), r.docs.ok ? status({ kind: "ok", at: r.docs.data.sampled_at, live: true }) : null,
        button("Nova versão", { kind: "primary", small: false, onclick: () => createDoc(ctx, r.slug) })),
      !r.docs.ok ? blockError("Documentos indisponíveis", r.docs.error) : dataTable({
        title: "Versões", label: "Versões de PRD e especificação", searchLabel: "Buscar versão", keep: "docs", rows: docs, pageSize: 10, emptyText: "Nenhuma versão ainda.",
        columns: [
          { label: "Tipo", value: (d) => d.kind, cell: (d) => KIND_WORD[d.kind] || d.kind },
          { label: "Título", value: (d) => d.title, cell: (d) => h("span", { class: "app-break" }, d.title) },
          { label: "Versão", num: true, value: (d) => d.version, cell: (d) => `v${d.version}` },
          { label: "Estado", value: (d) => d.status, cell: (d) => (d.status === "vigente" ? status({ kind: "ok", showAge: false, words: STATUS_WORD.vigente }) : flowState(STATUS_WORD[d.status] || d.status)) },
          { label: "Criado", value: (d) => d.created_at || "", cell: (d) => h("span", { class: "app-sub" }, `${d.created_by || "?"} · ${agoText(d.created_at)}`) },
          { label: "Ações", sort: false, cell: (d) => h("div", { class: "app-actions" },
            button("Ler", { onclick: () => readDoc(r.slug, d) }),
            d.status === "rascunho" ? button("Tornar vigente", { kind: "primary", onclick: (e) => setStatus(ctx, e.currentTarget, r.slug, d, "vigente") }) : null,
            d.status === "vigente" ? button("Marcar substituído", { onclick: (e) => setStatus(ctx, e.currentTarget, r.slug, d, "substituido") }) : null) },
        ],
      }),
      h("p", { class: "app-sub" }, "O texto de uma versão não muda: para alterar, crie uma nova versão. Só uma versão vigente por projeto e tipo; tornar vigente substitui a anterior."));
  },
};

function createDoc(ctx, slug) {
  return runForm(ctx, {
    title: `Nova versão em ${slug}`, submitLabel: "Criar versão", values: { kind: "prd", status: "rascunho" },
    fields: [
      { name: "kind", label: "Tipo", type: "select", options: [{ value: "prd", label: "PRD" }, { value: "spec", label: "Especificação" }] },
      { name: "title", label: "Título", type: "text", maxlength: 200 },
      { name: "body", label: "Conteúdo (markdown, mostrado só como texto)", type: "textarea", rows: 14, counter: true, hint: "10 a 500000 caracteres." },
      { name: "status", label: "Estado", type: "select", options: [{ value: "rascunho", label: "rascunho" }, { value: "vigente", label: "vigente (substitui a anterior)" }] },
    ],
    validate: validateDoc,
    onSubmit: (v) => api(`projects/${encodeURIComponent(slug)}/docs`, { method: "POST", body: docBody(v) }),
  }, "Versão criada", (d) => `${d.title} v${d.version}`);
}

async function setStatus(ctx, btn, slug, d, status) {
  if (status === "substituido") {
    const ok = await confirmDialog({ title: "Marcar como substituído?", body: `"${d.title}" v${d.version} deixa de ser a versão vigente e não pode ser reaberta.`, confirmLabel: "Marcar substituído", danger: true, needsCheck: "Entendo." });
    if (!ok) return;
  }
  return doWrite(ctx, btn, () => api(`projects/${encodeURIComponent(slug)}/docs/${d.id}`, { method: "PATCH", body: { status } }), "Estado mudado", `${d.title} v${d.version}: ${STATUS_WORD[status]}`);
}

async function readDoc(slug, d) {
  const dlg = h("dialog", { class: "z-dialog app-dialog app-dialog--full", "aria-label": `${d.title} v${d.version}` },
    h("form", { method: "dialog", class: "z-dialog__form" }, h("h4", { class: "z-dialog__title" }, `${d.title} · v${d.version}`),
      h("div", { class: "z-dialog__body z-stack z-gap-3" }, h("span", { class: "app-sub" }, `${KIND_WORD[d.kind] || d.kind} · ${STATUS_WORD[d.status] || d.status} · ${dateTimeText(d.created_at)}`), h("pre", { class: "app-change", id: "doc-body" }, "Carregando...")),
      h("div", { class: "z-dialog__actions" }, h("button", { type: "submit", class: "z-btn" }, "Fechar"))));
  dlg.addEventListener("close", () => dlg.remove());
  document.body.appendChild(dlg);
  dlg.showModal();
  try {
    const full = await api(`projects/${encodeURIComponent(slug)}/docs/${d.id}`);
    dlg.querySelector("#doc-body").textContent = full.body || "";
  } catch (err) {
    dlg.querySelector("#doc-body").textContent = `Não foi possível ler: ${err.message}`;
  }
}
