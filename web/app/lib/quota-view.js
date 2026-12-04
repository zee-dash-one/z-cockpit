// Pure logic of the Quotas board: classification by the user's thresholds, the top meters of an agent, number formatting,
// the shared-collection check and the persisted view state. No DOM here.
import { splitProvider, isUnlimited, groupQuotas, quotaKind } from "./pulse.js";
import { stateFromThresholds, compactNumber, pctText, parseTs } from "./format.js";

const pad2 = (n) => String(n).padStart(2, "0");
import { filterGroups } from "./quota-search.js";

export const TOP_METERS = 3;
/** Higher = more important when percentages tie: 5h > daily > weekly > monthly > 30 min > 1 min. */
const WINDOW_PRIORITY = { "5h": 6, daily: 5, weekly: 4, monthly: 3, "30m": 2, "1m": 1 };
export const WINDOW_WORD = { "1m": "1 minuto", "30m": "30 minutos", "5h": "5 horas", daily: "diária", weekly: "semanal", monthly: "mensal" };
export const WINDOW_SHORT = { "1m": "1 min", "30m": "30 min", "5h": "5 h", daily: "diária", weekly: "semanal", monthly: "mensal" };
export const METRIC_WORD = { tokens: "Tokens", requests: "Requisições", free_hits: "Limite grátis atingido", plan: "Plano", fable: "Fable", gemini: "Gemini", "3p": "Claude/GPT" };
export const STATE_WORD = { ok: "Normal", warn: "Alerta", fail: "Perigo" };
const PERCENT_METRICS = new Set(["plan", "fable", "gemini", "3p"]);
const NO_CEILING = 999_999; // the collector seeds "no cap" providers with 999999 (rate windows) or 999999999 (quotas)

/** True when `used/limit` stores percentage in hundredths (`used/10000`), so the UI displays only the percent. */
export const isPercentMetric = (q) => PERCENT_METRICS.has(q && q.metric);

/** True when the row has no real ceiling: shown as "sem limite", never as a meter. */
export const noCeiling = (q) => isUnlimited(q) || (typeof q.limit === "number" && q.limit === NO_CEILING);

/** The OpenCode "free limit reached" counter (`opencode:free_hits`): a count of hits, never a meter. */
export const isFreeHits = (q) => q.metric === "free_hits" || String(q.provider || "").endsWith(":free_hits");

/** "ok" | "warn" | "fail" | null for a row, from the user's thresholds `th` ({warn_pct, danger_pct, enabled}); null without ceiling, pct or thresholds, or when stale. */
export function classify(q, th, stale = false) {
  if (isFreeHits(q)) return !stale && q.used > 0 ? "warn" : null;
  if (stale || noCeiling(q) || typeof q.pct !== "number") return null;
  return stateFromThresholds(q.pct, th);
}

/** Rows (cotas and limites) of a group in one list. */
export const allRows = (g) => [...g.cotas, ...g.limites];

/**
 * The meters of a card: up to `max` rows with a ceiling, by highest use, ties by window priority (daily > weekly > monthly), then metric.
 * Quota windows (daily/weekly/monthly) are candidates always; rate windows (1 and 30 min) only when they are in alert or danger.
 */
export function topMeters(g, th, { max = TOP_METERS, stale = false } = {}) {
  const pool = allRows(g).filter((q) => !isFreeHits(q) && !noCeiling(q) && typeof q.pct === "number" && (quotaKind(q.window) === "cota" || ["warn", "fail"].includes(classify(q, th, stale))));
  pool.sort((a, b) => b.pct - a.pct || (WINDOW_PRIORITY[b.window] || 0) - (WINDOW_PRIORITY[a.window] || 0) || String(a.metric).localeCompare(b.metric));
  return pool.slice(0, max);
}

const ACCOUNT_WINDOWS = [
  ["5h", "5h"],
  ["weekly", "Semanal"],
];

export function accountQuotas(agent, rows) {
  if (agent !== "agy" && agent !== "claude") return null;
  const slot = (metric, window, label) => {
    const row = rows.find((q) => q.provider === `${agent}:${metric}` && q.window === window && Number.isFinite(q.pct));
    return { label, row: row && (row.metric === metric ? row : { ...row, metric }) };
  };
  if (agent === "claude") {
    const main = [
      { ...slot("plan", "5h", "Sessão · 5 horas"), short: "5h" },
      { ...slot("plan", "weekly", "Todos os modelos · Semanal"), short: "Semanal" },
    ];
    return { main, detail: main, columns: 2, others: null };
  }
  const main = ACCOUNT_WINDOWS.map(([window, label]) => slot("gemini", window, `Gemini ${label}`));
  const other = ACCOUNT_WINDOWS.map(([window, label]) => slot("3p", window, `Claude/GPT ${label}`));
  const others = other.map(({ row }, i) => `${ACCOUNT_WINDOWS[i][1]}: ${row ? pctText(row.pct) : "sem medição"}`);
  return { main, detail: main.flatMap((entry, i) => [entry, other[i]]), columns: 2, others: `Outros · ${others.join(" / ")}` };
}

/** Rows of the group that are not in the top meters (shown as compact numbers), in a stable order: windows long to short, then metric. */
export function restRows(g, top) {
  const shown = new Set(top);
  return allRows(g).filter((q) => !shown.has(q)).sort((a, b) => (WINDOW_PRIORITY[b.window] || 0) - (WINDOW_PRIORITY[a.window] || 0) || String(a.metric).localeCompare(String(b.metric)));
}

/** "tokens · semanal" style label of a row. */
export const rowLabel = (q) => `${METRIC_WORD[q.metric] || q.metric} · ${WINDOW_WORD[q.window] || q.window}`;

/** "semanal 12% · 242 mil/2 mi" (compact number line) or "mensal sem limite · 134,9 mil". */
export function compactLine(q) {
  const w = WINDOW_SHORT[q.window] || q.window;
  if (isPercentMetric(q)) {
    const pct = typeof q.pct === "number" ? pctText(q.pct) : "sem dado";
    return { window: w, pct, amount: pct };
  }
  if (noCeiling(q)) return { window: w, pct: "sem limite", amount: compactNumber(q.used) };
  return { window: w, pct: typeof q.pct === "number" ? pctText(q.pct) : "sem dado", amount: `${compactNumber(q.used)}/${compactNumber(q.limit)}` };
}

/** Shared collection time of a group: the ts when every row has the same one (one indication in the header), else null (one per row). */
export function sharedTs(g) {
  const ts = new Set(allRows(g).map((q) => q.ts || ""));
  return ts.size === 1 && !ts.has("") ? [...ts][0] : null;
}

/** Newest collection time among rows, or null. */
export const latestTs = (g) => allRows(g).reduce((best, q) => (parseTs(q.ts) !== null && (best === null || parseTs(q.ts) > parseTs(best)) ? q.ts : best), null);

/** Highest classified severity of a group: fail > warn > ok > null. Claude uses only the official plan windows. */
export function groupState(g, th, stale = false) {
  let best = null;
  const rank = { ok: 1, warn: 2, fail: 3 };
  const rows = g.agent === "claude" ? allRows(g).filter((q) => q.metric === "plan") : allRows(g);
  for (const q of rows) { const s = classify(q, th, stale || q.available === false); if (s && (!best || rank[s] > rank[best])) best = s; }
  return best;
}

/** "51% utilizado · 49% disponível" from the official used percent. Missing pct stays "sem medição". */
export function officialUsageLine(q) {
  if (!q || typeof q.pct !== "number" || !Number.isFinite(q.pct)) return "sem medição";
  return `${pctText(q.pct)} utilizado · ${pctText(Math.max(0, 100 - q.pct))} disponível`;
}

/** Local renewal clock and countdown of one official window. Independent per window. */
export function renewalLine(resetAt, now = Date.now()) {
  if (resetAt == null || resetAt === "") return "Renova: sem horário";
  const t = parseTs(resetAt);
  if (t === null) return "Renova: sem horário";
  if (t <= now) return "Renova: horário vencido";
  const reset = new Date(t);
  const current = new Date(now);
  const clock = `${pad2(reset.getHours())}h${pad2(reset.getMinutes())}`;
  const sameDay = reset.getFullYear() === current.getFullYear() && reset.getMonth() === current.getMonth() && reset.getDate() === current.getDate();
  const when = sameDay ? clock : `${pad2(reset.getDate())}/${pad2(reset.getMonth() + 1)} às ${clock}`;
  const remainMs = t - now;
  const remainH = Math.floor(remainMs / 3600000);
  const remainM = Math.floor((remainMs % 3600000) / 60000);
  const remain = remainH ? `${remainH}h${pad2(remainM)}` : `${remainM} min`;
  return `Renova: ${when} · faltam ${remain}`;
}

/** Cards sorted by severity (default): worst state first, then highest use, then name. "nome" sorts by name. */
export function sortGroups(groups, sort, th, stale = false) {
  const rank = { fail: 3, warn: 2, ok: 1 };
  const list = [...groups];
  if (sort === "nome") return list.sort((a, b) => a.agent.localeCompare(b.agent));
  return list.sort((a, b) => (rank[groupState(b, th, stale)] || 0) - (rank[groupState(a, th, stale)] || 0) || b.maxPct - a.maxPct || a.agent.localeCompare(b.agent));
}

// ------------------------------------------------------------------ view state (survives the 5 s refresh and tab switches)

const KEY = "cockpit.quotas.view";
export const DEFAULT_VIEW = { agent: "", sort: "gravidade", q: "", open: [] };

/** Reads the saved view from a Storage-like object; bad or missing data gives the defaults. */
export function loadView(store) {
  try {
    const v = JSON.parse(store.getItem(KEY));
    if (!v || typeof v !== "object") return { ...DEFAULT_VIEW, open: [] };
    return {
      agent: typeof v.agent === "string" ? v.agent : "",
      sort: v.sort === "nome" ? "nome" : "gravidade",
      q: typeof v.q === "string" ? v.q.slice(0, 80) : "",
      open: Array.isArray(v.open) ? v.open.filter((x) => typeof x === "string") : [],
    };
  } catch (_) { return { ...DEFAULT_VIEW, open: [] }; }
}
export function saveView(store, view) { try { store.setItem(KEY, JSON.stringify(view)); } catch (_) { /* storage unavailable: the view just is not remembered */ } }

/**
 * The board model from rows and the saved view: groups already filtered (agent + text), sorted, with the counts for "N de M".
 * Reads the view on every call, so a filter change never depends on a new fetch.
 */
export function boardModel(rows, view, th, stale = false) {
  const base = groupQuotas(rows, { agent: view.agent, sort: "nome" });
  const stateOf = (row) => classify(row, th, stale);
  const total = base.reduce((n, g) => n + allRows(g).length, 0);
  const filtered = filterGroups(base, view.q, stateOf);
  const shown = filtered.reduce((n, g) => n + allRows(g).length, 0);
  return { groups: sortGroups(filtered, view.sort, th, stale), agentsShown: filtered.length, agentsTotal: base.length, itemsShown: shown, itemsTotal: total, filtering: !!(view.q.trim() || view.agent) };
}

export { splitProvider };

export const codexAllowance = (w) => pctText(100 - w.used_pct) + " disponível";

const CODEX_PLAN_WINDOWS = [
  ["5h", "5 horas"],
  ["weekly", "Semanal"],
];

const CODEX_STATE_NOTICE = {
  failed: "Leitura oficial falhou; última coleta válida preservada.",
  stale: "Leitura oficial desatualizada; última coleta válida preservada.",
  missing: "Sem medição oficial desta janela.",
};

/** Official Codex 5h and weekly slots from `codex_plan`. Missing percent stays null, never 0. An old ok reading stays visible. */
export function codexPlanSlots(plan, now = Date.now()) {
  const windows = Array.isArray(plan && plan.windows) ? plan.windows : [];
  return CODEX_PLAN_WINDOWS.map(([window, label]) => {
    const row = windows.find((w) => w && w.window === window) || null;
    const state = row && typeof row.state === "string" ? row.state : "missing";
    const pct = row && typeof row.used_pct === "number" && Number.isFinite(row.used_pct) ? row.used_pct : null;
    const notice = state === "ok" ? null : (CODEX_STATE_NOTICE[state] || CODEX_STATE_NOTICE.missing);
    return {
      window, label, state, pct,
      resets_at: row ? row.resets_at || null : null,
      sampled_at: row ? row.sampled_at || null : null,
      notice: pct === null && state === "ok" ? CODEX_STATE_NOTICE.missing : notice,
      now,
    };
  });
}

/** Newest official Codex sample among the plan windows, or null. */
export function codexPlanStamp(plan) {
  const stamps = ((plan && plan.windows) || []).map((w) => w && w.sampled_at).filter(Boolean);
  if (!stamps.length) return plan && plan.attempted_at ? plan.attempted_at : null;
  return stamps.reduce((best, ts) => (parseTs(ts) > parseTs(best) ? ts : best));
}
