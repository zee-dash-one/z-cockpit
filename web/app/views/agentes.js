// Agentes: dashboard (cards per agent), tabs fila|execucoes|propostas|acessos and the agent page #/agentes/agente/<agente>.
// Each tab fetches only what it draws. The approval flow (428 + confirm_token -> confirmDialog -> resend) is unchanged, just moved to "fila".
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll, errorMessage } from "../lib/errors.js";
import { rawPost } from "../lib/raw.js";
import { panel, alertBox, blockError, empty, dataTable, meter, button, link, withBusy, confirmDialog, routeTabs } from "../lib/ui.js";
import { status, flowState, countBadge } from "../lib/status-ui.js";
import { agoText, dateTimeText, durationText, pctText, parseTs } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";
import { SECTIONS } from "../lib/sections.js";
import { filterList, searchBox, installSlashShortcut } from "../lib/smart-search.js";
import { rowLabel, compactLine, METRIC_WORD, WINDOW_WORD, officialUsageLine, renewalLine, codexPlanSlots, codexPlanStamp } from "../lib/quota-view.js";
import { assignInline, assignDialog, agentSlugs } from "../lib/assign-ui.js";
import { followJob, reportDialog, runTask } from "../lib/job-toast.js";
import { jobOfTask } from "../lib/project-flow.js";
import { isScheduled, jobState } from "../lib/job-progress.js";
import { loadExecutors } from "../lib/executors.js";
import { addAgent, configureAgent } from "../lib/executor-ui.js";
import { runGrantPanel } from "../lib/run-grant-view.js";
import { agentCards, buildAlerts, topQuota, runTerms, jobsOfAgent, isScreenAgent, runsUnattended, lastStatus, SCREEN_AGENTS, DISABLED, cycleRestartLabel } from "../lib/agents-view.js";
import { linkifyRefs, taskRefOf, taskLink } from "../lib/refs.js";
import { skillsView } from "../lib/skills-ui.js";
import { askAgent } from "../lib/ask-panel.js";

export const refresh = { intervalMs: REFRESH.fastMs };

const TAB_LABEL = { fila: "Fila", execucoes: "Execuções", propostas: "Propostas", acessos: "Acessos", skills: "Skills" };
const RUN_TONE = { failure: "fail", failed: "fail", running: "active" };
const thOf = (r) => (r.thresholds && r.thresholds.ok ? (r.thresholds.data.effective || {}).quota || null : null);
let runsQuery = "";

const tabOf = (route) => (route && route.section && SECTIONS.agentes.includes(route.section) ? route.section : null);
const agentOf = (route) => (route && route.section === "agente" && isScreenAgent(route.slug) ? route.slug : null);

const LOADERS = {
  dashboard: () => ({ overview: () => api("agents/overview"), runs: () => api("agents/runs?limit=50"), thresholds: () => api("settings/thresholds"), requested: () => api("jobs?state=requested"), agents: () => api("agents") }),
  fila: () => ({ jobs: () => api("jobs?limit=100"), templates: () => api("job-templates") }),
  execucoes: () => ({ runs: () => api("agents/runs?limit=50") }),
  propostas: () => ({ proposals: () => api("tasks?status=proposta") }),
  acessos: () => ({ agents: () => api("agents"), grants: () => api("grants") }),
  skills: () => ({ skills: () => api("skills") }),
};
const agentLoader = (agent) => ({ runs: () => api(`agents/runs?agent=${encodeURIComponent(agent)}&limit=50`), jobs: () => api("jobs?limit=100"), assigned: () => api(`tasks?assigned_to=${encodeURIComponent(agent)}`), agents: () => api("agents"), overview: () => api("agents/overview"), thresholds: () => api("settings/thresholds"),
  runGrant: () => (runsUnattended(agent) ? api(`agents/${encodeURIComponent(agent)}/run-grant`) : Promise.resolve(null)), session: () => api("auth/me", { redirectOn401: false }) });

export default {
  title: "Agentes",
  titleFor: (route) => (agentOf(route) ? `Agentes · ${agentOf(route)}` : tabOf(route) ? `Agentes · ${TAB_LABEL[tabOf(route)]}` : "Agentes"),

  async load(route) {
    const registry = await loadExecutors(api);   // first: a new agent's page only exists after this
    const agent = agentOf(route);
    const r = await loadAll(agent ? agentLoader(agent) : LOADERS[tabOf(route) || "dashboard"]());
    return { ...r, registry: { ok: true, data: registry } };
  },

  render(r, route, ctx) {
    const tab = tabOf(route);
    const agent = agentOf(route);
    const unknown = route && route.section === "agente" && !agent ? route.slug : null;
    let body;
    if (agent) body = agentPage(r, agent, ctx);
    else if (tab === "fila") body = [jobsTable(r.jobs, ctx, { title: "Fila de jobs", keep: "jobs-search" }), templatesPanel(r, ctx)];
    else if (tab === "execucoes") body = runsPanel(r.runs, { search: true });
    else if (tab === "propostas") body = proposalsPanel(r, ctx);
    else if (tab === "acessos") body = accessPanel(r);
    else if (tab === "skills") body = r.skills.ok ? skillsView(r.skills.data, { api, notify: ctx.notify, reload: ctx.reload, askAgent }) : blockError("Skills indisponíveis", r.skills.error);
    else body = dashboard(r, ctx);
    return h("div", { class: "app-screen" }, tabBar(agent ? null : tab), unknown ? alertBox("warn", "Agente não encontrado", `"${unknown}" não é um agente executável (${SCREEN_AGENTS.join(", ")}).`) : null,
      h("div", { class: "z-stack z-gap-3", role: "tabpanel", id: "agentes-painel", "data-tab": agent ? "agente" : tab || "dashboard" }, body));
  },
};

function tabBar(active) {
  const tabs = [{ id: null, label: "Dashboard" }, ...SECTIONS.agentes.map((id) => ({ id, label: TAB_LABEL[id] }))];
  return routeTabs({ label: "Abas de Agentes", active, panelId: "agentes-painel",
    tabs: tabs.map((t) => ({ id: t.id, label: t.label, href: t.id ? `#/agentes/${t.id}` : "#/agentes" })) });
}

// ---- dashboard
function statCard({ label, value, sub, href, tone = "neutral", id }) {
  return h("a", { class: "app-stat", href, "data-tone": tone, "data-card": id }, h("span", { class: "app-stat__label" }, label), h("strong", { class: "app-stat__value" }, value), h("span", { class: "app-stat__sub app-break" }, sub || "\u00a0"));
}

function dashboard(r, ctx) {
  if (!r.overview.ok) return blockError("Visão geral indisponível", r.overview.error);
  const o = r.overview.data;
  const th = thOf(r);
  const q = o.queue || {};
  const runs = r.runs.ok ? r.runs.data.runs || [] : [];
  const top = topQuota(o);
  const requested = r.requested.ok ? r.requested.data.jobs || [] : [];
  const alerts = buildAlerts({ jobs: requested, runs, overview: o, th });
  const router = o["9router"];
  return [
    h("div", { class: "app-stats" },
      statCard({ id: "failures", label: "Falhas em 24 h", value: String(o.failures_24h ?? 0), href: "#/agentes/execucoes", tone: o.failures_24h > 0 ? "fail" : "neutral" }),
      statCard({ id: "requested", label: "Aguardando aprovação", value: String(q.requested ?? 0), href: "#/agentes/fila", tone: q.requested > 0 ? "warn" : "neutral" }),
      statCard({ id: "running", label: "Rodando", value: String(q.running ?? 0), href: "#/agentes/fila" }),
      statCard({ id: "quota", label: "Quota local mais alta", value: top ? pctText(top.pct) : "sem dado", sub: top ? `${top.agent} · ${rowLabel(top.row)}` : "", href: "#/infra/quotas" })),
    h("p", { class: "app-sub" }, status({ kind: o["9router"] === "ok" || o["9router"] === "up" ? "ok" : router ? "warn" : "unknown", at: o.sampled_at, live: true, label: "", words: `9router: ${router || "sem dado"}` })),
    alerts.length ? panel({ title: "Em alerta", meta: countBadge(alerts.length, alerts.some((a) => a.tone === "fail") ? "fail" : "warn") },
      h("ul", { class: "app-items", "data-alerts": true }, alerts.map((a) => h("li", null,
        h("div", { class: "app-row" }, status({ kind: a.tone, showAge: false }), link(a.href, a.label, { class: "app-link" }), h("span", { class: "app-sub app-grow" }, a.reason)))))) : null,
    registryOf(r) ? h("div", { class: "app-row" }, h("span", { class: "app-grow" }), button("Adicionar agente", { onclick: () => addAgent({ api, ...ctx }, registryOf(r).types) })) : null,
    h("div", { class: "app-grid-cards" }, agentCards({ runs, overview: o, th }).map((c) => agentCard(c, ctx, r))),
    !r.runs.ok ? blockError("Execuções indisponíveis", r.runs.error) : null,
  ];
}

const STATE_ALERT = { warn: "Alerta", fail: "Perigo" };
const STATE_GLYPH = { warn: "△", fail: "×" };

/** Card meter in two clean lines: window name left, percentage (large) over the amount (small) on the right. The state word only in alert/danger. */
function cardMeter(row, state) {
  const l = compactLine(row);
  const el = meter({ label: rowLabel(row), pct: typeof row.pct === "number" ? row.pct : null, state, text: `${l.pct} · ${l.amount}`, segments: 30 });
  const head = el.firstChild;
  const alert = STATE_ALERT[state];
  head.replaceChildren(
    h("span", { class: "app-mhead__name" }, h("strong", null, METRIC_WORD[row.metric] || row.metric), h("span", { class: "app-mhead__amount" }, WINDOW_WORD[row.window] || row.window)),
    h("span", { class: "app-mhead__val" },
      h("strong", { class: "app-mhead__pct" }, alert ? h("span", { "aria-hidden": "true" }, `${STATE_GLYPH[state]} `) : null, l.pct),
      alert ? h("span", { class: "app-mhead__word" }, alert) : null,
      h("span", { class: "app-mhead__amount" }, l.amount.replace("/", " / "))));
  const cycle = cycleRestartLabel(row, row.reset_at ? dateTimeText(row.reset_at) : "");
  return cycle ? h("div", null, el, h("span", { class: "app-sub", "data-cycle-restart": "monthly" }, cycle)) : el;
}

/** Cards of agents with no ceiling (OpenCode): numbers only, no meter. The free-limit hits count gets a warning glyph when > 0. */
function numbersBlock(n) {
  return h("div", { class: "z-stack z-gap-1", "data-numbers": true },
    n.items.map((x) => h("div", { class: "app-mrow" }, h("span", null, x.label), h("strong", { class: "app-num" }, new Intl.NumberFormat("pt-BR").format(x.value)))),
    n.freeHits > 0
      ? h("div", { class: "app-mrow app-mrow--warn" }, h("span", null, h("span", { "aria-hidden": "true" }, "△ "), "Limite grátis atingido hoje"), h("strong", { class: "app-num" }, `${n.freeHits} ${n.freeHits === 1 ? "vez" : "vezes"}`))
      : null,
    h("span", { class: "app-sub" }, "Sem teto de uso."));
}

const codexPaid = (r) => !!(r.overview && r.overview.ok && r.overview.data && r.overview.data.codex_paid);
const registryOf = (r) => (r.registry && r.registry.ok ? r.registry.data : null);

function accountPanel(r, now = Date.now()) {
  const plan = r.overview?.data?.codex_plan || null;
  const slots = codexPlanSlots(plan, now);
  const stamp = plan ? codexPlanStamp(plan) : null;
  const missing = slots.every((s) => s.pct === null);
  const degraded = slots.some((s) => s.state && s.state !== "ok");
  return h("div", { class: "z-stack z-gap-2", "data-official": "codex" },
    h("strong", null, missing ? "Cota oficial · indisponível" : degraded ? "Cota oficial · leitura desatualizada" : "Cota oficial"),
    stamp ? h("span", { class: "app-sub" }, `Última atualização ${agoText(stamp, now)}`) : null,
    slots.map((slot) => h("div", null,
      meter({ label: slot.label, pct: slot.pct, text: officialUsageLine({ pct: slot.pct }) }),
      slot.resets_at ? h("div", { class: "app-sub" }, renewalLine(slot.resets_at, now)) : null,
      slot.notice ? h("div", { class: "app-sub" }, slot.notice) : null)));
}

function claudeOfficialStamp(meters) {
  const stamps = meters.map((m) => m.row && m.row.ts).filter(Boolean);
  if (!stamps.length) return null;
  return stamps.reduce((best, ts) => (parseTs(ts) > parseTs(best) ? ts : best));
}

/** Official Claude / Anthropic bars: used, available, renewal, countdown and last reading. */
function claudeAccountPanel(c, now = Date.now()) {
  const meters = c.meters || [];
  const missing = meters.every((m) => !m.row);
  const unavailable = meters.some((m) => m.row && m.row.available === false);
  const stamp = claudeOfficialStamp(meters);
  return h("div", { class: "z-stack z-gap-2", "data-official": "claude" },
    h("strong", null, missing ? "Cota oficial · indisponível" : unavailable ? "Cota oficial · leitura desatualizada" : "Cota oficial"),
    stamp ? h("span", { class: "app-sub" }, `Última atualização ${agoText(stamp)}`) : null,
    meters.map(({ row, label, state }) => {
      if (!row) {
        return h("div", null, meter({ label, pct: null, text: "Sem medição" }));
      }
      const usage = officialUsageLine(row);
      return h("div", null,
        meter({ label, pct: row.pct, state, text: usage }),
        h("div", { class: "app-sub" }, renewalLine(row.reset_at, now)),
        row.available === false ? h("div", { class: "app-sub" }, "Leitura oficial indisponível; última coleta válida preservada.") : null);
    }));
}

function agentCard(c, ctx, r) {
  const registry = registryOf(r);
  const executor = registry && registry.executors.find((x) => x.slug === c.agent);
  return h("section", { class: "z-panel app-agent-card", "data-agent": c.agent },
    h("div", { class: "z-panel__head" }, h("h2", { class: "z-panel__title" }, link(c.href, c.name, { class: "app-link" })), h("span", { class: "z-panel__meta" }, c.provider)),
    c.off ? status({ kind: "unknown", showAge: false, words: "desligado" }) : c.last ? status({ kind: c.last.kind, at: c.last.at }) : status({ kind: "unknown", showAge: false, words: "sem execução" }),
    c.setup ? h("span", { class: "app-sub app-break" }, c.setup) : null,
    c.agent === "codex" ? accountPanel(r) : null,
    c.agent === "claude" ? claudeAccountPanel(c) : null,
    c.agent === "codex" && c.meters.length ? h("strong", null, "Controle local") : null,
    c.agent === "claude" ? h("span", { class: "app-sub" }, link(`#/infra/quotas/${c.agent}`, "Métricas locais e demais janelas", { class: "app-link" })) :
    c.meters.length ? c.meters.map(({ row, state }) => cardMeter(row, state)) : c.numbers ? numbersBlock(c.numbers) : c.agent === "codex" && codexPaid(r) ? null : h("span", { class: "app-sub" }, "Sem medição de quota."),
    h("div", { "data-slot": "assign", class: "app-actions" },
      c.off ? null : button("Atribuir tarefa", { onclick: () => assignDialog(ctx, { agent: c.agent, agents: r.agents && r.agents.ok ? r.agents.data.agents : [] }) }),
      executor ? button("Configurar", { onclick: () => configureAgent({ api, ...ctx }, executor, registry.types) }) : null));
}

// ---- agent page
function agentPage(r, agent, ctx) {
  const runs = r.runs.ok ? r.runs.data.runs || [] : [];
  const last = lastStatus(runs, agent);
  return [
    h("div", { class: "app-row" }, link("#/agentes", "Voltar para os agentes", { class: "app-link" }), h("span", { class: "app-grow" }), link(`#/infra/quotas/${agent}`, "Ver quota", { class: "app-link" })),
    h("div", { class: "app-row" }, h("h2", null, agent), last ? status({ kind: last.kind, at: last.at }) : status({ kind: "unknown", showAge: false, words: "sem execução" })),
    agent === "codex" ? accountPanel(r) : null,
    agent === "claude" && r.overview && r.overview.ok ? claudeAccountPanel(agentCards({ runs: [], overview: r.overview.data, th: thOf(r) }).find((x) => x.agent === "claude") || { meters: [] }) : null,
    limitsPanel(r, agent),
    runsUnattended(agent) ? runGrantPanel(r.runGrant, agent, r.session, ctx)
      : panel({ title: "Permissões" }, h("p", { class: "app-sub" }, "Só executa quando você pede: não entra em rotina nem em permissão automática.")),
    runsPanel(r.runs, { title: `Execuções de ${agent}`, search: false }),
    r.jobs.ok ? jobsTable({ ok: true, data: { jobs: jobsOfAgent(r.jobs.data.jobs, agent) } }, ctx, { title: `Jobs de ${agent}`, keep: "agent-jobs" }) : panel({ title: "Jobs" }, blockError("Jobs indisponíveis", r.jobs.error)),
    h("section", { class: "z-panel" }, h("div", { class: "z-panel__head" }, h("h2", { class: "z-panel__title" }, "Tarefas atribuídas")), h("div", { "data-slot": "assigned" }, assignedList(r, agent, ctx))),
  ];
}

/** The agent's main limits, measured (same rows and thresholds as the Quotas screen); no row, no number. */
function limitsPanel(r, agent) {
  if (!r.overview || !r.overview.ok) return panel({ title: "Limites" }, blockError("Quotas indisponíveis", r.overview && r.overview.error));
  const c = agentCards({ runs: [], overview: r.overview.data, th: thOf(r) }).find((x) => x.agent === agent);
  if (agent === "codex" && codexPaid(r) && !(c && (c.meters.length || c.numbers))) return null;   // paid plan: the account windows above are the limits
  if (agent === "claude") {
    return panel({ title: "Métricas locais" },
      h("p", { class: "app-sub" }, "Tokens e requisições locais ficam fora da cota oficial."),
      h("p", { class: "app-sub" }, link(`#/infra/quotas/${agent}`, "Ver todas as janelas", { class: "app-link" })));
  }
  return panel({ title: agent === "codex" ? "Limites do controlador local" : "Limites" },
    c && c.meters.length ? c.meters.map(({ row, state }) => cardMeter(row, state)) : c && c.numbers ? numbersBlock(c.numbers) : h("p", { class: "app-sub" }, "Sem medição de quota para este agente."),
    h("p", { class: "app-sub" }, link(`#/infra/quotas/${agent}`, "Ver todas as janelas", { class: "app-link" })));
}

function assignedList(r, agent, ctx) {
  if (!r.assigned || !r.assigned.ok) return blockError("Tarefas indisponíveis", r.assigned && r.assigned.error);
  const tasks = (r.assigned.data.tasks || []).filter((t) => ["proposta", "aberta", "em_andamento"].includes(t.status));
  if (!tasks.length) return empty(`Nenhuma tarefa aberta atribuída a ${agent}.`);
  const slugs = agentSlugs(r.agents && r.agents.ok ? r.agents.data.agents : []);
  return h("ul", { class: "app-items" }, tasks.map((t) => h("li", null, h("div", { class: "app-row" },
    taskLink(taskRefOf(t)), h("span", { class: "app-break app-grow" }, t.title), assignInline(ctx, t, slugs)))));
}

// ---- jobs
/** A failed run that is still the last one of its task can be run again from the queue. */
const canRunAgain = (j, jobs) => j.kind === "run_agent" && j.state === "failed" && !!(j.payload && j.payload.task_id) && jobOfTask(jobs, j.payload.task_id).id === j.id;

function runAgain(job, ctx, btn) {
  return withBusy(btn, async () => {
    try {
      const next = await runTask(api, job.payload.task_id, { agent: job.payload.agent, tier: job.payload.tier || "light" });
      followJob({ ...next, payload: next.payload || job.payload }, { label: next.summary || job.summary });
      ctx.reload();
    } catch (err) {
      ctx.notify("fail", "Não deu certo", errorMessage(err));
    }
  });
}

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
      if (!(kind === "approve" && job.kind === "run_agent" && followJob(job))) ctx.notify("ok", kind === "approve" ? "Job aprovado" : "Job rejeitado", `#${job.id} ${job.summary || job.kind}`);
      ctx.reload();
    } catch (err) {
      ctx.notify("fail", "Não deu certo", errorMessage(err));
    }
  });
}

function jobsTable(res, ctx, { title, keep }) {
  if (!res.ok) return panel({ title }, blockError("Jobs indisponíveis", res.error));
  const jobs = res.data.jobs || [];
  return dataTable({
    title, label: title, searchLabel: "Buscar job", keep, rows: jobs, pageSize: 10,
    columns: [
      { label: "#", num: true, value: (j) => j.id, cell: (j) => j.id },
      { label: "Tipo", value: (j) => j.kind, cell: (j) => j.kind },
      { label: "Resumo", value: (j) => j.summary || "", cell: (j) => h("span", { class: "app-clamp" }, ...(j.summary ? linkifyRefs(j.summary) : ["(sem resumo)"])) },
      { label: "Estado", value: (j) => jobState(j).label, cell: (j) => {
        const { label, tone } = jobState(j);
        return h("div", { class: "app-stack-tight" }, flowState(label, tone),
          j.wait_reason ? h("span", { class: "app-sub app-break", "data-reason": "" }, ...linkifyRefs(j.wait_reason)) : null,
          j.error ? h("span", { class: "app-sub" }, j.error) : null);
      } },
      { label: "Pedido", value: (j) => j.requested_at || "", cell: (j) => h("span", { class: "app-sub" }, `${j.requested_by || "?"} · ${agoText(j.requested_at)}`) },
      { label: "Ações", sort: false, cell: (j) => (j.state === "requested" ? h("div", { class: "app-actions" },
        button("Aprovar", { kind: "primary", onclick: (e) => jobAction("approve", j, ctx, e.currentTarget) }),
        button("Rejeitar", { onclick: (e) => jobAction("reject", j, ctx, e.currentTarget) }))
        : isScheduled(j) ? button("Cancelar agendamento", { onclick: (e) => jobAction("reject", j, ctx, e.currentTarget) })
        : h("div", { class: "app-actions" },
          j.kind === "run_agent" && j.report ? button("Ver relatório", { onclick: () => reportDialog(j, {}, api) }) : null,
          canRunAgain(j, jobs) ? button("Verificar entrega e retomar", { onclick: (e) => runAgain(j, ctx, e.currentTarget) }) : null)) },
    ],
  });
}

function templatesPanel(r, ctx) {
  if (!r.templates.ok) return panel({ title: "Criar job de modelo" }, blockError("Modelos indisponíveis", r.templates.error));
  const list = r.templates.data.templates || [];
  const ask = (t, btn) => withBusy(btn, async () => {
    try {
      const job = await api("jobs/from-template", { method: "POST", body: { template_id: t.id } });
      ctx.notify("ok", "Pedido criado", `Job #${job.id} aguarda aprovação.`);
      ctx.reload();
    } catch (err) { ctx.notify("fail", "Não criou o pedido", errorMessage(err)); }
  });
  return panel({ title: "Criar job de modelo", meta: "o servidor define o conteúdo" },
    list.length ? h("ul", { class: "app-items" }, list.map((t) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, t.title), h("span", { class: "app-sub" }, t.kind), t.needs_double_confirm ? flowState("confirmação dupla", "warn") : null,
        button("Pedir", { disabled: !t.available, onclick: (e) => ask(t, e.currentTarget) })),
      t.available ? null : h("span", { class: "app-sub" }, t.unavailable_reason || "indisponível")))) : empty("Sem modelos."));
}

function proposalsPanel(r, ctx) {
  if (!r.proposals.ok) return panel({ title: "Tarefas propostas" }, blockError("Propostas indisponíveis", r.proposals.error));
  const tasks = r.proposals.data.tasks || [];
  const decide = (t, kind, btn) => withBusy(btn, async () => {
    try {
      if (kind === "approve_run") {
        await api(`tasks/${t.id}/approve`, { method: "POST" });
        const targetAgent = [t.assigned_to, t.proposed_by].find((a) => a && isScreenAgent(a) && !DISABLED.has(a));
        if (targetAgent) {
          const job = await runTask(api, t.id, { agent: targetAgent, tier: "padrao" });
          followJob(job, { taskId: t.id, agent: targetAgent });
        }
        ctx.notify("ok", "Aprovada e despachada", `${t.code} ${t.title}`);
      } else if (kind === "approve") {
        await api(`tasks/${t.id}/approve`, { method: "POST" });
        ctx.notify("ok", "Tarefa aprovada", `${t.code} ${t.title}`);
      } else {
        await api(`tasks/${t.id}`, { method: "PATCH", body: { status: "descartada" } });
        ctx.notify("ok", "Tarefa descartada", `${t.code} ${t.title}`);
      }
      ctx.reload();
    } catch (err) { ctx.notify("fail", "Não deu certo", errorMessage(err)); }
  });
  return panel({ title: "Tarefas propostas", meta: countBadge(tasks.length) },
    tasks.length ? h("ul", { class: "app-items" }, tasks.map((t) => {
      const canAuto = [t.assigned_to, t.proposed_by].some((a) => a && isScreenAgent(a) && !DISABLED.has(a));
      return h("li", null,
        h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, `${t.project ? `${t.project}#` : ""}${t.code} · ${t.title}`),
          canAuto && t.kind !== "complexa" ? button("Aprovar e executar", { kind: "primary", onclick: (e) => decide(t, "approve_run", e.currentTarget) }) : null,
          button("Aprovar", { kind: canAuto ? "" : "primary", onclick: (e) => decide(t, "approve", e.currentTarget) }),
          button("Rejeitar", { onclick: (e) => decide(t, "reject", e.currentTarget) })),
        h("span", { class: "app-sub" }, `${t.project || "servidor"} · proposta de ${t.proposed_by || "?"}${t.origin ? ` (${t.origin})` : ""} ${agoText(t.created_at)}`));
    })) : empty("Nenhuma tarefa esperando aprovação."));
}

// ---- runs (smart search: agent with aliases, state, project)
function runsPanel(res, { title = "Execuções recentes", search }) {
  if (!res.ok) return panel({ title }, blockError("Execuções indisponíveis", res.error));
  const runs = res.data.runs || [];
  const rows = runs.map((x) => ({ x, tr: h("tr", null,
    h("td", null, x.agent),
    h("td", null, flowState(x.status, RUN_TONE[x.status])),
    h("td", null, h("span", { class: "app-clamp" }, ...linkifyRefs(x.task || ""))),
    h("td", null, dateTimeText(x.started_at)),
    h("td", null, durationText(x.started_at, x.ended_at) || (x.status === "running" ? "em curso" : "sem dado")),
    h("td", null, x.error ? h("span", { class: "app-clamp" }, x.error) : "")) }));
  const none = h("p", { class: "app-sub", hidden: true }, "Nada encontrado.");
  const apply = (q) => {
    runsQuery = q;
    const keep = new Set(filterList(runs, q, runTerms));
    for (const row of rows) row.tr.hidden = !keep.has(row.x);
    none.hidden = !rows.length || rows.some((row) => !row.tr.hidden);
  };
  const box = search ? searchBox({ id: "runs-search", value: runsQuery, placeholder: "Buscar execução (agente, estado, projeto)", onInput: apply }) : null;
  if (box) { box.setAttribute("aria-label", "Buscar execução"); installSlashShortcut(() => box); }
  if (search && runsQuery) apply(runsQuery);
  const head = ["Agente", "Estado", "Tarefa", "Início", "Duração", "Erro"];
  return panel({ title, meta: countBadge(runs.length, "neutral") }, box,
    runs.length ? h("div", { class: "z-table__scroll", role: "region", "aria-label": title, tabindex: "0" },
      h("table", { class: "z-table" }, h("thead", null, h("tr", null, head.map((c) => h("th", { scope: "col" }, c)))), h("tbody", null, rows.map((row) => row.tr)))) : empty("Nenhuma execução registrada."), none);
}

// ---- access (read only, text)
function accessPanel(r) {
  const agents = r.agents.ok ? r.agents.data.agents || [] : null;
  const grants = r.grants.ok ? r.grants.data.grants || [] : null;
  return [
    h("p", null, link("#/acessos", "Gerir em Acessos", { class: "app-link" })),
    !agents ? blockError("Agentes indisponíveis", r.agents.error) : panel({ title: "Agentes cadastrados", meta: `${agents.length} · somente leitura` },
      agents.length ? h("ul", { class: "app-items" }, agents.map((a) => h("li", null,
        h("div", { class: "app-row" }, h("strong", null, a.name || a.slug), h("span", { class: "app-sub" }, a.slug), a.revoked_at ? flowState("revogado", "fail") : h("span", { class: "app-sub" }, "ativo")),
        h("span", { class: "app-sub" }, `${(a.grants || []).length} concessão(ões) · criado ${agoText(a.created_at)}`)))) : empty("Nenhum agente cadastrado.")),
    !grants ? blockError("Concessões indisponíveis", r.grants.error) : panel({ title: "Concessões", meta: `${grants.length} · somente leitura` },
      grants.length ? h("ul", { class: "app-items" }, grants.map((g) => h("li", null,
        h("div", { class: "app-row" }, h("strong", null, g.agent), h("span", { class: "app-sub" }, `${g.scope} · ${g.project || (g.scope === "servidor" ? "servidor" : "todos os projetos")}`)),
        h("span", { class: "app-sub" }, `${(g.actions || []).join(", ") || "sem ações"} · dada por ${g.granted_by || "?"} ${agoText(g.granted_at)}`)))) : empty("Nenhuma concessão ativa.")),
  ];
}
