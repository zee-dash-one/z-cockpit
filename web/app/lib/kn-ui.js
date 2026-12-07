// DOM builders for the Conhecimento screen: levels tree, search, node reader, "Como consumir".
// Everything from the API goes through h() (text nodes and attribute values only); Markdown goes through md.js.
import { h, icon } from "./dom.js";
import { alertBox, empty } from "./ui.js";
import { status } from "./status-ui.js";
import { errorMessage } from "./errors.js";
import { dateTimeText, sizeText } from "./format.js";
import { renderMarkdown } from "./md.js";
import { writeBar } from "./kn-edit-ui.js";
import {
  tokensText, branchTokens, branchCount, isCut, sortNodes, sortLoose, isFlagged, KIND_WORD, STATUS_WORD,
  breadcrumb, docHash, resolveDocLink, BIG_DOC_TOKENS, canSearch,
} from "./kn-data.js";

const CHEVRON = "M9 6l6 6-6 6";
const kindWord = (k) => KIND_WORD[k] || k || "nó";

/** Status mark: only draft/deprecated are shown (stable is the normal state, no noise). */
export function statusMark(node) {
  if (!isFlagged(node)) return null;
  return status({ kind: node.status === "deprecated" ? "stale" : "warn", words: STATUS_WORD[node.status], showAge: false });
}

function tokenCost(node) {
  const own = tokensText(node.tokens);
  const total = branchTokens(node);
  const many = (node.children || []).length > 0 || isCut(node);
  const label = many ? `${own} · ramo ${tokensText(total)}${isCut(node) ? "+" : ""}` : own;
  const title = many ? `este nó: ${own}; ele e os filhos (${branchCount(node)} nós): ${tokensText(total)}` : `custo estimado de ler o nó inteiro: ${own}`;
  return h("span", { class: "app-sub app-kn-cost", title }, label);
}

// ---------------------------------------------------------------- tree

/** The "⋯" menu: everything that is not needed at a glance, one click away. */
export function moreMenu(label, ...content) {
  return h("details", { class: "app-kn-more" },
    h("summary", { "aria-label": label, title: label }, "⋯"),
    h("div", { class: "app-kn-more__body z-stack z-gap-2" }, content));
}

function nodeMenu(node, opts, depth) {
  const facts = [kindWord(node.kind), tokenCost(node), node.path ? h("code", { class: "app-break" }, node.path) : null,
    (node.tags || []).length ? h("span", { class: "app-sub" }, node.tags.map((t) => `#${t}`).join(" ")) : null];
  const act = (label, mode) => {
    const b = h("button", { type: "button", class: "z-btn z-btn--sm" }, label);
    b.addEventListener("click", () => opts.onAction(node.id, mode));
    return b;
  };
  // the root is never moved nor deleted
  const actions = opts.onAction && depth > 0 ? h("div", { class: "app-actions" }, act("Mover ou renomear", "move"), act("Excluir", "delete")) : null;
  return moreMenu(`Mais sobre ${node.title || node.id}`, facts, actions);
}

/**
 * One tree node. opts: { project, currentId, open (Set of ids), onToggle(id, isOpen), onAction(id, mode), mode }.
 * A node with children is a <details> (collapsible); a leaf is a plain row. The current node is aria-current.
 * At a glance: title, what needs attention, how many children and a two-line summary. The rest is in the "⋯" menu.
 */
export function treeNode(node, opts, depth = 0) {
  const href = docHash({ id: node.id, project: opts.project });
  const cur = node.id === opts.currentId;
  const kids = sortNodes(node.children, opts.mode);
  const many = kids.length || node.children_count || 0;
  const issues = node.issues > 0 ? h("span", { class: "app-sub", title: "avisos do zk validate" }, `${node.issues} aviso${node.issues === 1 ? "" : "s"}`) : null;
  const rowKids = (chevron) => [
    chevron,
    h("a", { class: "app-kn-title app-break", href, "aria-current": cur ? "page" : null, "data-flag": isFlagged(node) ? node.status : null }, node.title || node.id),
    statusMark(node), issues,
    many ? h("span", { class: "app-sub app-kn-count" }, `${many} doc${many === 1 ? "" : "s"}`) : null,
  ];
  const summary = node.summary ? h("p", { class: "app-sub app-kn-sum app-clamp" }, node.summary) : null;
  const li = (...body) => h("li", { class: "app-kn-node", "data-depth": String(depth) }, nodeMenu(node, opts, depth), body);
  if (!kids.length && !isCut(node)) {
    return li(h("div", { class: "app-kn-row" }, rowKids(h("span", { class: "app-kn-pad" }))), summary);
  }
  const det = h("details", { class: "app-kn-det", open: opts.open && opts.open.has(node.id) },
    h("summary", { class: "app-kn-row", "aria-label": `${node.title || node.id}: ${many} filhos` }, rowKids(icon(CHEVRON)), summary),
    kids.length ? h("ul", { class: "app-kn-list" }, kids.map((c) => treeNode(c, opts, depth + 1))) : h("p", { class: "app-sub" }, `${node.children_count} filhos (abra o nó para ver).`));
  if (opts.onToggle) det.addEventListener("toggle", () => opts.onToggle(node.id, det.open === true || det.hasAttribute?.("open")));
  return li(det);
}

/** Loose docs (orphans / legacy) are listed flat, alphabetically, and flagged. */
function looseGroup(title, hint, items, render) {
  if (!items.length) return null;
  return h("section", { class: "app-kn-loose" }, h("h3", { class: "app-kn-h" }, `${title} (${items.length})`), h("p", { class: "app-sub" }, hint), h("ul", { class: "app-kn-list" }, items.map(render)));
}

/** The whole tree of a project: root -> areas -> nodes, then orphans and legacy docs. */
export function treeView(proj, opts) {
  if (!proj || (!proj.root && !(proj.orphans || []).length && !(proj.legacy || []).length)) return emptyProject(proj && proj.project);
  const o = { ...opts, project: proj.project };
  const rootKids = proj.root ? [treeNode(proj.root, { ...o, open: new Set([...(o.open || []), proj.root.id]) })] : [];
  const orphans = looseGroup("Fora da árvore", "Nós cujo pai não existe: ligue-os a um pai (veja `zk validate`).", sortLoose(proj.orphans),
    (n) => treeNode(n, o, 1));
  const legacy = looseGroup("Legados", "Docs sem front matter: leia o mapa de seções primeiro (`zk show <arquivo> --toc`).", sortLoose(proj.legacy),
    (d) => h("li", { class: "app-kn-node" }, moreMenu(`Mais sobre ${d.title || d.path}`, h("code", { class: "app-break" }, d.path), h("span", { class: "app-sub" }, tokensText(d.tokens))),
      h("div", { class: "app-kn-row" }, h("span", { class: "app-kn-pad" }),
      h("a", { class: "app-kn-title app-break", href: docHash({ path: d.path, project: proj.project }), "data-flag": "legacy" }, d.title || d.path),
      status({ kind: "stale", words: "legado", showAge: false }))));
  return h("div", { class: "app-kn-tree" }, rootKids.length ? h("ul", { class: "app-kn-list app-kn-list--root" }, rootKids) : null, orphans, legacy);
}

export function emptyProject(project) {
  return h("div", { class: "app-kn-empty" }, empty(`${project ? `O projeto ${project} ainda não` : "Este projeto ainda não"} tem documentação em níveis.`),
    h("p", { class: "app-sub" }, "Crie `.docs/INDEX.md` com front matter (id, title, summary, kind, tags, status, updated) e rode `python3 zk build`. O indexador lê a pasta a cada hora. Formato em esquema.md."));
}

// ---------------------------------------------------------------- search

function resultItem(r, project) {
  const href = docHash({ id: r.id, path: r.id ? null : r.path, project: r.project || project });
  const secs = (r.sections || []).slice(0, 5);
  return h("li", { class: "app-kn-hit" },
    h("div", { class: "app-row" },
      h("a", { class: "app-kn-title app-break", href }, r.title || r.id || r.path),
      h("span", { class: "app-sub" }, r.id ? kindWord(r.kind) : "legado"), statusMark(r),
      h("span", { class: "app-grow" }), h("span", { class: "app-sub app-kn-cost" }, tokensText(r.tokens))),
    r.summary ? h("p", { class: "app-sub app-kn-sum" }, r.summary) : null,
    secs.length ? h("p", { class: "app-sub" }, "seções: ", secs.map((s, i) => [i ? " · " : "", h("a", { href: docHash({ id: r.id, path: r.id ? null : r.path, project: r.project || project, secao: s.anchor }) }, `${s.title} (${tokensText(s.tokens)})`)])) : null,
    (r.tags || []).length ? h("p", { class: "app-sub" }, (r.tags || []).map((t) => `#${t}`).join(" ")) : null);
}

/** Results of GET /search: count, hits (title, kind, tokens, summary, matching sections). */
export function searchResults(resp, project) {
  const list = (resp && resp.results) || [];
  if (!list.length) return empty("Nada encontrado. Tente menos palavras ou tire uma tag (a busca exige todas).");
  return h("div", { class: "z-stack z-gap-2" },
    h("p", { class: "app-sub" }, `${resp.count} de ${resp.total} resultados`),
    h("ul", { class: "app-items" }, list.map((r) => resultItem(r, project))));
}

/**
 * Search box + clickable tags. `state` = { text, tags: Set } survives redraws (kept by the view);
 * `search({text, tags})` -> Promise of the API response. Typing waits `delay` ms; Enter and the button search now.
 * Returns { node, run }. A stale answer never overwrites a newer one.
 */
export function searchPanel({ state, tags, project, search, delay = 300, id = "kn-q" }) {
  const results = h("div", { class: "app-kn-results", "aria-live": "polite" });
  let seq = 0;
  let timer = null;
  const input = h("input", { id, type: "search", class: "z-input", value: state.text, placeholder: "buscar por texto (id, título, resumo, seção)", maxlength: "100", autocomplete: "off" });
  const tagBox = h("div", { class: "app-kn-tags", role: "group", "aria-label": "Filtrar por tag" });

  const paintTags = () => tagBox.replaceChildren(...tags.slice(0, 40).map(({ tag, count }) => {
    const on = state.tags.has(tag);
    const b = h("button", { type: "button", class: "app-kn-tag", "aria-pressed": on ? "true" : "false", title: `${count} nós` }, `#${tag}`);
    b.addEventListener("click", () => { if (state.tags.has(tag)) state.tags.delete(tag); else state.tags.add(tag); paintTags(); run(); });
    return b;
  }));

  async function run() {
    clearTimeout(timer);
    const mine = ++seq;
    if (!canSearch(state.text, [...state.tags])) { results.replaceChildren(); return null; }
    results.replaceChildren(h("p", { class: "app-sub", role: "status" }, "Buscando..."));
    try {
      const resp = await search({ text: state.text, tags: [...state.tags] });
      if (mine !== seq) return null;
      results.replaceChildren(searchResults(resp, project));
      return resp;
    } catch (err) {
      if (mine === seq) results.replaceChildren(alertBox("fail", "Busca indisponível", errorMessage(err)));
      return null;
    }
  }

  input.addEventListener("input", () => { state.text = input.value; clearTimeout(timer); timer = setTimeout(run, delay); });
  const clear = h("button", { type: "button", class: "z-btn z-btn--sm" }, "Limpar");
  clear.addEventListener("click", () => { state.text = ""; state.tags.clear(); input.value = ""; paintTags(); run(); });
  const form = h("form", { class: "app-kn-form", role: "search", "aria-label": "Buscar na documentação" },
    h("label", { class: "z-field__label", for: id }, "Buscar"), input, h("button", { type: "submit", class: "z-btn z-btn--sm z-btn--primary" }, "Buscar"), clear);
  form.addEventListener("submit", (ev) => { if (ev && ev.preventDefault) ev.preventDefault(); run(); });
  paintTags();
  const node = h("div", { class: "app-kn-search z-stack z-gap-2" }, form, tags.length ? h("details", { class: "app-kn-tagbox", open: state.tags.size > 0 }, h("summary", null, "⋯ filtrar por tag"), tagBox) : null, results);
  return { node, run };
}

// ---------------------------------------------------------------- reader

function crumbs(index, doc, req) {
  const chain = doc.meta.id ? breadcrumb(index, doc.meta.id) : [];
  const items = [h("li", null, h("a", { href: "#/conhecimento" }, "Documentação"))];
  if (!chain.length) items.push(h("li", { "aria-current": "page" }, doc.meta.title || doc.meta.path || doc.meta.id));
  for (const n of chain) {
    const last = n.id === doc.meta.id;
    items.push(h("li", { "aria-current": last ? "page" : null }, last ? n.title || n.id : h("a", { href: docHash({ id: n.id, project: req.project }) }, n.title || n.id)));
  }
  return h("nav", { class: "app-kn-crumbs", "aria-label": "Caminho" }, h("ol", null, items));
}

function metaList(meta, index, req) {
  const parentNode = meta.parent && index.byId.get(meta.parent);
  const rows = [
    ["id", meta.id ? h("code", null, meta.id) : "(sem id: doc legado)"],
    ["caminho", h("code", null, meta.path || "")],
    meta.parent ? ["pai", parentNode ? h("a", { href: docHash({ id: meta.parent, project: req.project }) }, parentNode.title || meta.parent) : h("code", null, meta.parent)] : null,
    (meta.tags || []).length ? ["tags", (meta.tags || []).map((t) => `#${t}`).join(" ")] : null,
    ["status", STATUS_WORD[meta.status] || meta.status || (meta.id ? "sem dado" : "legado")],
    meta.updated ? ["atualizado", meta.updated] : (meta.mtime ? ["modificado", dateTimeText(meta.mtime)] : null),
    ["tamanho", `${sizeText(meta.bytes)} · ${tokensText(meta.tokens)}`],
  ].filter(Boolean);
  return h("dl", { class: "app-kn-meta" }, rows.map(([k, v]) => h("div", null, h("dt", null, k), h("dd", { class: "app-break" }, v))));
}

function tocList(doc, req) {
  if (!doc.toc.length) return h("p", { class: "app-sub" }, "Este documento não tem seções: ele é lido inteiro.");
  return h("ol", { class: "app-kn-toc" }, doc.toc.map((s) => h("li", { style: { "--kn-level": String(Math.max(0, (s.level || 2) - 2)) } },
    h("a", { href: docHash({ id: doc.meta.id, path: doc.meta.id ? null : doc.meta.path, project: req.project, secao: s.anchor }), "aria-current": s.anchor === doc.section ? "true" : null }, s.title),
    h("span", { class: "app-sub app-kn-cost" }, tokensText(s.tokens)),
    s.summary ? h("span", { class: "app-sub app-kn-toc-sum" }, s.summary) : null)));
}

function childrenList(node, req) {
  const kids = (node && node.children) || [];
  if (!kids.length) return null;
  return h("section", { class: "app-kn-children" }, h("h3", { class: "app-kn-h" }, `Filhos (${kids.length})`),
    h("ul", { class: "app-items" }, kids.map((c) => h("li", null,
      h("div", { class: "app-row" }, h("a", { class: "app-kn-title app-break", href: docHash({ id: c.id, project: req.project }) }, c.title || c.id),
        h("span", { class: "app-sub" }, kindWord(c.kind)), statusMark(c), h("span", { class: "app-grow" }), tokenCost(c)),
      c.summary ? h("p", { class: "app-sub app-kn-sum" }, c.summary) : null))));
}

/**
 * The node reader. `doc` = result of kn-data.loadDoc; `index` = indexTree of the project; `req` = requestOf(route);
 * `write` = { access, actions } for the management buttons (kn-edit-ui.writeBar), omitted = read only.
 * Shows metadata, the section map, only the chosen section (default Contexto), "ver documento inteiro" with the token cost,
 * breadcrumb and the children with their summaries.
 */
export function reader({ doc, index, req, write = null }) {
  const meta = doc.meta;
  const node = meta.id ? index.byId.get(meta.id) : null;
  const linkCtx = { index, project: req.project, fromPath: meta.path, fromId: meta.id };
  const wholeHref = docHash({ id: meta.id, path: meta.id ? null : meta.path, project: req.project, inteiro: true });
  const sectionHref = docHash({ id: meta.id, path: meta.id ? null : meta.path, project: req.project });
  const big = (meta.tokens || 0) >= BIG_DOC_TOKENS;
  const current = doc.toc.find((s) => s.anchor === doc.section);

  const controls = doc.whole
    ? (doc.toc.length ? h("a", { class: "z-btn z-btn--sm", href: sectionHref }, "Voltar ao bloco Contexto") : null)
    : (doc.toc.length ? h("div", { class: "app-row" },
      h("a", { class: "z-btn z-btn--sm", href: wholeHref, title: `lê o documento todo: ${tokensText(meta.tokens)}` }, `Ver documento inteiro (${tokensText(meta.tokens)})`),
      big ? h("span", { class: "app-sub", role: "note" }, `Documento grande: prefira uma seção (${current ? tokensText(current.tokens) : "veja o mapa"}).`) : null) : null);

  const contentHead = h("p", { class: "app-sub" }, doc.whole ? `Documento inteiro · ${tokensText(doc.contentTokens)}`
    : `Seção ${current ? `“${current.title}”` : doc.section ? `#${doc.section}` : ""} · ${tokensText(doc.contentTokens ?? (current && current.tokens))}`);

  const body = doc.error
    ? alertBox("fail", "Seção indisponível", errorMessage(doc.error))
    : doc.content.trim() === "" ? empty("Seção sem conteúdo.") : renderMarkdown(doc.content, { link: (href) => resolveDocLink(href, linkCtx) });

  return h("article", { class: "app-kn-reader z-stack z-gap-3", "aria-labelledby": "kn-title" },
    crumbs(index, doc, req),
    h("header", { class: "z-stack z-gap-2" },
      h("div", { class: "app-row" }, h("h2", { id: "kn-title", class: "app-kn-doc-title app-break" }, meta.title || meta.id || meta.path), statusMark(meta), h("span", { class: "app-sub" }, kindWord(meta.kind)),
        h("span", { class: "app-grow" })),
      write ? writeBar({ access: write.access, actions: write.actions, isRoot: !!node && !index.parentOf.has(meta.id) && meta.path === ".docs/INDEX.md", legacy: !meta.id, readOnly: meta.writable === false || (!!meta.path && !meta.path.startsWith(".docs/")) }) : null,
      meta.summary ? h("p", { class: "app-kn-lead" }, meta.summary) : null),
    meta.stale_index ? alertBox("warn", "Índice desatualizado", "O arquivo mudou desde a última coleta; o conteúdo mostrado é o do disco, os metadados podem estar atrasados.") : null,
    metaList(meta, index, req),
    (meta.issues || []).length ? h("details", { class: "app-kn-issues" }, h("summary", null, `${meta.issues.length} aviso${meta.issues.length === 1 ? "" : "s"} do validador`),
      h("ul", null, meta.issues.map((i) => h("li", { class: "app-sub" }, `${i.level || ""} ${i.code || ""}: ${i.msg || ""}`)))) : null,
    h("section", null, h("h3", { class: "app-kn-h" }, "Mapa de seções"), tocList(doc, req)),
    controls,
    h("section", { class: "app-kn-content" }, contentHead, body),
    childrenList(node, req));
}

// ---------------------------------------------------------------- how to consume

const CMDS = [
  ["python3 zk tree --summary", "1. o mapa: áreas e nós com summary e tokens"],
  ["python3 zk find --tag <tag>   (ou --q \"palavras\" --sections)", "2. candidatos por tag ou texto"],
  ["python3 zk show <id> --toc", "3. o mapa de seções do nó, com tokens"],
  ["python3 zk show <id>#<âncora>", "4. só a seção que você precisa"],
];

/** Collapsible "Como consumir": the 4 zk commands and the principle of levels (from consumo.md). */
export function consumePanel({ open = false, onToggle } = {}) {
  const det = h("details", { class: "app-kn-consume", open },
    h("summary", null, "Como consumir esta documentação"),
    h("div", { class: "app-kn-consume__body z-stack z-gap-2" },
      h("p", null, "Nunca carregue a pasta inteira: desça um nível por vez e só quando o resumo ou as tags disserem que o assunto está ali. Raiz, área, nó, seção: cada passo mostra o custo em tokens antes de você abrir o próximo."),
      h("ul", { class: "app-items" }, CMDS.map(([cmd, what]) => h("li", null, h("code", { class: "app-cmd" }, cmd), h("span", { class: "app-sub" }, what)))),
      h("p", { class: "app-sub" }, "Doc inteiro só se for pequeno (até uns 3 mil tokens) e você precisar de tudo. Doc legado (sem front matter): sempre `--toc` primeiro. Aqui na tela é o mesmo caminho: árvore, mapa de seções, uma seção por vez.")));
  if (onToggle) det.addEventListener("toggle", () => onToggle(det.open === true || det.hasAttribute?.("open")));
  return det;
}
