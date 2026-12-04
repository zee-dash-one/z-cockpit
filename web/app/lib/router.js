// Hash router (pure). "#/hoje" -> { name: "hoje" }, "#/portfolio/z-cockpit" -> { name: "portfolio", slug: "z-cockpit" }.

export const ROUTES = ["hoje", "portfolio", "agentes", "infra", "conhecimento", "config", "tarefas", "memoria", "prds", "bancos", "acessos"];
/** Screens that take a project slug after the name (#/portfolio/z-cockpit, #/prds/z-cockpit). */
export const SLUG_ROUTES = ["portfolio", "memoria", "prds"];
export const DEFAULT_ROUTE = "hoje";
import { INFRA_SECTION_IDS } from "./pulse.js";

const SLUG = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

/** Parses location.hash. Unknown screens fall back to Hoje with `notFound: true`; a bad slug is dropped. */
export function parseHash(hash) {
  const raw = String(hash || "").replace(/^#\/?/, "").split("?")[0];
  if (raw === "") return { name: DEFAULT_ROUTE, slug: null, section: null, notFound: false };
  const [first, ...rest] = raw.split("/");
  let name = first.toLowerCase();
  if (name === "infra-quotas") name = "infra"; // alias of the renamed page
  if (!ROUTES.includes(name)) return { name: DEFAULT_ROUTE, slug: null, section: null, notFound: true };
  let slug = null;
  if (SLUG_ROUTES.includes(name) && rest[0]) {
    try {
      const s = decodeURIComponent(rest[0]);
      if (SLUG.test(s)) slug = s;
    } catch (_) { /* malformed escape: no slug */ }
  }
  let section = null;
  if (name === "infra" && rest[0]) {
    try { const sec = decodeURIComponent(rest[0]).toLowerCase(); if (INFRA_SECTION_IDS.includes(sec)) section = sec; } catch (_) { /* malformed escape: no section */ }
  }
  return { name, slug, section, notFound: false };
}

/** The hash for a route ("#/portfolio/z-cockpit"). */
export function hashFor(name, slug) {
  return slug ? `#/${name}/${encodeURIComponent(slug)}` : `#/${name}`;
}

/** True when two parsed routes show the same page (so a refresh keeps scroll and state). */
export function sameRoute(a, b) {
  return !!a && !!b && a.name === b.name && (a.slug || null) === (b.slug || null);
}

/** True when only the section anchor changed (same screen and slug): the page scrolls, it does not reload. */
export function onlySectionChanged(a, b) {
  return !!a && !!b && sameRoute(a, b) && (a.section || null) !== (b.section || null);
}
