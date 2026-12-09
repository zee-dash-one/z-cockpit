// PRDs: the PRDs of a project, read from the docs of `.docs/` (single source). Each one opens in the Conhecimento screen.
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { blockError, alertBox, empty, link } from "../lib/ui.js";
import { status } from "../lib/status-ui.js";
import { projectPicker } from "../lib/crud.js";
import { prdTable, prdRows, PRD_RULE } from "../lib/prd-ui.js";
import { docHash } from "../lib/kn-data.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.slowMs };

export default {
  title: "PRDs",
  async load(route) {
    const projects = await loadAll({ projects: () => api("projects") });
    if (!projects.projects.ok) return { projects: projects.projects };
    const list = projects.projects.data.projects || [];
    const slug = route.slug || (list.find((p) => p.is_active) || list[0] || {}).slug || null;
    if (!slug) return { projects: projects.projects, slug: null };
    const more = await loadAll({ prds: () => api(`projects/${encodeURIComponent(slug)}/prds`) });
    return { projects: projects.projects, slug, ...more };
  },

  render(r) {
    if (!r.projects.ok) return h("div", { class: "app-screen" }, blockError("Projetos indisponíveis", r.projects.error));
    const list = r.projects.data.projects || [];
    if (!r.slug) return h("div", { class: "app-screen" }, empty("Nenhum projeto cadastrado."));
    if (!list.some((p) => p.slug === r.slug)) return h("div", { class: "app-screen" }, projectPicker({ projects: list, slug: list[0].slug, base: "prds" }), alertBox("warn", "Projeto não encontrado", `"${r.slug}" não está no portfólio.`));
    return h("div", { class: "app-screen" },
      h("div", { class: "app-toolbar" }, projectPicker({ projects: list, slug: r.slug, base: "prds" }), h("span", { class: "app-grow" }),
        r.prds.ok ? status({ kind: "ok", at: r.prds.data.sampled_at, live: true }) : null),
      !r.prds.ok ? blockError("PRDs indisponíveis", r.prds.error) : prdTable(prdRows(r.prds.data), r.slug),
      h("p", { class: "app-sub" }, PRD_RULE, " ", link(docHash({ project: r.slug }), "Abrir o Conhecimento", { class: "app-link" })));
  },
};
