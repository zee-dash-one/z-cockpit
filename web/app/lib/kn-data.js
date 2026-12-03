// Pure helpers for the Conhecimento screen (levels tree, tokens, deep links, loading). No DOM.
// Contract: .docs/api/conhecimento.md. Reads are open: nothing here sends credentials or writes.

export const DEFAULT_PROJECT = "z-cockpit";
export const BIG_DOC_TOKENS = 3000; // consumo.md: "doc inteiro só se for pequeno (até uns 3 mil tokens)"
export const ID_RE = /^[a-z0-9]+([.-][a-z0-9]+)*$/;
export const ANCHOR_RE = /^[\p{L}\p{N}_-]{1,120}$/u;
export const TAG_RE = /^[a-z0-9][a-z0-9-]{0,31}$/;
const PROJECT_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;

export const KIND_WORD = { index: "índice", guide: "guia", reference: "referência", decision: "decisão", runbook: "runbook", plan: "plano" };
export const STATUS_WORD = { draft: "rascunho", deprecated: "obsoleto", stable: "estável" };
const KIND_ICON = { index: "M4 6h16M4 12h16M4 18h10", guide: "M5 4h10a4 4 0 0 1 4 4v12H9a4 4 0 0 1-4-4z", reference: "M6 4h12v16H6zM9 9h6M9 13h6", decision: "M12 4v16M6 8l6-4 6 4M6 16l6 4 6-4", runbook: "M5 5l5 7-5 7M12 19h7", plan: "M5 5h14v14H5zM5 10h14M10 10v9" };
export const kindIcon = (kind) => KIND_ICON[kind] || KIND_ICON.reference;

// ---------------------------------------------------------------- tokens

/** "420 tok", "1,2k tok", "12k tok"; null/NaN -> "sem estimativa". */
export function tokensText(n) {
  if (typeof n !== "number" || !Number.isFinite(n) || n < 0) return "sem estimativa";
  if (n < 1000) return `${Math.round(n)} tok`;
  if (n < 10_000) return `${(n / 1000).toFixed(1).replace(".", ",")}k tok`;
  return `${Math.round(n / 1000)}k tok`;
}

/** Tokens of a node plus all its descendants (the weight of the branch). */
export function branchTokens(node) {
  if (!node) return 0;
  let sum = Number.isFinite(node.tokens) ? node.tokens : 0;
  for (const c of node.children || []) sum += branchTokens(c);
  return sum;
}

/** How many nodes the branch holds, itself included. */
export function branchCount(node) {
  if (!node) return 0;
  let n = 1;
  for (const c of node.children || []) n += branchCount(c);
  return n;
}

/** True when the node says it has children the response did not carry (depth cut). */
export const isCut = (node) => !!node && (node.children_count || 0) > (node.children || []).length;

const byTitle = (a, b) => String(a.title || a.id || a.path || "").localeCompare(String(b.title || b.id || b.path || ""), "pt");

/** Children in the order of the parent's links ("ordem") or heaviest branch first ("peso"). Never mutates. */
export function sortNodes(nodes, mode = "ordem") {
  const list = (nodes || []).slice();
  if (mode === "peso") return list.sort((a, b) => branchTokens(b) - branchTokens(a) || byTitle(a, b));
  return list;
}

/** Orphans and legacy docs have no link order: alphabetical. */
export const sortLoose = (list) => (list || []).slice().sort(byTitle);

/** A node is flagged when it is not the normal stable state (draft, deprecated) or has validator issues. */
export const isFlagged = (node) => !!node && (node.status === "draft" || node.status === "deprecated");

// ---------------------------------------------------------------- tree queries

/** { byId, byPath, parentOf } over root + orphans (children nested). */
export function indexTree(tree) {
  const byId = new Map();
  const byPath = new Map();
  const parentOf = new Map();
  const walk = (node, parent) => {
    if (!node || !node.id) return;
    byId.set(node.id, node);
    if (node.path) byPath.set(node.path, node);
    if (parent) parentOf.set(node.id, parent.id);
    for (const c of node.children || []) walk(c, node);
  };
  if (tree) {
    walk(tree.root, null);
    for (const o of tree.orphans || []) walk(o, null);
  }
  return { byId, byPath, parentOf };
}

/** Chain root -> ... -> node for the breadcrumb (nodes). Empty when the id is not in the tree. */
export function breadcrumb(index, id) {
  const chain = [];
  let cur = id;
  const seen = new Set();
  while (cur && index.byId.has(cur) && !seen.has(cur)) {
    seen.add(cur);
    chain.unshift(index.byId.get(cur));
    cur = index.parentOf.get(cur);
  }
  return chain;
}

/** Tags in the tree: [{ tag, count }] by count desc then name. */
export function collectTags(tree) {
  const counts = new Map();
  const add = (n) => {
    for (const t of n.tags || []) if (typeof t === "string" && t) counts.set(t, (counts.get(t) || 0) + 1);
    for (const c of n.children || []) add(c);
  };
  if (tree && tree.root) add(tree.root);
  for (const o of (tree && tree.orphans) || []) add(o);
  return [...counts].map(([tag, count]) => ({ tag, count })).sort((a, b) => b.count - a.count || a.tag.localeCompare(b.tag));
}

/** Projects with docs, from `tree?depth=0`: [{ project, count, tokens }] by name. */
export function projectOptions(resp) {
  return ((resp && resp.projects) || []).filter((p) => p && p.project)
    .map((p) => ({ project: p.project, count: p.count || 0, tokens: p.tokens_total || 0 }))
    .sort((a, b) => a.project.localeCompare(b.project));
}

/** The project to show: the wanted one if it exists, else z-cockpit, else the first. */
export function pickProject(options, wanted) {
  const names = options.map((o) => o.project);
  if (wanted && names.includes(wanted)) return wanted;
  if (names.includes(DEFAULT_PROJECT)) return DEFAULT_PROJECT;
  return names[0] || wanted || DEFAULT_PROJECT;
}

/** Open/closed state of the tree: root and the ancestors of the current node open, the rest as remembered. */
export function initialOpen(index, id, remembered) {
  const open = new Set(remembered || []);
  for (const n of breadcrumb(index, id)) open.add(n.id);
  return open;
}

// ---------------------------------------------------------------- toc

/** The block to open first: "Contexto"/"Context" (or TL;DR), else the first level-2 section, else the first. null without toc. */
export function defaultAnchor(toc) {
  const list = Array.isArray(toc) ? toc : [];
  if (!list.length) return null;
  const ctx = list.find((s) => s.anchor === "contexto" || s.anchor === "context") || list.find((s) => /^(contexto?|tl;?dr)\b/i.test(s.title || ""));
  if (ctx) return ctx.anchor;
  return (list.find((s) => s.level === 2) || list[0]).anchor;
}

// ---------------------------------------------------------------- routes and links

/** Hash for a node ("#/conhecimento/<id>?projeto=..&secao=..") or a path doc ("#/conhecimento?caminho=..."). */
export function docHash({ id, path, project, secao, inteiro } = {}) {
  const q = new URLSearchParams();
  if (path && !id) q.set("caminho", path);
  if (project && project !== DEFAULT_PROJECT) q.set("projeto", project);
  if (secao) q.set("secao", secao);
  if (inteiro) q.set("inteiro", "1");
  const qs = q.toString();
  const base = id ? `#/conhecimento/${encodeURIComponent(id)}` : "#/conhecimento";
  return qs ? `${base}?${qs}` : base;
}

/** The knowledge request of a parsed route: { project, id, path, secao, inteiro } (all already validated by the router). */
export function requestOf(route) {
  const params = (route && route.params) || {};
  return {
    project: params.projeto || DEFAULT_PROJECT,
    id: route && ID_RE.test(route.slug || "") ? route.slug : null,
    path: params.caminho || null,
    secao: params.secao || null,
    inteiro: params.inteiro === "1",
  };
}

/** Normalises a relative path against the directory of `fromPath`; null when it climbs out of the project or is not clean. */
export function resolvePath(fromPath, rel) {
  if (typeof rel !== "string" || /[\u0000-\u001f\u007f\\]/.test(rel) || rel.startsWith("/")) return null;
  const base = String(fromPath || "").split("/").slice(0, -1);
  const out = [];
  for (const seg of [...base, ...rel.split("/")]) {
    if (seg === "" || seg === ".") continue;
    if (seg === "..") { if (!out.length) return null; out.pop(); continue; }
    out.push(seg);
  }
  if (!out.length) return null;
  return out.join("/");
}

/**
 * Link policy for the reader. `href` is a Markdown destination; returns { href, external } or null (shown as plain text).
 * ctx: { index (indexTree), project, fromPath, fromId }.
 *  - http(s): external (opened with rel noopener noreferrer nofollow)
 *  - any other scheme (javascript:, data:, vbscript:, file:, mailto:...) and "//host": dropped
 *  - "#anchor": a section of the current node
 *  - a node id (optionally #anchor) or a relative .md path that stays inside the project: internal
 *  - ".." that leaves the project, absolute paths, control characters, non-.md files: dropped
 */
export function resolveDocLink(raw, ctx = {}) {
  if (typeof raw !== "string") return null;
  const href = raw.trim();
  if (!href || href.length > 600 || /[\u0000-\u001f\u007f]/.test(href)) return null;
  const compact = href.replace(/\s/g, "");
  const scheme = /^([^/?#]*?):/.exec(compact);
  if (scheme) {
    if (!/^https?$/i.test(scheme[1])) return null;
    try {
      const u = new URL(href);
      if (!/^https?:$/.test(u.protocol) || u.username || u.password) return null;
      return { href: u.href, external: true };
    } catch (_) { return null; }
  }
  if (href.startsWith("//") || href.startsWith("/") || href.includes("\\")) return null;
  const hash = href.indexOf("#");
  const target = hash === -1 ? href : href.slice(0, hash);
  let anchor = hash === -1 ? null : href.slice(hash + 1);
  if (anchor !== null) { try { anchor = decodeURIComponent(anchor); } catch (_) { return null; } if (anchor && !ANCHOR_RE.test(anchor)) return null; }
  const project = ctx.project || DEFAULT_PROJECT;
  const index = ctx.index || { byId: new Map(), byPath: new Map() };
  if (target === "") {
    if (!anchor || !ctx.fromId) return null;
    return { href: docHash({ id: ctx.fromId, project, secao: anchor }), external: false };
  }
  if (index.byId.has(target)) return { href: docHash({ id: target, project, secao: anchor || null }), external: false };
  let rel = target;
  try { rel = decodeURIComponent(target); } catch (_) { return null; }
  if (!/\.md$/i.test(rel)) return null;
  const path = resolvePath(ctx.fromPath || "", rel);
  if (!path) return null;
  const node = index.byPath.get(path);
  if (node) return { href: docHash({ id: node.id, project, secao: anchor || null }), external: false };
  return { href: docHash({ path, project, secao: anchor || null }), external: false };
}

// ---------------------------------------------------------------- API paths and loading

const q = (obj) => { const p = new URLSearchParams(); for (const [k, v] of Object.entries(obj)) if (v !== null && v !== undefined && v !== "") p.set(k, String(v)); return p.toString(); };

export const treePath = (project, depth) => `knowledge/tree?${q({ project, depth })}`;
export const docPath = ({ project, id, path }, extra = {}) => (id
  ? `knowledge/doc/${encodeURIComponent(id)}?${q({ project, ...extra })}`
  : `knowledge/doc?${q({ project, path, ...extra })}`);

/** Valid tags only (the server answers 422 to the rest); at most 8. */
export const cleanTags = (tags) => [...new Set((tags || []).filter((t) => TAG_RE.test(t)))].slice(0, 8);

export function searchPath({ text, tags, project, limit = 50 }) {
  const p = new URLSearchParams();
  const t = String(text || "").trim().slice(0, 100);
  if (t) p.set("q", t);
  for (const tag of cleanTags(tags)) p.append("tag", tag);
  if (project) p.set("project", project);
  p.set("limit", String(limit));
  return `knowledge/search?${p}`;
}

/** What `GET /search` accepts needs q or a tag; otherwise there is nothing to ask. */
export const canSearch = (text, tags) => String(text || "").trim() !== "" || cleanTags(tags).length > 0;

/**
 * Loads a document in levels: the map (toc) first, then only the chosen section (default: Contexto).
 * `get(path)` is the api reader. A failing section keeps the map: { meta, section, content, error }.
 */
export async function loadDoc(get, req) {
  const base = { project: req.project, id: req.id, path: req.path };
  const meta = await get(docPath(base, { toc: 1 }));
  const toc = Array.isArray(meta.toc) ? meta.toc : [];
  if (req.inteiro || !toc.length) {
    const whole = await get(docPath(base));
    return { meta, toc, section: null, whole: true, content: whole.content || "", contentTokens: whole.content_tokens ?? meta.tokens, error: null };
  }
  const anchor = req.secao || defaultAnchor(toc);
  try {
    const part = await get(docPath(base, { section: anchor }));
    return { meta, toc, section: anchor, whole: false, content: part.content || "", contentTokens: part.content_tokens ?? null, error: null };
  } catch (err) {
    return { meta, toc, section: anchor, whole: false, content: "", contentTokens: null, error: err };
  }
}
