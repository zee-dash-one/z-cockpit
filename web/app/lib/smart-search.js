// Generic smart search (pure, no dependency on any tab). Normalizes (lowercase, no accents), matches by substring, by aliases and
// tolerates one typo in terms of 4+ letters. Only searchBox and installSlashShortcut touch the DOM.

/** agent slug -> names the user may type for it (the slug itself is always included). */
export const AGENT_ALIASES = {
  agy: ["antigravity", "google antigravity"],
  claude: ["anthropic"],
  codex: ["openai", "chatgpt", "gpt"],
  gemini: ["google"],
  grok: ["grok build", "cursor", "xai"],
  malice: ["hermes"],
  opencode: ["zen", "opencode zen", "opencode go", "free", "gratis"],
};
/** Provider name shown under the agent title: slug -> name, filled by lib/executors.js from the registry (single source). */
export const AGENT_PROVIDER = {};

/** meter state -> state words. */
export const STATE_TERMS = {
  ok: ["ok", "em dia", "normal"],
  warn: ["alerta", "atencao", "aviso", "warn"],
  fail: ["perigo", "danger", "critico", "falha", "fail"],
  stale: ["desatualizado", "stale"],
  nodata: ["sem dado"],
};
/** task status -> words that find it. */
export const TASK_STATUS_TERMS = {
  proposta: ["proposta"],
  aberta: ["aberta"],
  aguardando: ["aguardando", "bloqueada", "esperando"],
  andamento: ["em andamento", "andamento", "doing"],
  feita: ["feita", "concluida", "done"],
  descartada: ["descartada"],
};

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
  // A code or a number is exact: "s-02" must not find "s-03" by "one typo". Short ones ("5", "02") match where a number starts.
  if (/\d/.test(token)) {
    if (token.length >= 3) return term.includes(token);
    const esc = token.replace(/[^a-z0-9]/g, (c) => `\\${c}`);
    return new RegExp(`(^|[^0-9a-z])${esc}`).test(term) || new RegExp(`[^0-9]${esc}`).test(term);
  }
  const words = term.split(" ");
  if (token.length < 3) return words.some((w) => w.startsWith(token));
  if (term.includes(token)) return true;
  if (token.length < 4) return false;
  return words.some((w) => w.length >= 3 && (editDistance(token, w, 1) <= 1 || (w.length > token.length && editDistance(token, w.slice(0, token.length), 1) <= 1)));
}

export const queryTokens = (query) => normalize(query).replace(/[#/]/g, " ").split(/\s+/).filter(Boolean); // "devotio#05" = "devotio" + "05"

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

/** Does `item` match `query`? `termsOf(item)` lists its terms (text and aliases); every query token must match some term. */
export function matchItem(item, query, termsOf) {
  const tokens = queryTokens(query);
  if (!tokens.length) return true;
  const terms = termsOf(item).map(normalize);
  return tokens.every((t) => terms.some((x) => tokenMatchesTerm(t, x)));
}

/** Items that match, original order preserved. */
export function filterList(items, query, termsOf) {
  if (!queryTokens(query).length) return items;
  return items.filter((it) => matchItem(it, query, termsOf));
}

/** Per-screen view persistence: { load(store), save(store, view) }. Tolerates missing storage and broken JSON (falls back to defaults). */
export function makeViewStore(key, defaults) {
  const fresh = () => JSON.parse(JSON.stringify(defaults));
  return {
    load(store) {
      try {
        const v = JSON.parse(store.getItem(key));
        if (!v || typeof v !== "object" || Array.isArray(v)) return fresh();
        return { ...fresh(), ...v };
      } catch (_) { return fresh(); }
    },
    save(store, view) {
      try { store.setItem(key, JSON.stringify(view)); } catch (_) { /* storage unavailable: the view just is not remembered */ }
    },
  };
}

let slashGetInput = null;
let slashInstalled = false;
/** Installs the single "/" listener (once) and registers which field the current view wants focused (null = none). */
export function installSlashShortcut(getInput) {
  slashGetInput = typeof getInput === "function" ? getInput : null;
  if (slashInstalled || typeof document === "undefined" || !document.addEventListener) return;
  slashInstalled = true;
  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.target && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName || "")) return;
    const box = slashGetInput && slashGetInput();
    if (box) { e.preventDefault(); box.focus(); if (box.select) box.select(); }
  });
}

/** A search field: Esc clears it (and stops there), "/" is announced, no autocomplete or spellcheck. */
export function searchBox({ id, value = "", placeholder = "", onInput, describedBy } = {}) {
  const input = document.createElement("input");
  input.type = "search";
  if (id) input.id = id;
  input.value = value;
  input.placeholder = placeholder;
  input.autocomplete = "off";
  input.spellcheck = false;
  input.setAttribute("type", "search");
  input.setAttribute("autocomplete", "off");
  input.setAttribute("spellcheck", "false");
  input.setAttribute("aria-keyshortcuts", "/");
  if (describedBy) input.setAttribute("aria-describedby", describedBy);
  input.addEventListener("input", () => { if (onInput) onInput(input.value); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && input.value) {
      e.stopPropagation();
      input.value = "";
      if (onInput) onInput("");
    }
  });
  return input;
}
