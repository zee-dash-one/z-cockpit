// Smart search for the Quotas tab. The generic core lives in smart-search.js; this file keeps what is specific to quotas
// (window and metric words, item terms, group filtering) and re-exports the shared names so the public API is unchanged.
import { AGENT_ALIASES, AGENT_PROVIDER, STATE_TERMS, normalizeMap, normalize, editDistance, tokenMatchesTerm, queryTokens, highlightRanges, highlightParts } from "./smart-search.js";

export { AGENT_ALIASES, AGENT_PROVIDER, STATE_TERMS, normalizeMap, normalize, editDistance, tokenMatchesTerm, queryTokens, highlightRanges, highlightParts };

/** window id -> words that find it. */
export const WINDOW_TERMS = {
  "5h": ["5 horas", "5h", "5 h", "horas", "hora"],
  daily: ["diaria", "diario", "dia", "day", "daily"],
  weekly: ["semanal", "semana", "week", "weekly"],
  monthly: ["mensal", "mes", "month", "monthly"],
  "30m": ["30 minutos", "30 min", "30m", "minuto", "minute"],
  "1m": ["1 minuto", "1 min", "1m", "minuto", "minute"],
};
export const METRIC_TERMS = {
  tokens: ["tokens", "token"],
  requests: ["requisicoes", "requisicao", "requests", "request", "req"],
  free_hits: ["limite", "gratis", "free", "free limit", "429"],
  plan: ["plano", "plan"],
  gemini: ["gemini"],
  "3p": ["claude/gpt", "claude", "gpt", "3p"],
};
export const agentTerms = (agent) => [normalize(agent), ...(AGENT_ALIASES[agent] || []).map(normalize), ...(AGENT_PROVIDER[agent] ? [normalize(AGENT_PROVIDER[agent])] : [])];

/** Terms of one quota row: its window, metric and state words. `state` is "ok"|"warn"|"fail"|null. */
export function itemTerms(q, state) {
  return [...(WINDOW_TERMS[q.window] || [normalize(q.window)]), ...(METRIC_TERMS[q.metric] || [normalize(q.metric)]), ...(STATE_TERMS[state] || [])].map(normalize);
}

/**
 * Filters groups ({ agent, cotas, limites, ... }) by `query`. Each token must match the agent terms (then every item of the agent stays)
 * or the item terms. Returns new groups containing only the matching items; groups with no item are dropped.
 * `stateOf(row)` gives the meter state of a row. Returns the groups untouched when the query is empty.
 */
export function filterGroups(groups, query, stateOf = () => null) {
  const tokens = queryTokens(query);
  if (!tokens.length) return groups;
  const out = [];
  for (const g of groups) {
    const aTerms = agentTerms(g.agent);
    const keep = (row) => {
      const iTerms = itemTerms(row, stateOf(row));
      return tokens.every((t) => aTerms.some((x) => tokenMatchesTerm(t, x)) || iTerms.some((x) => tokenMatchesTerm(t, x)));
    };
    const cotas = g.cotas.filter(keep), limites = g.limites.filter(keep);
    if (cotas.length || limites.length) out.push({ ...g, cotas, limites });
  }
  return out;
}
