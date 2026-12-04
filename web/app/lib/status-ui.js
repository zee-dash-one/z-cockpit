// Single status component of the cockpit UI (see .docs/principios-ui.md, "Componente de status").
// One element per state: icon + colour (via data-kind) + "há 2 min". "ok" and "em dia" are the same state: check + time, no chip.
// Invariant (mirrors pulseBadges in pulse.js): never "ok" unless the observation state is "ok" (and the level is green or absent).
import { h, icon } from "./dom.js";
import { ageSince, ageText } from "./format.js";

export const STATUS_WORD = { ok: "em dia", warn: "atenção", fail: "falha", stale: "desatualizado", unknown: "sem dado", na: "não se aplica" };
export const STATUS_GLYPH = { ok: "✓", warn: "△", fail: "×", stale: "△", unknown: "○", na: "–" };
export const GLYPH = { ok: STATUS_GLYPH.ok, warn: STATUS_GLYPH.warn, fail: STATUS_GLYPH.fail };

const CHECK = ["M5 12.5l4.5 4.5L19 7.5"];
const TRIANGLE = ["M12 4l9 16H3z", "M12 10v4M12 17h.01"];
const CROSS = ["M6 6l12 12M18 6L6 18"];
const RING = ["M12 5a7 7 0 1 0 0 14a7 7 0 1 0 0-14z"];
const PATHS = { ok: CHECK, warn: TRIANGLE, stale: TRIANGLE, fail: CROSS, unknown: RING, na: null };

/** Observation state + health level -> one normalised state. Only state "ok" with a green/absent level is "ok". */
export function statusOf({ state, level } = {}) {
  if (state === "ok") {
    if (level === "yellow") return "warn";
    if (level === "red") return "fail";
    return level === "unknown" ? "unknown" : "ok"; // an "ok" observation with an unreadable level is not a verdict
  }
  if (state === "stale") return "stale";
  if (state === "failed") return "fail";
  if (state === "na") return "na";
  return "unknown";
}

/** RAG level from the API (green|yellow|red|unknown) -> state. Anything else is "unknown". */
export function statusOfLevel(level) {
  return level === "green" ? "ok" : level === "yellow" ? "warn" : level === "red" ? "fail" : "unknown";
}

const normKind = (k) => (Object.hasOwn(STATUS_WORD, k) ? k : "unknown");

/**
 * Status element. Ends with a text node ("há 2 min") and carries data-age-* so app.js keeps ageing it between fetches.
 * `words` overrides the word (e.g. "crítico"); `live` marks the age of the response itself; `showAge=false` drops the age.
 */
export function status({ kind, at, ageS, label = "", live = false, words, showAge = true } = {}) {
  const k = normKind(kind);
  const word = words || STATUS_WORD[k];
  const secs = k === "na" ? null : typeof ageS === "number" && Number.isFinite(ageS) ? ageS : ageSince(at);
  const hasAge = showAge && secs !== null && secs !== undefined;
  const when = hasAge ? `há ${label}${ageText(secs)}` : "sem horário";
  const desc = showAge && k !== "na" ? `${word}; última leitura ${hasAge ? `há ${label}${ageText(secs)}` : "sem horário"}` : word;
  const attrs = { class: "st", "data-kind": k, role: "img", "aria-label": desc, title: desc };
  if (hasAge) {
    attrs["data-age-s"] = String(secs);
    attrs["data-rendered"] = String(Date.now());
    attrs["data-age-prefix"] = "há ";
    attrs["data-age-label"] = label;
    if (live) attrs["data-age-live"] = "";
  }
  const svg = PATHS[k] ? icon(...PATHS[k]) : null;
  let tail;
  if (showAge && k !== "na") tail = [k === "ok" ? null : h("span", { class: "st__word" }, word), when];
  else tail = [word]; // no age: the word itself is the last text node
  return h("span", attrs, svg, tail);
}

/** Compatible shortcut for the Quotas board: collection time, stale or fine. Keeps the qa-when class for its CSS. */
export function whenBadge(ts, stale) {
  const el = status({ kind: stale ? "stale" : "ok", at: ts });
  el.setAttribute("class", "st qa-when");
  if (stale) el.setAttribute("data-bad", "");
  return el;
}

/** The only allowed "chip": a counter in a block header. null when there is nothing to count. */
export function countBadge(n, tone = "warn") {
  if (!n) return null;
  return h("span", { class: "st-count", "data-tone": tone, "aria-label": `${n} itens` }, String(n));
}

/** Flow state (job, run, task, PRD): always text; a small icon only for warn|fail|active. No chip background. */
export function flowState(word, tone) {
  const paths = tone === "warn" ? TRIANGLE : tone === "fail" ? CROSS : tone === "active" ? RING : null;
  return h("span", { class: "st st--flow", "data-kind": tone === "active" ? "unknown" : tone || "na", "data-tone": tone || undefined }, paths ? icon(...paths) : null, String(word ?? ""));
}
