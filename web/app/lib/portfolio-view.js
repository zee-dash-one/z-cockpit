// Portfolio view logic (pure, no DOM): ordering, search terms and summary counters.
import { STATE_TERMS } from "./smart-search.js";
import { stageLabel } from "./format.js";
import { statusOfLevel } from "./status-ui.js";

export const ACTIVE_LIMIT = 9; // active projects limit
export const OPEN = new Set(["proposta", "aberta", "em_andamento"]);
const RANK = { red: 3, yellow: 2, green: 1, unknown: 0 };
const LEVEL_WORD = { green: "em dia", yellow: "atencao", red: "perigo", unknown: "sem dado" };
const rankOf = (p) => RANK[p && p.rag] ?? 0;
const nameOf = (p) => String((p && (p.name || p.slug)) || "");

/** Active projects: worst health first, then name. Does not mutate. */
export function sortActive(projects) {
  return (projects || []).filter((p) => p.is_active)
    .sort((a, b) => rankOf(b) - rankOf(a) || nameOf(a).localeCompare(nameOf(b)) || String(a.slug).localeCompare(String(b.slug)));
}

/** Parking lot (not active): worst health first, then name. */
export function sortParking(projects) {
  return (projects || []).filter((p) => !p.is_active)
    .sort((a, b) => rankOf(b) - rankOf(a) || nameOf(a).localeCompare(nameOf(b)) || String(a.slug).localeCompare(String(b.slug)));
}

/** Search terms of a project: name, slug, stage, health word and the aliases of that state. */
export function projectTerms(p) {
  const st = statusOfLevel(p.rag);
  const aliases = st === "ok" ? STATE_TERMS.ok : st === "warn" ? STATE_TERMS.warn : st === "fail" ? STATE_TERMS.fail : STATE_TERMS.nodata;
  return [p.name, p.slug, p.stage, stageLabel(p.stage), LEVEL_WORD[p.rag] || LEVEL_WORD.unknown, ...aliases, p.next_action].filter(Boolean).map(String);
}

/** Numbers at the top of the list. `withAlert`: health yellow or red; `noData`: health unknown. */
export function listCounters(projects) {
  const list = projects || [];
  const active = list.filter((p) => p.is_active).length;
  return {
    active,
    overLimit: active > ACTIVE_LIMIT,
    parking: list.length - active,
    withAlert: list.filter((p) => p.rag === "yellow" || p.rag === "red").length,
    noData: list.filter((p) => !Object.hasOwn(RANK, p.rag) || p.rag === "unknown").length,
  };
}

/** ISO of the last commit from the health detail, or null. */
export function lastCommitAt(p) {
  const s = p && p.rag_detail && p.rag_detail.momentum && p.rag_detail.momentum.signals && p.rag_detail.momentum.signals.commit;
  return (s && s.value && s.value.last_commit_at) || null;
}

/** Summary counters of the project page. null means "not loaded" (the card says so instead of 0). */
export function summaryCounters({ tasks, databases } = {}) {
  const open = Array.isArray(tasks) ? tasks.filter((t) => OPEN.has(t.status)) : null;
  const dbs = Array.isArray(databases) ? databases : null;
  return {
    openTasks: open ? open.length : null,
    proposals: open ? open.filter((t) => t.status === "proposta").length : null,
    dbProblems: dbs ? dbs.filter((d) => d.level && d.level !== "green").length : null,
  };
}
