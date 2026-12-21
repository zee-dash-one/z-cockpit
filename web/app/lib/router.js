// Hash router (pure). "#/hoje" -> { name: "hoje" }, "#/portfolio/z-cockpit" -> { name: "portfolio", slug: "z-cockpit" }.
import { sectionFor } from "./sections.js";

export const ROUTES = ["hoje", "portfolio", "agentes", "infra", "conhecimento", "config", "tarefas", "memoria", "prds", "bancos", "acessos", "rotinas", "scripts", "notificacoes", "9router"];
/** Screens that take a project slug after the name (#/portfolio/z-cockpit, #/prds/z-cockpit). */
export const SLUG_ROUTES = ["portfolio", "memoria", "prds"];
export const DEFAULT_ROUTE = "hoje";

const SLUG = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
const DOC_ID = /^[a-z0-9]+([.-][a-z0-9]+)*$/; // .docs node id (esquema.md), at most 80 chars
const ANCHOR = /^[\p{L}\p{N}_-]{1,120}$/u;

/** Query of a Conhecimento hash, validated; anything off the rules is dropped (the server validates again). */
function knowledgeParams(query) {
  const out = { projeto: null, secao: null, caminho: null, inteiro: null };
  const sp = new URLSearchParams(query);
  const projeto = sp.get("projeto") || sp.get("project");
  if (projeto && SLUG.test(projeto)) out.projeto = projeto;
  const secao = sp.get("secao");
  if (secao && ANCHOR.test(secao)) out.secao = secao;
  const caminho = sp.get("caminho");
  // only a relative .md path that never climbs; the server resolves it against its own index anyway
  // eslint-disable-next-line no-control-regex
  if (caminho && caminho.length <= 300 && /\.md$/i.test(caminho) && !caminho.startsWith("/") && !/[\u0000-\u001f\u007f\\]/.test(caminho) && !caminho.split("/").some((p) => p === ".." || p === "." || p === "")) out.caminho = caminho;
  if (sp.get("inteiro") === "1") out.inteiro = "1";
  return out;
}

/** decodeURIComponent that gives null on a malformed escape. */
function decode(s) {
  try { return decodeURIComponent(s); } catch (_) { return null; }
}

/** Parses location.hash. Unknown screens fall back to Hoje with `notFound: true`; a bad slug is dropped. */
export function parseHash(hash) {
  const full = String(hash || "").replace(/^#\/?/, "");
  const qAt = full.indexOf("?");
  const raw = qAt === -1 ? full : full.slice(0, qAt);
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
  let params;
  if (name === "infra" || name === "conhecimento" || name === "notificacoes" || name === "tarefas" || name === "9router") {
    section = sectionFor(name, decode(rest[0]));
  }
  // #/conhecimento/<id>?projeto=&secao=&inteiro=1, #/conhecimento?caminho=<.md>: a node (or path doc) of the docs tree.
  if (name === "conhecimento") {
    if (section === null && rest[0]) {
      const id = decode(rest[0]);
      if (id !== null && id.length <= 80 && DOC_ID.test(id.toLowerCase())) slug = id.toLowerCase();
    }
    params = knowledgeParams(qAt === -1 ? "" : full.slice(qAt + 1));
  }
  // #/tarefas?q=<código>: a link to one task (the list opens already searching for it).
  if (name === "tarefas") {
    const q = new URLSearchParams(qAt === -1 ? "" : full.slice(qAt + 1)).get("q");
    if (q && q.length <= 80 && /^[\w#./ -]+$/.test(q)) params = { q };
  }
  if (name === "scripts") {
    const q = new URLSearchParams(qAt === -1 ? "" : full.slice(qAt + 1)).get("q");
    if (q && q.length < 4096 && !/[\u0000-\u001f\u007f]/.test(q)) params = { q };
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
  return params ? { name, slug, section, notFound: false, params } : { name, slug, section, notFound: false };
}

/** The hash for a route ("#/portfolio/z-cockpit"). */
export function hashFor(name, slug) {
  return slug ? `#/${name}/${encodeURIComponent(slug)}` : `#/${name}`;
}

/** True when two parsed routes show the same page. The section is the tab, so another tab (or another slug) is another page. */
export function sameRoute(a, b) {
  return !!a && !!b && a.name === b.name && (a.slug || null) === (b.slug || null) && (a.section || null) === (b.section || null)
    && JSON.stringify(a.params || null) === JSON.stringify(b.params || null);
}
