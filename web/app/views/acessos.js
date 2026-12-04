// Acessos: agents (create, edit, revoke, issue a one-time token) and grants (create, edit actions, revoke). Owner only.
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll, errorMessage } from "../lib/errors.js";
import { blockError, dataTable, button, alertBox, confirmDialog } from "../lib/ui.js";
import { status } from "../lib/status-ui.js";
import { runForm, formDialog, secretDialog } from "../lib/crud.js";
import { validateAgent, agentCreateBody, agentPatchBody, validateGrant, grantCreateBody, grantPatchBody, GRANT_ACTIONS } from "../lib/forms.js";
import { agoText } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.slowMs };

export default {
  title: "Acessos",
  load() { return loadAll({ agents: () => api("agents"), grants: () => api("grants"), projects: () => api("projects") }); },

  render(r, route, ctx) {
    const agents = r.agents.ok ? r.agents.data.agents || [] : [];
    const slugs = r.projects.ok ? r.projects.data.projects.map((p) => p.slug).sort() : [];
    return h("div", { class: "app-screen" },
      alertBox("info", "Só o dono escreve aqui", "Criar, editar, emitir token e revogar exigem a sessão humana do dono. Agentes e outros usuários recebem 403."),
      h("div", { class: "app-toolbar" }, h("h2", null, "Agentes"), h("span", { class: "app-grow" }), r.agents.ok && r.agents.data.sampled_at ? status({ kind: "ok", at: r.agents.data.sampled_at, live: true }) : null,
        button("Novo agente", { kind: "primary", small: false, onclick: () => createAgent(ctx) })),
      !r.agents.ok ? blockError("Agentes indisponíveis", r.agents.error) : dataTable({
        title: "Agentes", label: "Agentes cadastrados", searchLabel: "Buscar agente", keep: "agents-admin", rows: agents, pageSize: 10, emptyText: "Nenhum agente.",
        columns: [
          { label: "Agente", value: (a) => a.slug, cell: (a) => h("div", { class: "app-stack-tight" }, h("strong", null, a.name || a.slug), h("span", { class: "app-sub app-mono" }, a.slug), a.revoked_at ? status({ kind: "fail", showAge: false, words: "revogado" }) : null) },
          { label: "Chave SSH", value: (a) => a.ssh_key_ref || "", cell: (a) => (a.ssh_key_ref ? h("span", { class: "app-mono app-sub" }, a.ssh_key_ref) : "sem chave") },
          { label: "Concessões", num: true, value: (a) => (a.grants || []).length, cell: (a) => String((a.grants || []).length) },
          { label: "Criado", value: (a) => a.created_at || "", cell: (a) => agoText(a.created_at) },
          { label: "Ações", sort: false, cell: (a) => h("div", { class: "app-actions" },
            button("Editar", { onclick: () => editAgent(ctx, a) }), button("Emitir novo token", { onclick: () => rotate(ctx, a) }), button("Revogar", { kind: "danger", onclick: () => revoke(ctx, a) })) },
        ],
      }),
      h("div", { class: "app-toolbar" }, h("h2", null, "Concessões"), h("span", { class: "app-grow" }), button("Nova concessão", { kind: "primary", small: false, onclick: () => createGrant(ctx, agents, slugs) })),
      !r.grants.ok ? blockError("Concessões indisponíveis", r.grants.error) : dataTable({
        title: "Concessões ativas", label: "Concessões ativas", searchLabel: "Buscar concessão", keep: "grants-admin", rows: r.grants.data.grants || [], pageSize: 10, emptyText: "Nenhuma concessão ativa.",
        columns: [
          { label: "Agente", value: (g) => g.agent, cell: (g) => g.agent },
          { label: "Escopo", value: (g) => g.scope, cell: (g) => g.scope },
          { label: "Projeto", value: (g) => g.project || "", cell: (g) => g.project || (g.scope === "servidor" ? "servidor" : "todos os projetos") },
          { label: "Ações", value: (g) => (g.actions || []).join(","), cell: (g) => (g.actions && g.actions.length ? g.actions.join(", ") : h("span", { class: "app-sub" }, "nenhuma (só propõe)")) },
          { label: "Concedida", value: (g) => g.granted_at || "", cell: (g) => h("span", { class: "app-sub" }, `${g.granted_by || "?"} · ${agoText(g.granted_at)}`) },
          { label: "", sort: false, cell: (g) => h("div", { class: "app-actions" }, button("Editar ações", { onclick: () => editGrant(ctx, g) }), button("Revogar", { kind: "danger", onclick: () => revokeGrant(ctx, g) })) },
        ],
      }));
  },
};

const agentFields = (editing) => [
  ...(editing ? [] : [{ name: "slug", label: "Nome interno (slug)", type: "text", maxlength: 40, hint: "Letras minúsculas, números e hífen. É o autor das ações do agente e não muda depois." }]),
  { name: "name", label: "Nome exibido", type: "text", maxlength: 80 },
  { name: "ssh_key_ref", label: "Nome da chave SSH (só o nome, nunca o conteúdo)", type: "text", maxlength: 120 },
  ...(editing ? [] : [{ name: "default_grants", label: "Concessões iniciais", type: "select", options: [{ value: "none", label: "nenhuma (o agente só propõe tarefas)" }, { value: "all", label: "todas (criar, concluir e editar em projetos e servidor)" }] }]),
];

async function createAgent(ctx) {
  let issued = null;
  const saved = await formDialog({
    title: "Novo agente", submitLabel: "Criar agente", values: { default_grants: "none" }, fields: agentFields(false),
    validate: (v) => validateAgent(v),
    onSubmit: async (v) => { const res = await api("agents", { method: "POST", body: agentCreateBody(v) }); issued = res.token; return res; },
  });
  if (saved === null) return;
  const token = issued; issued = null;
  ctx.notify("ok", "Agente criado", saved.agent.slug);
  await secretDialog({ title: `Token de ${saved.agent.slug}`, secret: token, warning: "Este token não será mostrado de novo. Guarde-o agora (por exemplo em /etc/z-cockpit/agent-tokens)." });
  ctx.reload();
}

function editAgent(ctx, a) {
  return runForm(ctx, {
    title: `Editar ${a.slug}`, submitLabel: "Salvar", values: { name: a.name || "", ssh_key_ref: a.ssh_key_ref || "" }, fields: agentFields(true),
    validate: (v) => { const e = validateAgent(v, { editing: true }); if (!Object.keys(e).length && !Object.keys(agentPatchBody(a, v)).length) e.name = "Nada mudou."; return e; },
    onSubmit: (v) => api(`agents/${encodeURIComponent(a.slug)}`, { method: "PATCH", body: agentPatchBody(a, v) }),
  }, "Agente salvo", a.slug);
}

async function rotate(ctx, a) {
  const ok = await confirmDialog({ title: "Emitir um novo token?", body: `O token atual de ${a.slug} deixa de valer agora e o agente para de conseguir escrever até receber o novo.`, confirmLabel: "Emitir novo token", danger: true, needsCheck: "Entendo que o token anterior será invalidado." });
  if (!ok) return;
  let res;
  try { res = await api(`agents/${encodeURIComponent(a.slug)}/token`, { method: "POST" }); } catch (err) { ctx.notify("fail", "Não emitiu o token", errorMessage(err)); return; }
  const token = res.token; res = null;
  await secretDialog({ title: `Novo token de ${a.slug}`, secret: token, warning: "O token anterior já não vale. Este não será mostrado de novo." });
  ctx.reload();
}

async function revoke(ctx, a) {
  const ok = await confirmDialog({ title: "Revogar o agente?", body: `${a.slug} perde o token e todas as concessões. O histórico fica, mas não há como desfazer pela tela.`, confirmLabel: "Revogar agente", danger: true, typed: a.slug });
  if (!ok) return;
  try { const res = await api(`agents/${encodeURIComponent(a.slug)}`, { method: "DELETE" }); ctx.notify("ok", "Agente revogado", `${a.slug}: ${res.grants_revoked} concessão(ões) revogada(s)`); ctx.reload(); } catch (err) { ctx.notify("fail", "Não revogou", errorMessage(err)); }
}

const actionOptions = GRANT_ACTIONS.map((x) => ({ value: x, label: x }));

function createGrant(ctx, agents, slugs) {
  return runForm(ctx, {
    title: "Nova concessão", submitLabel: "Conceder", values: { scope: "projetos", actions: ["editar"] },
    fields: [
      { name: "agent", label: "Agente", type: "select", options: [{ value: "", label: "escolha..." }, ...agents.filter((a) => !a.revoked_at).map((a) => ({ value: a.slug, label: `${a.name || a.slug} (${a.slug})` }))] },
      { name: "scope", label: "Escopo", type: "select", options: [{ value: "projetos", label: "projetos" }, { value: "servidor", label: "servidor" }] },
      { name: "project", label: "Projeto (vazio = todos os projetos)", type: "select", options: [{ value: "", label: "todos os projetos" }, ...slugs.map((s) => ({ value: s, label: s }))], show: (v) => v.scope === "projetos" },
      { name: "actions", label: "Ações", type: "checkboxes", options: actionOptions, hint: "Sem 'criar', o agente só propõe tarefas." },
    ],
    validate: (v) => validateGrant(v),
    onSubmit: (v) => api("grants", { method: "POST", body: grantCreateBody(v) }),
  }, "Concessão criada", (g) => `${g.agent}: ${(g.actions || []).join(", ") || "sem ações"}`);
}

function editGrant(ctx, g) {
  return runForm(ctx, {
    title: `Editar concessão de ${g.agent}`, intro: `${g.scope}${g.project ? ` · ${g.project}` : ""}. O escopo e o projeto não mudam: revogue e crie outra.`, submitLabel: "Salvar",
    values: { actions: g.actions || [] },
    fields: [{ name: "actions", label: "Ações", type: "checkboxes", options: actionOptions }],
    validate: (v) => validateGrant(v, { editing: true }),
    onSubmit: (v) => api(`grants/${g.id}`, { method: "PATCH", body: grantPatchBody(v) }),
  }, "Concessão salva", g.agent);
}

async function revokeGrant(ctx, g) {
  const ok = await confirmDialog({ title: "Revogar a concessão?", body: `${g.agent} perde ${(g.actions || []).join(", ") || "as ações"} em ${g.scope}${g.project ? ` / ${g.project}` : ""}. O histórico fica.`, confirmLabel: "Revogar", danger: true, needsCheck: "Entendo." });
  if (!ok) return;
  try { await api(`grants/${g.id}`, { method: "DELETE" }); ctx.notify("ok", "Concessão revogada", g.agent); ctx.reload(); } catch (err) { ctx.notify("fail", "Não revogou", errorMessage(err)); }
}
