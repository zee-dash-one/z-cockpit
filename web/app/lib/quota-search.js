// Smart search for the Quotas tab (pure, no DOM). Normalizes (lowercase, no accents), matches by substring, by agent/provider
// ALIASES, by window name, by state word and tolerates one typo in terms of 4+ letters.
// The alias map below is the single source: it lists the agents /api/infra returns today (agy, claude, codex, gemini, opencode).

/** agent slug -> names the user may type for it (the slug itself is always included). */
export const AGENT_ALIASES = {
  agy: ["antigravity", "google antigravity"],
  claude: ["anthropic"],
  codex: ["openai", "chatgpt", "gpt"],
  gemini: ["google"],
  opencode: [],
};
/** Nice provider name shown under the agent title. */
export const AGENT_PROVIDER = { agy: "Google Antigravity", claude: "Anthropic", codex: "OpenAI", gemini: "Google", opencode: "OpenCode" };

/** window id -> words that find it. */
export const WINDOW_TERMS = {
  daily: ["diaria", "diario", "dia", "day", "daily"],
  weekly: ["semanal", "semana", "week", "weekly"],
  monthly: ["mensal", "mes", "month", "monthly"],
  "30m": ["30 minutos", "30 min", "30m", "minuto", "minute"],
  "1m": ["1 minuto", "1 min", "1m", "minuto", "minute"],
};
export const METRIC_TERMS = { tokens: ["tokens", "token"], requests: ["requisicoes", "requisicao", "requests", "request", "req"] };
/** meter state (ok|warn|fail) -> state words. */
export const STATE_TERMS = { ok: ["ok", "normal"], warn: ["alerta", "atencao", "aviso", "warn"], fail: ["perigo", "danger", "critico", "fail"] };

/** Lowercase without accents; also gives, per output char, the index of the source char (for highlighting). */
export function normalizeMap(text) {
  const src = String(text ?? "");
  let out = "";
  const map = [];
  let i = 0;
  for (const ch of src) {
    const n = ch.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
    for (let k = 0; k < n.length; k += 1) map.push(i);
    out += n;
    i += ch.length;
  }
  return { text: out, map, srcLength: src.length };
}
export const normalize = (text) => normalizeMap(text).text;

/** Edit distance (insert, delete, substitute, swap of two neighbours) with early exit above `max`. */
export function editDistance(a, b, max = 2) {
  if (Math.abs(a.length - b.length) > max) return max + 1;
  let older = null;
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i += 1) {
    const cur = [i];
    let best = i;
    for (let j = 1; j <= b.length; j += 1) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (older && i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) cur[j] = Math.min(cur[j], older[j - 2] + 1);
      if (cur[j] < best) best = cur[j];
    }
    if (best > max) return max + 1;
    older = prev;
    prev = cur;
  }
  return prev[b.length];
}

/** Does one query token match one normalized term? Tokens under 3 letters only match the start of a word (so "ok" does not hit "tokens");
 *  from 3 letters it is a substring; from 4 letters one typo is tolerated against a whole word or the same-length start of a word. */
export function tokenMatchesTerm(token, term) {
  if (!token) return true;
  const words = term.split(" ");
  if (token.length < 3) return words.some((w) => w.startsWith(token));
  if (term.includes(token)) return true;
  if (token.length < 4) return false;
  return words.some((w) => w.length >= 3 && (editDistance(token, w, 1) <= 1 || (w.length > token.length && editDistance(token, w.slice(0, token.length), 1) <= 1)));
}

export const queryTokens = (query) => normalize(query).split(/\s+/).filter(Boolean);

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

/** [start, end) ranges of `text` (original indexes) where a query token matches as a plain substring (exact, accent-insensitive). */
export function highlightRanges(text, query) {
  const { text: norm, map, srcLength } = normalizeMap(text);
  const spans = [];
  for (const t of queryTokens(query)) {
    if (t.length < 2) continue;
    let from = 0;
    for (;;) {
      const at = norm.indexOf(t, from);
      if (at < 0) break;
      spans.push([map[at], at + t.length < map.length ? map[at + t.length] : srcLength]);
      from = at + t.length;
    }
  }
  spans.sort((a, b) => a[0] - b[0]);
  const merged = [];
  for (const s of spans) {
    const last = merged[merged.length - 1];
    if (last && s[0] <= last[1]) last[1] = Math.max(last[1], s[1]); else merged.push([...s]);
  }
  return merged;
}

/** Splits `text` into [{ text, hit }] pieces for rendering with text nodes and <mark>. */
export function highlightParts(text, query) {
  const src = String(text ?? "");
  const parts = [];
  let at = 0;
  for (const [s, e] of highlightRanges(src, query)) {
    if (s > at) parts.push({ text: src.slice(at, s), hit: false });
    parts.push({ text: src.slice(s, e), hit: true });
    at = e;
  }
  if (at < src.length) parts.push({ text: src.slice(at), hit: false });
  return parts;
}
