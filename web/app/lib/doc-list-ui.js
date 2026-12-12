// A table of the docs of `.docs/` that carry a tag (PRDs, prompts): title (link to the Conhecimento screen, where the doc is read and
// edited), state, sections, last update, file. One table for every tag: nothing about the doc itself is kept here (one source).
import { h } from "./dom.js";
import { link, dataTable } from "./ui.js";
import { flowState } from "./status-ui.js";
import { docHash } from "./kn-data.js";

export const STATUS_WORD = { draft: "rascunho", review: "em revisão", stable: "estável", deprecated: "obsoleto" };

/** Href of a doc of a project in the Conhecimento screen. */
export const docOf = (slug, d) => docHash({ id: d.id, project: slug });

/** `docs` = [{ id, title, summary, status, sections, updated, path }]. `keep` is the table id (search, sort and page survive refreshes). */
export function docTable(docs, slug, { title, label, searchLabel, keep, emptyText, column }) {
  return dataTable({
    title, label, searchLabel, keep, rows: docs, pageSize: 10, emptyText,
    columns: [
      { label: column, value: (d) => d.title, cell: (d) => h("div", { class: "z-stack z-gap-1" }, link(docOf(slug, d), d.title, { class: "app-link app-break" }), d.summary ? h("span", { class: "app-sub app-break" }, d.summary) : null) },
      { label: "Estado", value: (d) => d.status || "", cell: (d) => flowState(STATUS_WORD[d.status] || d.status || "sem estado") },
      { label: "Seções", num: true, value: (d) => d.sections || 0, cell: (d) => String(d.sections || 0) },
      { label: "Atualizado", value: (d) => d.updated || "", cell: (d) => h("span", { class: "app-sub" }, d.updated || "—") },
      { label: "Arquivo", value: (d) => d.path, cell: (d) => h("span", { class: "app-mono app-break" }, d.path) },
    ],
  });
}
