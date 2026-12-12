// Prompts: the docs of `.docs/` that carry the tag `prompt` (GET prompts), grouped by project. The doc is the one source:
// whoever runs a prompt (the dispatch, the news pipeline) reads it from there when it is used, and the Hil reads and edits it
// in the Conhecimento screen (the editor has "Pedir a um agente"). Nothing about a prompt is kept in this screen.
import { h } from "./dom.js";
import { link, empty } from "./ui.js";
import { docTable } from "./doc-list-ui.js";

export const PROMPT_RULE = "Um prompt é um documento da pasta .docs com a tag «prompt» no cabeçalho. Quem roda lê o próprio doc na hora de usar: o que você salvar vale já na próxima execução. Para criar, use Novo documento na tela Conhecimento e ponha «prompt» nas tags.";

/** Groups from the API answer: [] when it has none. */
export const promptGroups = (data) => (data && Array.isArray(data.groups) ? data.groups : []);
export const promptCount = (data) => promptGroups(data).reduce((n, g) => n + g.prompts.length, 0);

/** One panel per project (its name links to the project), each a table of its prompts. */
export function promptsView(data) {
  const groups = promptGroups(data);
  const intro = h("p", { class: "app-sub" }, PROMPT_RULE);
  if (!groups.length) return h("div", { class: "z-stack z-gap-3" }, intro, empty("Nenhum projeto tem prompt ainda."));
  return h("div", { class: "z-stack z-gap-4", "data-prompts": "" }, intro, ...groups.map((g) => h("section", { class: "z-stack z-gap-2", "data-project": g.project },
    h("h3", { class: "app-row" }, link(`#/portfolio/${encodeURIComponent(g.project)}`, g.name || g.project, { class: "app-link" }), h("span", { class: "app-sub" }, `${g.prompts.length} prompt${g.prompts.length === 1 ? "" : "s"}`)),
    docTable(g.prompts, g.project, { title: `Prompts de ${g.name || g.project}`, label: `Prompts de ${g.name || g.project}`, searchLabel: "Buscar prompt", keep: `prompts-${g.project}`, emptyText: "Este projeto não tem prompt ainda.", column: "Prompt" }))));
}
