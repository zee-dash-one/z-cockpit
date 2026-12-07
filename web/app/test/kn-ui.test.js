import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { treeView, searchPanel, searchResults, reader, consumePanel, statusMark } from "../lib/kn-ui.js";
import { indexTree, collectTags } from "../lib/kn-data.js";
import { byTag, byClass, hrefs, all } from "./kn-helpers.js";

beforeEach(() => installFakeDom());

const mk = (id, title, tokens, extra = {}) => ({ id, path: `.docs/${id}.md`, title, summary: `resumo de ${title}`, kind: "reference", status: "stable", tags: [], tokens, issues: 0, children: [], children_count: (extra.children || []).length, ...extra });
const PROJ = {
  project: "z-cockpit", count: 4, tokens_total: 3300,
  root: mk("c", "Raiz", 700, { kind: "index", children: [
    mk("c.leve", "Área leve", 100, { kind: "index", status: "draft", children: [mk("c.leve.f", "Folha", 50)] }),
    mk("c.pesada", "Área pesada", 2000, { kind: "index", children: [mk("c.pesada.g", "Filha", 450, { status: "deprecated", issues: 2 })] }),
  ] }),
  orphans: [mk("c.solto", "Solto", 9)],
  legacy: [{ path: "legado.md", title: "Doc legado", bytes: 100, tokens: 30 }, { path: "antigo.md", title: "Antigo", bytes: 10, tokens: 3 }],
};
const text = (n) => n.textContent;
const titles = (n) => byClass(n, "app-kn-title").map(text);

test("treeView: one clean line per node; kind, tokens and path live inside the ⋯ menu", () => {
  const t = treeView(PROJ, { currentId: null, open: new Set(), mode: "ordem" });
  assert.deepEqual(titles(t).slice(0, 5), ["Raiz", "Área leve", "Folha", "Área pesada", "Filha"]);
  const menus = byClass(t, "app-kn-more");
  assert.ok(menus.length >= 5);
  for (const m of menus) assert.equal(m.getAttribute("open"), null); // closed until asked
  const outside = byClass(t, "app-kn-row").map((row) => text(row).replace(byClass(row, "app-kn-more").map(text).join(""), "")).join(" ");
  assert.ok(!/ tok|índice|referência|\.docs/.test(outside), outside);
  const first = text(menus[0]);
  for (const piece of ["índice", "700 tok · ramo 3,3k tok", ".docs/c.md"]) assert.ok(first.includes(piece), piece);
  assert.ok(text(t).includes("2 docs")); // root shows how many direct children
});

test("treeView: the ⋯ menu offers move and delete only when the session may write", () => {
  const calls = [];
  const t = treeView(PROJ, { open: new Set(), mode: "ordem", onAction: (id, mode) => calls.push([id, mode]) });
  const buttons = byTag(t, "button").filter((b) => text(b) === "Excluir");
  assert.ok(buttons.length > 0);
  buttons[0].dispatch("click");
  assert.deepEqual(calls[0], ["c.leve", "delete"]); // never offered on the root
  const ro = treeView(PROJ, { open: new Set(), mode: "ordem" });
  assert.equal(byTag(ro, "button").filter((b) => text(b) === "Excluir").length, 0);
});

test("treeView: root open, others collapsed unless remembered; collapsible with <details>", () => {
  const t = treeView(PROJ, { open: new Set(["c.pesada"]), mode: "ordem" });
  const det = byTag(t, "details").filter((d) => !String(d.getAttribute("class")).includes("app-kn-more"));
  assert.equal(det.length, 3); // root, leve, pesada (leaves are not details)
  const open = (name) => det.find((d) => titles(d)[0] === name);
  assert.notEqual(det[0].getAttribute("open"), null);
  assert.equal(open("Área leve").getAttribute("open"), null);
  assert.notEqual(open("Área pesada").getAttribute("open"), null);
});

test("treeView: draft and deprecated are visible, stable is quiet; issues counted", () => {
  const t = treeView(PROJ, { open: new Set(), mode: "ordem" });
  assert.ok(text(t).includes("rascunho"));
  assert.ok(text(t).includes("obsoleto"));
  assert.ok(!text(t).includes("estável"));
  assert.ok(text(t).includes("2 avisos"));
  assert.equal(statusMark({ status: "stable" }), null);
  assert.equal(statusMark({ status: "draft" }).getAttribute("data-kind"), "warn");
  assert.equal(statusMark({ status: "deprecated" }).getAttribute("data-kind"), "stale");
});

test("treeView: a collapsed area still shows its summary (it lives in the clickable line)", () => {
  const t = treeView(PROJ, { open: new Set(), mode: "ordem" });
  const lines = byTag(t, "summary").filter((x) => String(x.getAttribute("class")).includes("app-kn-row"));
  assert.ok(lines.some((x) => text(x).includes("resumo de Área leve")));
});

test("searchPanel: tags are tucked away until asked", () => {
  const { node } = searchPanel({ state: { text: "", tags: new Set() }, tags: [{ tag: "api", count: 2 }], project: "z-cockpit", search: async () => ({}) });
  const box = byClass(node, "app-kn-tagbox")[0];
  assert.equal(box.getAttribute("open"), null);
  assert.ok(text(box).includes("#api"));
});

test("treeView: heaviest branch first when asked", () => {
  const t = treeView(PROJ, { open: new Set(), mode: "peso" });
  assert.deepEqual(titles(t).slice(0, 3), ["Raiz", "Área pesada", "Filha"]);
});

test("treeView: orphans flagged, legacy listed alphabetically with a path link", () => {
  const t = treeView(PROJ, { open: new Set(), mode: "ordem" });
  assert.ok(text(t).includes("Fora da árvore (1)"));
  assert.ok(text(t).includes("Legados (2)"));
  const legacy = titles(t).slice(-2);
  assert.deepEqual(legacy, ["Antigo", "Doc legado"]);
  assert.ok(hrefs(t).includes("#/conhecimento?caminho=antigo.md"));
  assert.ok(hrefs(t).includes("#/conhecimento/c.pesada.g"));
});

test("treeView: current node is marked and toggling reports the id", () => {
  const seen = [];
  const t = treeView(PROJ, { currentId: "c.leve.f", open: new Set(["c.leve"]), mode: "ordem", onToggle: (id, o) => seen.push([id, o]) });
  const cur = all(t, (n) => n.getAttribute("aria-current") === "page");
  assert.equal(cur.length, 1);
  assert.equal(cur[0].textContent, "Folha");
  byClass(t, "app-kn-det")[1].dispatch("toggle");
  assert.equal(seen[0][0], "c.leve");
});

test("treeView: a node cut by depth says how many children it has", () => {
  const t = treeView({ ...PROJ, root: mk("c", "Raiz", 1, { children: [], children_count: 7 }) }, { open: new Set() });
  assert.ok(text(t).includes("7 filhos"));
});

test("treeView: empty project gives a useful state", () => {
  const t = treeView({ project: "x", root: null, orphans: [], legacy: [], count: 0 }, {});
  assert.ok(text(t).includes("x ainda não tem documentação em níveis"));
  assert.ok(text(t).includes(".docs/INDEX.md"));
  assert.ok(text(treeView(null, {})).includes("Este projeto ainda não"));
});

test("treeView: API text stays text (no markup from titles)", () => {
  const evil = { ...PROJ, root: mk("c", "<img src=x onerror=alert(1)>", 1, { summary: "<script>x</script>" }) };
  const t = treeView(evil, {});
  assert.equal(byTag(t, "img").length + byTag(t, "script").length, 0);
  assert.ok(text(t).includes("<img src=x onerror=alert(1)>"));
});

test("searchResults: summary, tokens, sections and a link to the node", () => {
  const resp = { count: 1, total: 3, results: [{ project: "z-cockpit", id: "c.a", title: "Cofre", kind: "reference", summary: "Resumo do cofre", tags: ["cofre"], tokens: 1500, sections: [{ anchor: "reveal", title: "Reveal", tokens: 190 }] }] };
  const n = searchResults(resp, "z-cockpit");
  assert.ok(text(n).includes("1 de 3 resultados"));
  assert.ok(text(n).includes("Resumo do cofre") && text(n).includes("1,5k tok") && text(n).includes("Reveal (190 tok)"));
  assert.deepEqual(hrefs(n), ["#/conhecimento/c.a", "#/conhecimento/c.a?secao=reveal"]);
  assert.ok(text(searchResults({ results: [] }, "p")).includes("Nada encontrado"));
  const legacy = searchResults({ count: 1, total: 1, results: [{ id: null, path: "api.md", title: "API", tokens: 9 }] }, "p");
  assert.deepEqual(hrefs(legacy), ["#/conhecimento?caminho=api.md&projeto=p"]);
});

test("searchPanel: clickable tags filter the search; results appear; clear resets", async () => {
  const calls = [];
  const state = { text: "", tags: new Set() };
  const tags = collectTags({ root: mk("a", "A", 1, { tags: ["cofre", "api"] }), orphans: [] });
  const { node, run } = searchPanel({ state, tags, project: "p", search: async (q) => { calls.push({ text: q.text, tags: q.tags }); return { count: 1, total: 1, results: [{ id: "a", title: "Achado", tokens: 5, summary: "s" }] }; } });
  assert.equal(await run(), null); // nothing to ask yet
  assert.equal(calls.length, 0);
  const btn = byTag(node, "button").find((b) => text(b) === "#cofre");
  assert.equal(btn.getAttribute("aria-pressed"), "false");
  btn.dispatch("click");
  await new Promise((r) => setTimeout(r, 5));
  assert.deepEqual(calls[0], { text: "", tags: ["cofre"] });
  assert.ok(text(node).includes("Achado"));
  assert.equal(byTag(node, "button").find((b) => text(b) === "#cofre").getAttribute("aria-pressed"), "true");
  const clear = byTag(node, "button").find((b) => text(b) === "Limpar");
  clear.dispatch("click");
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(state.tags.size, 0);
  assert.ok(!text(node).includes("Achado"));
});

test("searchPanel: typing searches after the delay, with the text", async () => {
  const calls = [];
  const state = { text: "", tags: new Set() };
  const { node } = searchPanel({ state, tags: [], project: "p", delay: 1, search: async (q) => { calls.push(q.text); return { count: 0, total: 0, results: [] }; } });
  const input = byTag(node, "input")[0];
  input.value = "reveal prod";
  input.dispatch("input");
  await new Promise((r) => setTimeout(r, 20));
  assert.deepEqual(calls, ["reveal prod"]);
  assert.ok(text(node).includes("Nada encontrado"));
});

test("searchPanel: a slow old answer never overwrites a newer one; errors become an alert", async () => {
  const state = { text: "a", tags: new Set() };
  let release;
  const slow = new Promise((r) => { release = r; });
  let n = 0;
  const { node, run } = searchPanel({ state, tags: [], project: "p", search: () => (++n === 1 ? slow : Promise.resolve({ count: 1, total: 1, results: [{ id: "n", title: "Novo", tokens: 1 }] })) });
  const first = run();
  state.text = "ab";
  await run();
  release({ count: 1, total: 1, results: [{ id: "o", title: "Velho", tokens: 1 }] });
  await first;
  assert.ok(text(node).includes("Novo") && !text(node).includes("Velho"));
  const bad = searchPanel({ state, tags: [], project: "p", search: async () => { const e = new Error("x"); e.status = 500; throw e; } });
  await bad.run();
  assert.ok(text(bad.node).includes("Busca indisponível"));
});

const DOC = {
  meta: { project: "z-cockpit", id: "c.pesada", path: ".docs/c.pesada.md", title: "Área pesada", summary: "O resumo", kind: "index", tags: ["api", "mapa"], parent: "c", status: "draft", updated: "2026-12-06", bytes: 8822, tokens: 4200, issues: [{ level: "warning", code: "budget.section", msg: "grande" }], stale_index: false },
  toc: [{ anchor: "contexto", title: "Contexto", level: 2, tokens: 70, summary: "o começo" }, { anchor: "passo", title: "Passo a passo", level: 2, tokens: 900 }, { anchor: "sub", title: "Sub", level: 3, tokens: 10 }],
  section: "contexto", whole: false, content: "## Contexto\n\nVeja [filha](c.pesada.g) e [fora](https://example.com) e [mau](javascript:alert(1)).\n\n| a | b |\n|---|---|\n| 1 | 2 |\n", contentTokens: 70, error: null,
};
const REQ = { project: "z-cockpit", id: "c.pesada", path: null, secao: null, inteiro: false };

test("reader: metadata, section map, only the chosen section, children with summaries", () => {
  const index = indexTree(PROJ);
  const n = reader({ doc: DOC, index, req: REQ });
  const t = text(n);
  for (const piece of ["c.pesada", "pai", "Raiz", "#api #mapa", "rascunho", "2026-12-06", "8,62 KB", "4,2k tok", "Mapa de seções", "Passo a passo", "Seção “Contexto” · 70 tok", "Filhos (1)", "resumo de Filha", "1 aviso do validador"]) assert.ok(t.includes(piece), piece);
  const h = hrefs(n);
  assert.ok(h.includes("#/conhecimento/c")); // breadcrumb + parent
  assert.ok(h.includes("#/conhecimento/c.pesada?secao=passo")); // toc
  assert.ok(h.includes("#/conhecimento/c.pesada.g")); // inner link by id (and the child list)
  assert.ok(h.includes("https://example.com/"));
  assert.ok(!h.some((x) => /javascript/i.test(x)));
  assert.equal(byTag(n, "table").length, 1);
  const crumb = byClass(n, "app-kn-crumbs")[0];
  assert.deepEqual(byTag(crumb, "li").map(text), ["Documentação", "Raiz", "Área pesada"]);
});

test("reader: a window with the sections across the top, only the text scrolls, and a way to close", () => {
  const index = indexTree(PROJ);
  const n = reader({ doc: DOC, index, req: REQ, closeHref: "#/conhecimento" });
  const nav = byClass(n, "app-kn-sections")[0];
  assert.deepEqual(byTag(nav, "a").map(text), ["Contexto", "Passo a passo", "Sub", "Tudo"]);
  assert.equal(byTag(nav, "a").find((a) => a.getAttribute("aria-current") === "true").textContent, "Contexto");
  assert.ok(hrefs(nav).includes("#/conhecimento/c.pesada?inteiro=1"));
  assert.equal(byClass(n, "app-kn-scroll").length, 1);
  assert.ok(byTag(n, "a").some((a) => text(a) === "Fechar" && a.getAttribute("href") === "#/conhecimento"));
  const bar = byClass(n, "app-kn-bar")[0];
  assert.equal(byClass(bar, "app-kn-more").length, 1);
});

test("reader: read only without `write`; with a denied session the buttons are off and say how to enable", () => {
  const plain = reader({ doc: DOC, index: indexTree(PROJ), req: REQ });
  assert.equal(byTag(plain, "button").length, 0);
  const n = reader({ doc: DOC, index: indexTree(PROJ), req: REQ, write: { access: { allowed: false, reason: "stub" }, actions: {} } });
  const b = byTag(n, "button");
  assert.ok(b.length >= 3 && b.every((x) => x.attributes.has("disabled")));
  assert.ok(n.textContent.includes("mcmds cockpit-senha"));
  assert.equal(byTag(n, "form").length + byTag(n, "textarea").length, 0);
});

test("reader: hostile content is text; failing section keeps the map; stale index warns; legacy doc", () => {
  const index = indexTree(PROJ);
  const evil = reader({ doc: { ...DOC, content: "<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\n[x](javascript:alert(1)) [y](../../../etc/passwd.md)" }, index, req: REQ });
  assert.equal(byTag(evil, "script").length + byTag(evil, "img").length, 0);
  assert.ok(!hrefs(evil).some((x) => /javascript|passwd/.test(x)));
  const failed = reader({ doc: { ...DOC, content: "", error: Object.assign(new Error("sem"), { status: 404 }) }, index, req: REQ });
  assert.ok(text(failed).includes("Seção indisponível") && text(failed).includes("não encontrado"));
  assert.ok(text(failed).includes("Mapa de seções"));
  const stale = reader({ doc: { ...DOC, meta: { ...DOC.meta, stale_index: true } }, index, req: REQ });
  assert.ok(text(stale).includes("Índice desatualizado"));
  const legacy = reader({ doc: { meta: { project: "z-cockpit", id: null, path: "api.md", title: "API antiga", kind: null, tags: [], bytes: 64000, tokens: 18000, mtime: "2026-12-01T00:00:00Z", issues: [] }, toc: [{ anchor: "erros", title: "Erros", level: 2, tokens: 40 }], section: "erros", whole: false, content: "x", contentTokens: 40, error: null }, index, req: { ...REQ, id: null, path: "api.md" } });
  assert.ok(text(legacy).includes("sem id: doc legado"));
  assert.ok(hrefs(legacy).includes("#/conhecimento?caminho=api.md&secao=erros"));
  assert.equal(byClass(legacy, "app-kn-children").length, 0);
});

test("consumePanel: the 4 zk commands and the level principle; collapsible", () => {
  const p = consumePanel({ open: false });
  assert.equal(p.tagName, "DETAILS");
  assert.equal(p.getAttribute("open"), null);
  const cmds = byTag(p, "code").map(text);
  assert.equal(cmds.length, 4);
  assert.ok(cmds[0].includes("zk tree") && cmds[1].includes("zk find") && cmds[2].includes("--toc") && cmds[3].includes("#<âncora>"));
  assert.ok(text(p).includes("Nunca carregue a pasta inteira"));
  assert.notEqual(consumePanel({ open: true }).getAttribute("open"), null);
});
