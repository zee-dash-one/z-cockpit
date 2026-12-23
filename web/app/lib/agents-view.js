// Pure model of the Agentes screen: executable agents, cards, last status per agent, alerts and run search terms. No DOM here.
import { groupQuotas } from "./pulse.js";
import { topMeters, classify, noCeiling, groupState, allRows, isFreeHits, accountQuotas } from "./quota-view.js";
import { AGENT_ALIASES, AGENT_PROVIDER, STATE_TERMS } from "./smart-search.js";
import { parseTs } from "./format.js";

// The lists below start EMPTY and are filled, in place, by lib/executors.js from the registry (GET api/executors): the server
// is the only place that knows which agents exist (.docs/fonte-unica.md). Nothing here spells an agent name.
/** Agents that can run unattended (routine, automatic permission), in display order. */
export const EXEC_AGENTS = [];
export const isExecAgent = (slug) => EXEC_AGENTS.includes(slug);
/** Run only when the user asks: never by routine or automatic permission. */
export const ON_REQUEST_AGENTS = [];
/** Everyone with a card and a page. */
export const SCREEN_AGENTS = [];
/** Filled by lib/executors.js from the registry: switched-off agents, and name/model text per agent. */
export const DISABLED = new Set();
export const CARD_INFO = new Map();
export const AGENT_TIERS = new Map();
export const isScreenAgent = (slug) => SCREEN_AGENTS.includes(slug);
export const runsUnattended = isExecAgent;
const FAILED = new Set(["failure", "failed"]);
const FINISHED = new Set(["success", "failure", "failed"]);

/** Rows of `agents/overview` (provider "agent:metric", used, lim) -> rows of groupQuotas (limit, pct). */
export function quotaRows(overview) {
  // The server already leaves out Codex's local monthly cap when the account is paid (one rule, in codex_quota.py).
  return ((overview && overview.quota) || []).map((q) => {
    const limit = q.limit ?? q.lim;
    const pct = typeof q.pct === "number" ? q.pct : typeof q.used === "number" && limit > 0 ? (q.used / limit) * 100 : null;
    return { ...q, limit, pct };
  });
}

/**
 * Sentence under the monthly plan meter. The date is the one the measurement already carried (`reset_at`);
 * a monthly plan row without it says so. Any other window returns "" so the card stays quiet.
 */
const isMonthlyPlan = (row) => row && row.window === "monthly" && (row.metric === "plan" || String(row.provider || "").endsWith(":plan"));

export function cycleRestartLabel(row, whenText) {
  if (!isMonthlyPlan(row)) return "";
  const when = typeof whenText === "string" ? whenText.trim() : "";
  return when ? `Ciclo mensal reinicia em ${when}` : "Ciclo mensal sem data de reinício";
}

/** Quota group of one agent (or null). */
export const quotaGroupOf = (groups, agent) => groups.find((g) => g.agent === agent) || null;

const runTime = (x) => parseTs(x.ended_at || x.started_at) ?? 0;

/** Newest finished run of an agent: { kind: "ok"|"fail", at, run } or null when it never ran. */
export function lastStatus(runs, agent) {
  let best = null;
  for (const x of runs || []) {
    if (x.agent !== agent || !FINISHED.has(x.status)) continue;
    if (!best || runTime(x) > runTime(best)) best = x;
  }
  return best ? { kind: best.status === "success" ? "ok" : "fail", at: best.ended_at || best.started_at || null, run: best } : null;
}

/**
 * Plain numbers of an agent whose rows have no ceiling (OpenCode): requests today / this week / this month, and the free-limit hits today.
 * Returns null when the group has none of them. `freeHits` is the count (0 when the row exists), shown with a warning glyph only when > 0.
 */
export function unlimitedNumbers(g) {
  if (!g) return null;
  const rows = allRows(g);
  const req = (w) => rows.find((q) => q.metric === "requests" && q.window === w && noCeiling(q));
  const items = [["daily", "Pedidos hoje"], ["weekly", "Pedidos na semana"], ["monthly", "Pedidos no mês"]]
    .map(([w, label]) => ({ label, value: (req(w) || {}).used })).filter((x) => typeof x.value === "number");
  const free = rows.find(isFreeHits);
  const freeHits = free && typeof free.used === "number" ? free.used : null;
  return items.length || freeHits !== null ? { items, freeHits } : null;
}

const isPlanRow = (q) => q && (q.metric === "plan" || String(q.provider || "").endsWith(":plan"));

/** Codex official windows live in the account panel; the card meters keep only local quotas. */
function withoutPlanRows(g) {
  return { ...g, cotas: g.cotas.filter((q) => !isPlanRow(q)), limites: g.limites.filter((q) => !isPlanRow(q)) };
}

/** Official Claude windows for the agent card: 5h session and weekly all-models. Local tokens stay out. */
function claudeOfficialMeters(rows, th) {
  return accountQuotas("claude", rows).main.map((slot) => ({
    row: slot.row,
    label: slot.label,
    state: slot.row ? classify(slot.row, th, slot.row.available === false) : null,
  }));
}

/** One card per executable agent: name, provider, last status, up to 3 top meters with their state. */
export function agentCards({ runs, overview, th }) {
  const groups = groupQuotas(quotaRows(overview));
  return SCREEN_AGENTS.map((agent) => {
    const g = quotaGroupOf(groups, agent);
    const rows = g ? allRows(g) : [];
    const official = agent === "claude";
    const localGroup = agent === "codex" && g ? withoutPlanRows(g) : g;
    return {
      agent, provider: AGENT_PROVIDER[agent] || "", name: CARD_INFO.get(agent)?.name || agent, setup: CARD_INFO.get(agent)?.setup || "", off: DISABLED.has(agent), last: lastStatus(runs, agent), href: `#/agentes/agente/${agent}`,
      meters: official ? claudeOfficialMeters(rows, th) : localGroup ? topMeters(localGroup, th).map((q) => ({ row: q, state: classify(q, th) })) : [],
      numbers: official ? null : g ? unlimitedNumbers(g) : null,
      official,
    };
  });
}

/** Highest quota (by pct, rows with a ceiling) among all agents: { pct, agent, row } or null. */
export function topQuota(overview) {
  let best = null;
  for (const q of groupQuotas(quotaRows(overview)).flatMap((g) => [...g.cotas, ...g.limites])) {
    if (noCeiling(q) || typeof q.pct !== "number") continue;
    if (!best || q.pct > best.pct) best = { pct: q.pct, agent: q.agent, row: q };
  }
  return best;
}

/**
 * "Em alerta": requested jobs, agents whose last finished run failed, quotas in danger by the user's band.
 * Quota alerts need configured thresholds `th`; without them (or disabled) there is none. Each: { id, tone, label, reason, href }.
 */
export function buildAlerts({ jobs, runs, overview, th }) {
  const out = [];
  const requested = (jobs || []).filter((j) => j.state === "requested");
  if (requested.length) out.push({ id: "jobs", tone: "warn", label: `${requested.length} job${requested.length === 1 ? "" : "s"} aguardando aprovação`, reason: "precisa da sua decisão", href: "#/agentes/fila" });
  for (const agent of SCREEN_AGENTS.filter((a) => !DISABLED.has(a))) {
    const s = lastStatus(runs, agent);
    if (s && s.kind === "fail") out.push({ id: `run-${agent}`, tone: "fail", label: `${agent}: a última execução falhou`, reason: (s.run.error || "").slice(0, 120), href: `#/agentes/agente/${agent}` });
  }
  for (const g of groupQuotas(quotaRows(overview))) {
    if (groupState(g, th) === "fail") out.push({ id: `quota-${g.agent}`, tone: "fail", label: `${g.agent}: quota em perigo`, reason: "acima da sua faixa de perigo", href: `#/infra/quotas/${g.agent}` });
  }
  return out;
}

/** Terms a run is found by: agent (with aliases), state words, project and task. */
export function runTerms(x) {
  const state = x.status === "success" ? "ok" : FAILED.has(x.status) ? "fail" : "";
  return [x.agent, ...(AGENT_ALIASES[x.agent] || []), x.status, ...(STATE_TERMS[state] || []), x.project, x.task].filter(Boolean).map(String);
}

/** Jobs that belong to an agent (payload.agent/target or requester). */
export const jobsOfAgent = (jobs, agent) => (jobs || []).filter((j) => (j.payload && (j.payload.agent === agent || j.payload.target === agent)) || j.requested_by === agent);
