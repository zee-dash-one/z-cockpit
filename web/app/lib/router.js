// Hash router (pure). "#/hoje" -> { name: "hoje" }, "#/portfolio/z-cockpit" -> { name: "portfolio", slug: "z-cockpit" }.

export const ROUTES = ["hoje", "portfolio", "agentes", "infra", "conhecimento", "config", "tarefas", "memoria", "prds", "bancos", "acessos"];
/** Screens that take a project slug after the name (#/portfolio/z-cockpit, #/prds/z-cockpit). */
export const SLUG_ROUTES = ["portfolio", "memoria", "prds"];
export const DEFAULT_ROUTE = "hoje";
import { INFRA_SECTION_IDS, INFRA_SECTION_ALIASES } from "./pulse.js";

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
    try { let sec = decodeURIComponent(rest[0]).toLowerCase(); sec = INFRA_SECTION_ALIASES[sec] || sec; if (INFRA_SECTION_IDS.includes(sec)) section = sec; } catch (_) { /* malformed escape: no section */ }
  }
  // #/infra/quotas/<agent>: the agent detail page. The agent travels in `slug`; an invalid one is dropped (the list opens).
  if (name === "infra" && section === "quotas" && rest[1]) {
    try { const a = decodeURIComponent(rest[1]); if (SLUG.test(a)) slug = a.toLowerCase(); } catch (_) { /* malformed escape: no agent */ }
  }
  return { name, slug, section, notFound: false };
}

/** The hash for a route ("#/portfolio/z-cockpit"). */
export function hashFor(name, slug) {
  return slug ? `#/${name}/${encodeURIComponent(slug)}` : `#/${name}`;
}

/** True when two parsed routes show the same page. On Infra & Quotas the section is the tab, so another tab is another page. */
export function sameRoute(a, b) {
  return !!a && !!b && a.name === b.name && (a.slug || null) === (b.slug || null) && (a.section || null) === (b.section || null);
}
