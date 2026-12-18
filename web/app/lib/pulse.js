// InfraPulse and quota logic (pure). The one invariant: a level (green/yellow/red) is only ever shown as a health verdict
// when the observation is fresh (state === "ok"). Unknown, stale, failed and n/a never get a green.

export const STATE_INFO = {
  ok: { word: "em dia", tone: "info" },          // fresh observation: says nothing about health, so it is not green
  unknown: { word: "sem dado", tone: "neutral" },
  stale: { word: "desatualizado", tone: "warn" },
  failed: { word: "falha", tone: "fail" },
  na: { word: "não se aplica", tone: "neutral" },
};
const LEVEL_INFO = {
  green: { word: "ok", tone: "ok" },
  yellow: { word: "atenção", tone: "warn" },
  red: { word: "crítico", tone: "fail" },
  unknown: { word: "sem nível", tone: "neutral" },
};

/** { stateWord, stateTone, levelWord, levelTone } for a pulse item. The level part is null unless state is "ok". */
export function pulseBadges(item) {
  const st = STATE_INFO[item && item.state] || STATE_INFO.unknown;
  const out = { stateWord: st.word, stateTone: st.tone, levelWord: null, levelTone: null };
  if (item && item.state === "ok") {
    const lv = LEVEL_INFO[item.level] || LEVEL_INFO.unknown;
    out.levelWord = lv.word;
    out.levelTone = lv.tone;
  }
  return out;
}

const RANK = { green: 1, yellow: 2, red: 3 };

/** Worst level among items that are fresh (state ok) and have a real level; null when there is none. */
export function worstOkLevel(items) {
  let worst = null;
  for (const it of items || []) {
    if (it.state !== "ok" || !RANK[it.level]) continue;
    if (worst === null || RANK[it.level] > RANK[worst]) worst = it.level;
  }
  return worst;
}

/** Counts of the states that must not hide behind a good level: { stale, failed, unknown }. */
export function badStates(items) {
  const c = { stale: 0, failed: 0, unknown: 0 };
  for (const it of items || []) if (it.state in c) c[it.state] += 1;
  return c;
}

export const INFRA_SECTIONS = [
  { id: "rede", label: "Rede" },
  { id: "quotas", label: "Quotas" },
  { id: "backup", label: "Backup" },
  { id: "bancos", label: "Bancos" },
  { id: "certificados", label: "Certificados" },
  { id: "host", label: "Host" },
  { id: "cofre", label: "Cofre" },
  { id: "coletores", label: "Coletores" },
];
/** Tabs of Infra & Quotas (#/infra/<id>); the dashboard is #/infra with no id. */
export const INFRA_SECTION_IDS = INFRA_SECTIONS.map((s) => s.id);
/** Old anchors that now live inside another tab. */
export const INFRA_SECTION_ALIASES = { servicos: "host", docker: "host" };

/** Where a pulse row links to: its tab on Infra & Quotas (services and docker live in the Host tab); unknown ids go to the dashboard. */
export function pulseHref(item) {
  const id = INFRA_SECTION_ALIASES[item.id] || item.id;
  return INFRA_SECTION_IDS.includes(id) ? `#/infra/${id}` : "#/infra";
}

// ------------------------------------------------------------------ quotas

const RATE_WINDOWS = new Set(["1m", "30m"]);
/** "limite" = rate-limit windows (1m, 30m); "cota" = 5h, daily, weekly, monthly. */
export const quotaKind = (windowName) => (RATE_WINDOWS.has(windowName) ? "limite" : "cota");
const WINDOW_ORDER = ["1m", "30m", "5h", "daily", "weekly", "monthly"];
const UNLIMITED = 999_999_999;
export const isUnlimited = (q) => typeof q.limit === "number" && q.limit >= UNLIMITED;

/** Rows whose provider does not start with `<agent>:` but belong to an agent (prefix -> slug); filled from the registry. */
export const QUOTA_PREFIXES = new Map();

/** "claude:tokens" -> { agent: "claude", metric: "tokens" }. A registered prefix ("openrouter-hz:requests") belongs to its agent;
 *  the account stays in the metric ("hz · requests"). */
export function splitProvider(provider) {
  const text = String(provider || "");
  const [agent, metric] = text.split(":");
  for (const [prefix, slug] of QUOTA_PREFIXES) {
    if (agent && agent.startsWith(prefix)) return { agent: slug, metric: `${agent.slice(prefix.length)} · ${metric || "uso"}` };
  }
  return { agent: agent || "?", metric: metric || "uso" };
}

/**
 * Groups /api/infra quotas by agent. Each group has `cotas` and `limites` (sorted by window length, then metric) and `maxPct`.
 * opts: { agent: "" (all) | slug, sort: "uso" (highest use first, default) | "nome" }
 */
export function groupQuotas(rows, { agent = "", sort = "uso" } = {}) {
  const groups = new Map();
  for (const q of rows || []) {
    const { agent: a, metric } = splitProvider(q.provider);
    if (agent && a !== agent) continue;
    if (!groups.has(a)) groups.set(a, { agent: a, cotas: [], limites: [], maxPct: -1 });
    const g = groups.get(a);
    const row = { ...q, agent: a, metric };
    (quotaKind(q.window) === "limite" ? g.limites : g.cotas).push(row);
    if (!isUnlimited(q) && typeof q.pct === "number" && q.pct > g.maxPct) g.maxPct = q.pct;
  }
  const byWindow = (x, y) => WINDOW_ORDER.indexOf(x.window) - WINDOW_ORDER.indexOf(y.window) || x.metric.localeCompare(y.metric);
  const byUse = (x, y) => (y.pct ?? -1) - (x.pct ?? -1) || byWindow(x, y);
  const list = [...groups.values()];
  for (const g of list) { const f = sort === "uso" ? byUse : byWindow; g.cotas.sort(f); g.limites.sort(f); }
  list.sort(sort === "uso" ? (x, y) => y.maxPct - x.maxPct || x.agent.localeCompare(y.agent) : (x, y) => x.agent.localeCompare(y.agent));
  return list;
}

export const quotaAgents = (rows) => [...new Set((rows || []).map((q) => splitProvider(q.provider).agent))].sort();
