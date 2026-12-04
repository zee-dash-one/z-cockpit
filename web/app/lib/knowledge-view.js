// Pure helpers for the Conhecimento index: group by project, sort by recent activity, page, search. No DOM.
import { filterList } from "./smart-search.js";
import { parseTs } from "./format.js";

export const PAGE = 20;
export const NO_PROJECT = "(sem projeto)";
const WEEK_MS = 7 * 86400000;

const tsOf = (d) => { const t = parseTs(d && d.mtime); return Number.isFinite(t) ? t : 0; };
export const KIND_WORD = { adr: "ADR", doc: "doc", runbook: "runbook" };
export const termsOf = (d) => [d.title || "", d.project || "", KIND_WORD[d.kind] || d.kind || ""];

/** docs -> [{ project, docs (newest first), latest (ms) }], groups sorted by latest desc then name. */
export function groupByProject(docs) {
  const map = new Map();
  for (const d of docs || []) {
    const key = d.project || NO_PROJECT;
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(d);
  }
  return [...map].map(([project, list]) => {
    const sorted = list.slice().sort((a, b) => tsOf(b) - tsOf(a) || String(a.title).localeCompare(String(b.title)));
    return { project, docs: sorted, latest: tsOf(sorted[0]), latestAt: (sorted[0] && sorted[0].mtime) || null };
  }).sort((a, b) => b.latest - a.latest || a.project.localeCompare(b.project));
}

/** Search first, then group: groups with no hit disappear. */
export function searchGroups(docs, query) {
  const shown = filterList(docs || [], query, termsOf);
  return { groups: groupByProject(shown), shown: shown.length, total: (docs || []).length };
}

/** First `pages * PAGE` docs plus how many remain. */
export function pageDocs(list, pages = 1, size = PAGE) {
  const n = Math.max(1, pages) * size;
  return { items: list.slice(0, n), remaining: Math.max(0, list.length - n) };
}

export function indexStats(docs, openIncidents, now = Date.now()) {
  const groups = groupByProject(docs);
  return {
    docs: (docs || []).length,
    projects: groups.filter((g) => g.project !== NO_PROJECT).length,
    recent: (docs || []).filter((d) => tsOf(d) && now - tsOf(d) <= WEEK_MS).length,
    incidents: openIncidents,
  };
}

/** Open-group state kept in sessionStorage (tolerates missing storage and bad JSON). */
const KEY = "cockpit.conhecimento.open";
export function loadOpen(store) { try { const v = JSON.parse(store.getItem(KEY)); return new Set(Array.isArray(v) ? v : []); } catch (_) { return new Set(); } }
export function saveOpen(store, set) { try { store.setItem(KEY, JSON.stringify([...set])); } catch (_) { /* ignore */ } }
