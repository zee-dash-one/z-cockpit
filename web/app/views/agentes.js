// Agentes: runs, 24h failures, quota per agent, job queue with approvals, templates, agents and grants (read only).
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll, errorMessage } from "../lib/errors.js";
import { rawPost } from "../lib/raw.js";
import { panel, chip, ageBadge, blockError, empty, dataTable, meter, button, withBusy, confirmDialog } from "../lib/ui.js";
import { agoText, dateTimeText, durationText, compactNumber, pctText, stateFromThresholds } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.fastMs };

const JOB_TONE = { requested: "warn", approved: "info", running: "active", done: "ok", failed: "fail", rejected: "neutral", expired: "neutral" };
const RUN_TONE = { success: "ok", failure: "fail", failed: "fail", running: "active", queued: "info", fila: "info" };
const UNLIMITED = 999_999_999;

export default {
  title: "Agentes",

  load() {
    return loadAll({
      overview: () => api("agents/overview"),
      runs: () => api("agents/runs?limit=50"),
      jobs: () => api("jobs?limit=100"),
      templates: () => api("job-templates"),
      agents: () => api("agents"),
      grants: () => api("grants"),
      thresholds: () => api("settings/thresholds"),
      proposals: () => api("tasks?status=proposta"),
    });
  },

  render(r, route, ctx) {
    return h("div", { class: "app-screen" },
      summaryRow(r),
      h("div", { class: "app-cols app-cols--wide" }, proposalsPanel(r, ctx), templatesPanel(r, ctx)),
      quotaPanel(r),
      jobsTable(r, ctx),
      runsTable(r),
      h("div", { class: "app-cols app-cols--wide" }, agentsPanel(r), grantsPanel(r)));
  },
};

function summaryRow(r) {
  if (!r.overview.ok) return blockError("Visão geral indisponível", r.overview.error);
  const o = r.overview.data;
  const q = o.queue || {};
  return h("div", { class: "app-head" },
    chip(o.failures_24h > 0 ? "fail" : "ok", `${o.failures_24h} falha${o.failures_24h === 1 ? "" : "s"} em 24 h`, { small: false }),
    chip(q.requested > 0 ? "warn" : "neutral", `${q.requested ?? 0} aguardando aprovação`, { small: false }),
    chip("neutral", `${q.approved ?? 0} aprovados`, { small: false }), chip(q.running > 0 ? "active" : "neutral", `${q.running ?? 0} rodando`, { small: false }),
    chip("neutral", `9router: ${o["9router"] || "sem dado"}`, { small: false }),
    h("span", { class: "app-grow" }), ageBadge({ at: o.sampled_at, live: true }));
}

// ---- quota: one card per agent; ruler from /api/settings/thresholds, never fixed here
function quotaPanel(r) {
  if (!r.overview.ok) return null;
  const th = r.thresholds.ok ? (r.thresholds.data.effective || {}).quota : null;
  const byAgent = new Map();
  for (const q of r.overview.data.quota || []) {
    const [agent, metric] = String(q.provider).split(":");
    if (!byAgent.has(agent)) byAgent.set(agent, []);
    byAgent.get(agent).push({ ...q, metric: metric || "uso" });
  }
  const names = r.agents.ok ? Object.fromEntries((r.agents.data.agents || []).map((a) => [a.slug, a.name])) : {};
  const cards = [...byAgent.entries()].sort().map(([agent, list]) => panel({ title: names[agent] || agent, meta: agent },
    ...list.map((q) => {
      const unlimited = q.lim >= UNLIMITED;
      const pct = unlimited || !q.lim ? null : (q.used / q.lim) * 100;
      const label = `${q.metric === "tokens" ? "Tokens" : q.metric === "requests" ? "Requisições" : q.metric} (${q.window})`;
      const text = unlimited ? `${compactNumber(q.used)} · sem limite definido` : `${compactNumber(q.used)} de ${compactNumber(q.lim)} · ${pctText(pct)}`;
      return meter({ label, pct, state: stateFromThresholds(pct, th), text, segments: 30 });
    }),
    h("span", { class: "app-sub" }, `medido ${agoText((list[0] || {}).ts)}`)));
  const rule = th ? `faixas: aviso ${th.warn_pct}%, perigo ${th.danger_pct}%${th.enabled === false ? " (desligado)" : ""}` : "faixas indisponíveis: sem cor";
  return h("div", { class: "z-stack z-gap-3" }, h("div", { class: "app-head" }, h("h2", null, "Cota por agente"), h("span", { class: "app-sub" }, rule)),
    cards.length ? h("div", { class: "app-cols" }, cards) : empty("Sem medição de cota."));
}

// ---- jobs
function jobAction(kind, job, ctx, btn) {
  return withBusy(btn, async () => {
    try {
      let res = await rawPost(`jobs/${job.id}/${kind}`, kind === "approve" ? {} : undefined);
      if (res.status === 428 && res.data && res.data.confirm_token) {
        const target = (job.payload && (job.payload.target || job.payload.agent)) || "";
        const ok = await confirmDialog({
          title: `Confirmar ${job.kind === "deploy" ? "deploy" : "reinício de serviço"}`,
          body: `Job #${job.id}: ${job.summary || job.kind}${target ? ` (alvo: ${target})` : ""}. Esta ação roda no servidor de verdade. O token vale uma vez e por 5 minutos.`,
          confirmLabel: "Confirmar e executar", danger: true, needsCheck: "Entendo que isto executa no servidor.",
        });
        if (!ok) { ctx.notify("info", "Cancelado", `Job #${job.id} continua aguardando.`); return; }
        res = await rawPost(`jobs/${job.id}/approve`, { confirm_token: res.data.confirm_token });
      }
      if (!res.ok) throw res.error;
      ctx.notify("ok", kind === "approve" ? "Job aprovado" : "Job rejeitado", `#${job.id} ${job.summary || job.kind}`);
      ctx.reload();
    } catch (err) {
      ctx.notify("fail", "Não deu certo", errorMessage(err));
    }
  });
}

function jobsTable(r, ctx) {
  if (!r.jobs.ok) return panel({ title: "Fila de jobs" }, blockError("Jobs indisponíveis", r.jobs.error));
  const jobs = r.jobs.data.jobs || [];
  const table = dataTable({
    title: "Fila de jobs", label: "Fila de jobs", searchLabel: "Buscar job", keep: "jobs-search", rows: jobs, pageSize: 10,
    columns: [
      { label: "#", num: true, value: (j) => j.id, cell: (j) => j.id },
      { label: "Tipo", value: (j) => j.kind, cell: (j) => chip("info", j.kind) },
      { label: "Resumo", value: (j) => j.summary || "", cell: (j) => h("span", { class: "app-clamp" }, j.summary || "(sem resumo)") },
      { label: "Estado", value: (j) => j.state, cell: (j) => h("div", { class: "app-stack-tight" }, chip(JOB_TONE[j.state] || "neutral", j.state), j.error ? h("span", { class: "app-sub" }, j.error) : null) },
      { label: "Pedido", value: (j) => j.requested_at || "", cell: (j) => h("span", { class: "app-sub" }, `${j.requested_by || "?"} · ${agoText(j.requested_at)}`) },
      { label: "Ações", sort: false, cell: (j) => (j.state === "requested" ? h("div", { class: "app-actions" },
        button("Aprovar", { kind: "primary", onclick: (e) => jobAction("approve", j, ctx, e.currentTarget) }),
        button("Rejeitar", { onclick: (e) => jobAction("reject", j, ctx, e.currentTarget) })) : "") },
    ],
  });
  return table;
}

function templatesPanel(r, ctx) {
  if (!r.templates.ok) return panel({ title: "Pedir a partir de modelo" }, blockError("Modelos indisponíveis", r.templates.error));
  const list = r.templates.data.templates || [];
  const ask = (t, btn) => withBusy(btn, async () => {
    try {
      const job = await api("jobs/from-template", { method: "POST", body: { template_id: t.id } });
      ctx.notify("ok", "Pedido criado", `Job #${job.id} aguarda aprovação.`);
      ctx.reload();
    } catch (err) { ctx.notify("fail", "Não criou o pedido", errorMessage(err)); }
  });
  return panel({ title: "Pedir a partir de modelo", meta: "o servidor define o conteúdo" },
    list.length ? h("ul", { class: "app-items" }, list.map((t) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, t.title), chip("info", t.kind), t.needs_double_confirm ? chip("warn", "confirmação dupla") : null,
        button("Pedir", { disabled: !t.available, onclick: (e) => ask(t, e.currentTarget) })),
      t.available ? null : h("span", { class: "app-sub" }, t.unavailable_reason || "indisponível")))) : empty("Sem modelos."));
}

function proposalsPanel(r, ctx) {
  if (!r.proposals.ok) return panel({ title: "Tarefas propostas" }, blockError("Propostas indisponíveis", r.proposals.error));
  const tasks = r.proposals.data.tasks || [];
  const decide = (t, kind, btn) => withBusy(btn, async () => {
    try {
      if (kind === "approve") await api(`tasks/${t.id}/approve`, { method: "POST" });
      else await api(`tasks/${t.id}`, { method: "PATCH", body: { status: "descartada" } });
      ctx.notify("ok", kind === "approve" ? "Tarefa aprovada" : "Tarefa descartada", `${t.code} ${t.title}`);
      ctx.reload();
    } catch (err) { ctx.notify("fail", "Não deu certo", errorMessage(err)); }
  });
  return panel({ title: "Tarefas propostas", meta: tasks.length ? chip("warn", String(tasks.length)) : null },
    tasks.length ? h("ul", { class: "app-items" }, tasks.map((t) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, `${t.code} · ${t.title}`),
        button("Aprovar", { kind: "primary", onclick: (e) => decide(t, "approve", e.currentTarget) }), button("Rejeitar", { onclick: (e) => decide(t, "reject", e.currentTarget) })),
      h("span", { class: "app-sub" }, `${t.project || "servidor"} · proposta de ${t.proposed_by || "?"} ${agoText(t.created_at)}`)))) : empty("Nenhuma tarefa esperando aprovação."));
}

// ---- runs
function runsTable(r) {
  if (!r.runs.ok) return panel({ title: "Execuções recentes" }, blockError("Execuções indisponíveis", r.runs.error));
  const runs = r.runs.data.runs || [];
  return dataTable({
    title: "Execuções recentes", label: "Execuções recentes", searchLabel: "Buscar execução", keep: "runs-search", rows: runs, pageSize: 10,
    emptyText: "Nenhuma execução registrada.",
    columns: [
      { label: "Agente", value: (x) => x.agent, cell: (x) => x.agent },
      { label: "Estado", value: (x) => x.status, cell: (x) => chip(RUN_TONE[x.status] || "neutral", x.status) },
      { label: "Tarefa", value: (x) => x.task || "", cell: (x) => h("span", { class: "app-clamp" }, x.task || "") },
      { label: "Início", value: (x) => x.started_at || "", cell: (x) => dateTimeText(x.started_at) },
      { label: "Duração", value: (x) => x.ended_at || "", cell: (x) => durationText(x.started_at, x.ended_at) || (x.status === "running" ? "em curso" : "sem dado") },
      { label: "Erro", sort: false, cell: (x) => (x.error ? h("span", { class: "app-clamp" }, x.error) : "") },
    ],
  });
}

// ---- agents and grants (read only)
function agentsPanel(r) {
  if (!r.agents.ok) return panel({ title: "Agentes cadastrados" }, blockError("Agentes indisponíveis", r.agents.error));
  const agents = r.agents.data.agents || [];
  return panel({ title: "Agentes cadastrados", meta: `${agents.length} · somente leitura` },
    agents.length ? h("ul", { class: "app-items" }, agents.map((a) => h("li", null,
      h("div", { class: "app-row" }, h("strong", null, a.name || a.slug), chip("neutral", a.slug), a.revoked_at ? chip("fail", "revogado") : chip("ok", "ativo")),
      h("span", { class: "app-sub" }, `${(a.grants || []).length} concessão(ões) · criado ${agoText(a.created_at)}`)))) : empty("Nenhum agente cadastrado."));
}

function grantsPanel(r) {
  if (!r.grants.ok) return panel({ title: "Concessões" }, blockError("Concessões indisponíveis", r.grants.error));
  const grants = r.grants.data.grants || [];
  return panel({ title: "Concessões", meta: `${grants.length} · somente leitura` },
    grants.length ? h("ul", { class: "app-items" }, grants.map((g) => h("li", null,
      h("div", { class: "app-row" }, h("strong", null, g.agent), chip("info", g.scope), g.project ? chip("neutral", g.project) : chip("neutral", g.scope === "servidor" ? "servidor" : "todos os projetos")),
      h("span", { class: "app-sub" }, `${(g.actions || []).join(", ") || "sem ações"} · dada por ${g.granted_by || "?"} ${agoText(g.granted_at)}`)))) : empty("Nenhuma concessão ativa."));
}

