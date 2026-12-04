// Mudanças: project change memory (read) and the form that registers a change or a summary of the old ones.
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { blockError, panel, dataTable, button, alertBox, empty } from "../lib/ui.js";
import { status } from "../lib/status-ui.js";
import { runForm, projectPicker } from "../lib/crud.js";
import { validateChange, changeBody, validateSummary, summaryBody, CHANGE_ENV, CHANGE_KIND } from "../lib/forms.js";
import { dateTimeText } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.slowMs };

export default {
  title: "Mudanças",
  async load(route) {
    const projects = await loadAll({ projects: () => api("projects") });
    if (!projects.projects.ok) return { projects: projects.projects };
    const list = projects.projects.data.projects || [];
    const slug = route.slug || (list.find((p) => p.is_active) || list[0] || {}).slug || null;
    if (!slug) return { projects: projects.projects, slug: null };
    const more = await loadAll({ changes: () => api(`projects/${encodeURIComponent(slug)}/changes?limit=30`) });
    return { projects: projects.projects, slug, ...more };
  },

  render(r, route, ctx) {
    if (!r.projects.ok) return h("div", { class: "app-screen" }, blockError("Projetos indisponíveis", r.projects.error));
    const list = r.projects.data.projects || [];
    if (!r.slug) return h("div", { class: "app-screen" }, empty("Nenhum projeto cadastrado."));
    if (!list.some((p) => p.slug === r.slug)) return h("div", { class: "app-screen" }, projectPicker({ projects: list, slug: list[0].slug, base: "memoria" }), alertBox("warn", "Projeto não encontrado", `Não há projeto "${r.slug}".`));
    const c = r.changes.ok ? r.changes.data : null;
    return h("div", { class: "app-screen" },
      h("div", { class: "app-toolbar" }, projectPicker({ projects: list, slug: r.slug, base: "memoria" }), h("span", { class: "app-grow" }),
        c ? status({ kind: "ok", at: c.sampled_at, live: true }) : null,
        c && c.needs_summary ? button("Resumir os antigos", { onclick: () => summarize(ctx, r.slug) }) : null,
        button("Registrar mudança", { kind: "primary", small: false, onclick: () => register(ctx, r.slug) })),
      !c ? blockError("Memória indisponível", r.changes.error) : [
        c.needs_summary ? alertBox("warn", "Falta resumir", "Há registros completos além dos 30 mais recentes. Escreva o resumo deles.") : null,
        c.summaries && c.summaries.length ? panel({ title: "Resumos", meta: String(c.summaries.length) }, c.summaries.map((s) => h("div", { class: "z-stack z-gap-1" },
          h("span", { class: "app-sub" }, `${dateTimeText(s.covers_from)} a ${dateTimeText(s.covers_to)} · ${s.covers_count} registros · ${s.created_by || "?"}`), h("p", { class: "app-change" }, s.body)))) : null,
        dataTable({
          title: "Mudanças registradas", label: "Mudanças registradas", searchLabel: "Buscar mudança", keep: "changes", rows: c.changes || [], pageSize: 10, emptyText: "Nenhuma mudança registrada.",
          columns: [
            { label: "Quando", value: (x) => x.occurred_at || "", cell: (x) => dateTimeText(x.occurred_at) },
            { label: "Onde", value: (x) => `${x.env}/${x.kind}`, cell: (x) => h("div", { class: "z-stack z-gap-1" }, h("span", null, `${x.env} · ${x.kind}`), x.ref ? h("span", { class: "app-mono app-sub" }, x.ref) : null) },
            { label: "O que mudou", value: (x) => x.what_changed, cell: (x) => h("div", { class: "app-stack-tight" }, h("p", { class: "app-change" }, x.what_changed),
              x.why ? h("span", { class: "app-sub" }, `Por quê: ${x.why}`) : null, x.verification ? h("span", { class: "app-sub" }, `Verificação: ${x.verification}`) : null, x.pending ? h("span", { class: "app-sub" }, `Pendente: ${x.pending}`) : null,
              x.files && x.files.length ? h("span", { class: "app-sub app-mono" }, x.files.join(", ")) : null) },
            { label: "Autor", value: (x) => x.actor || "", cell: (x) => x.actor || "?" },
          ],
        }),
        h("p", { class: "app-sub" }, "Registros não são editados nem apagados: o histórico é o ponto. Para corrigir, registre outra mudança."),
      ]);
  },
};

const opt = (list) => list.map((v) => ({ value: v, label: v }));

function register(ctx, slug) {
  return runForm(ctx, {
    title: `Registrar mudança em ${slug}`, submitLabel: "Registrar", values: { env: "repo", kind: "merge" },
    fields: [
      { name: "env", label: "Ambiente", type: "select", options: opt(CHANGE_ENV) },
      { name: "kind", label: "Tipo", type: "select", options: opt(CHANGE_KIND) },
      { name: "ref", label: "Referência (commit, tag ou versão)", type: "text", maxlength: 200 },
      { name: "what_changed", label: "O que mudou", type: "textarea", rows: 4, maxlength: 4000, counter: true, hint: "3 a 4000 caracteres." },
      { name: "why", label: "Por quê (opcional)", type: "textarea", rows: 3, maxlength: 4000 },
      { name: "files", label: "Arquivos (separe por vírgula ou linha)", type: "textarea", rows: 2 },
      { name: "verification", label: "Como foi verificado (opcional)", type: "textarea", rows: 2, maxlength: 4000 },
      { name: "pending", label: "O que ficou pendente (opcional)", type: "textarea", rows: 2, maxlength: 4000 },
      { name: "occurred_at", label: "Quando aconteceu (opcional; padrão: agora)", type: "datetime-local" },
    ],
    validate: validateChange,
    onSubmit: (v) => api(`projects/${encodeURIComponent(slug)}/changes`, { method: "POST", body: changeBody(v) }),
  }, "Mudança registrada", (res) => (res && res.needs_summary ? "Passou de 30 registros: escreva o resumo dos mais antigos." : slug));
}

function summarize(ctx, slug) {
  return runForm(ctx, {
    title: `Resumir mudanças antigas de ${slug}`, intro: "Resume todos os registros completos fora dos 30 mais recentes.", submitLabel: "Salvar resumo",
    fields: [{ name: "body", label: "Resumo", type: "textarea", rows: 8, maxlength: 20000, counter: true, hint: "10 a 20000 caracteres." }],
    validate: validateSummary,
    onSubmit: (v) => api(`projects/${encodeURIComponent(slug)}/changes/summaries`, { method: "POST", body: summaryBody(v) }),
  }, "Resumo salvo", slug);
}
