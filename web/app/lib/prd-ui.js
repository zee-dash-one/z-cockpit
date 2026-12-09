// PRDs of a project: the docs of `.docs/` that carry the tag `prd` (GET projects/{slug}/prds), shown as a list that opens each
// one in the Conhecimento screen, where it is read and edited. One source (.docs/fonte-unica.md): nothing about a PRD is kept here.
import { h } from "./dom.js";
import { link, empty, dataTable } from "./ui.js";
import { flowState } from "./status-ui.js";
import { docHash } from "./kn-data.js";

export const STATUS_WORD = { draft: "rascunho", review: "em revisão", stable: "estável", deprecated: "obsoleto" };
export const PRD_RULE = "Um PRD é um doc do `.docs/` com a tag `prd` no cabeçalho. Para criar, use Novo documento na tela Conhecimento e ponha `prd` nas tags.";

/** Href of a PRD in the Conhecimento screen. */
export const prdHref = (slug, p) => docHash({ id: p.id, project: slug });

/** Rows from the API answer: [] when it has none. */
export const prdRows = (data) => (data && Array.isArray(data.prds) ? data.prds : []);

/** The list: title (link), state, sections, last update. `compact` is the short form used inside the portfolio. */
export function prdTable(prds, slug, { compact = false } = {}) {
  if (!prds.length) return empty("Este projeto não tem PRD ainda.");
  if (compact) {
    return h("ul", { class: "app-items" }, prds.map((p) => h("li", null,
      h("div", { class: "app-row" }, link(prdHref(slug, p), p.title, { class: "app-link app-break app-grow" }), flowState(STATUS_WORD[p.status] || p.status || "sem estado")),
      h("span", { class: "app-sub" }, [p.summary || "", p.updated ? ` · atualizado ${p.updated}` : ""].join("")))));
  }
  return dataTable({
    title: "PRDs", label: "PRDs do projeto", searchLabel: "Buscar PRD", keep: "prds", rows: prds, pageSize: 10, emptyText: "Este projeto não tem PRD ainda.",
    columns: [
      { label: "PRD", value: (p) => p.title, cell: (p) => h("div", { class: "z-stack z-gap-1" }, link(prdHref(slug, p), p.title, { class: "app-link app-break" }), p.summary ? h("span", { class: "app-sub app-break" }, p.summary) : null) },
      { label: "Estado", value: (p) => p.status || "", cell: (p) => flowState(STATUS_WORD[p.status] || p.status || "sem estado") },
      { label: "Seções", num: true, value: (p) => p.sections || 0, cell: (p) => String(p.sections || 0) },
      { label: "Atualizado", value: (p) => p.updated || "", cell: (p) => h("span", { class: "app-sub" }, p.updated || "—") },
      { label: "Arquivo", value: (p) => p.path, cell: (p) => h("span", { class: "app-mono app-break" }, p.path) },
    ],
  });
}
