// Hash router (pure). "#/hoje" -> { name: "hoje" }, "#/portfolio/z-cockpit" -> { name: "portfolio", slug: "z-cockpit" }.
import { sectionFor } from "./sections.js";

export const ROUTES = ["hoje", "portfolio", "agentes", "infra", "conhecimento", "config", "tarefas", "memoria", "prds", "bancos", "acessos", "rotinas", "notificacoes"];
/** Screens that take a project slug after the name (#/portfolio/z-cockpit, #/prds/z-cockpit). */
export const SLUG_ROUTES = ["portfolio", "memoria", "prds"];
export const DEFAULT_ROUTE = "hoje";

const SLUG = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

/** decodeURIComponent that gives null on a malformed escape. */
function decode(s) {
  try { return decodeURIComponent(s); } catch (_) { return null; }
}

/** Parses location.hash. Unknown screens fall back to Hoje with `notFound: true`; a bad slug is dropped. */
export function parseHash(hash) {
  const raw = String(hash || "").replace(/^#\/?/, "").split("?")[0];
  if (raw === "") return { name: DEFAULT_ROUTE, slug: null, section: null, notFound: false };
  const [first, ...rest] = raw.split("/");
  let name = first.toLowerCase();
  if (name === "infra-quotas") name = "infra"; // alias of the renamed page
  if (!ROUTES.includes(name)) return { name: DEFAULT_ROUTE, slug: null, section: null, notFound: true };
  let slug = null;
  let section = null;
  if (SLUG_ROUTES.includes(name) && rest[0]) {
    const s = decode(rest[0]);
    if (s !== null && SLUG.test(s)) slug = s;
  }
  if (name === "infra" || name === "conhecimento" || name === "notificacoes") {
    section = sectionFor(name, decode(rest[0]));
  }
  // #/portfolio/<slug>/<aba>: the tab needs a valid project slug.
  if (name === "portfolio" && slug) {
    section = sectionFor(name, decode(rest[1]));
  }
  // #/rotinas, #/rotinas/pipe (visão geral da pipe) e #/rotinas/<id> (a rotina; o id viaja em `slug`).
  if (name === "rotinas" && rest[0]) {
    const a = decode(rest[0]);
    if (a !== null && a.toLowerCase() === "pipe") section = "pipe";
    else if (a !== null && /^[0-9]{1,9}$/.test(a)) slug = a;
  }
  if (name === "agentes") {
    if (rest[0] && decode(rest[0]) === "agente") {
      // #/agentes/agente/<agente>: the agent travels in `slug`; an invalid one is dropped (the list opens).
      const a = rest[1] ? decode(rest[1]) : null;
      if (a !== null && SLUG.test(a)) { slug = a; section = "agente"; }
    } else {
      section = sectionFor(name, decode(rest[0]));
    }
  }
  // #/infra/quotas/<agent>: the agent detail page. The agent travels in `slug`; an invalid one is dropped (the list opens).
  if (name === "infra" && section === "quotas" && rest[1]) {
    const a = decode(rest[1]);
    if (a !== null && SLUG.test(a)) slug = a.toLowerCase();
  }
  return { name, slug, section, notFound: false };
}

/** The hash for a route ("#/portfolio/z-cockpit"). */
export function hashFor(name, slug) {
  return slug ? `#/${name}/${encodeURIComponent(slug)}` : `#/${name}`;
}

/** True when two parsed routes show the same page. The section is the tab, so another tab (or another slug) is another page. */
export function sameRoute(a, b) {
  return !!a && !!b && a.name === b.name && (a.slug || null) === (b.slug || null) && (a.section || null) === (b.section || null);
}
