import { test } from "node:test";
import assert from "node:assert/strict";
import {
  tokensText, branchTokens, branchCount, sortNodes, sortLoose, indexTree, breadcrumb, collectTags, projectOptions, pickProject,
  initialOpen, defaultAnchor, docHash, requestOf, resolvePath, resolveDocLink, treePath, docPath, searchPath, cleanTags, canSearch, loadDoc, isCut,
} from "../lib/kn-data.js";

const TREE = {
  project: "z-cockpit", count: 5, tokens_total: 4000,
  root: { id: "c", path: ".docs/INDEX.md", title: "Raiz", tokens: 700, tags: ["mapa"], children_count: 2, children: [
    { id: "c.b", path: ".docs/b.md", title: "B pesado", tokens: 2000, tags: ["api", "mapa"], children_count: 1, children: [{ id: "c.b.x", path: ".docs/b/x.md", title: "X", tokens: 500, tags: ["api"], children: [], children_count: 0 }] },
    { id: "c.a", path: ".docs/a.md", title: "A leve", tokens: 100, status: "draft", tags: [], children: [], children_count: 0 },
  ] },
  orphans: [{ id: "c.z", path: ".docs/z.md", title: "Zeta", tokens: 10, tags: ["solto"], children: [], children_count: 0 }],
  legacy: [{ path: "b.md", title: "Beta" }, { path: "a.md", title: "alfa" }],
};

test("tokensText: small, thousands, tens of thousands, no estimate", () => {
  assert.equal(tokensText(0), "0 tok");
  assert.equal(tokensText(420), "420 tok");
  assert.equal(tokensText(1234), "1,2k tok");
  assert.equal(tokensText(12_400), "12k tok");
  assert.equal(tokensText(null), "sem estimativa");
  assert.equal(tokensText(-3), "sem estimativa");
  assert.equal(tokensText("x"), "sem estimativa");
});

test("branch weight sums the node and its descendants", () => {
  assert.equal(branchTokens(TREE.root), 700 + 2000 + 500 + 100);
  assert.equal(branchTokens(TREE.root.children[0]), 2500);
  assert.equal(branchCount(TREE.root), 4);
  assert.equal(branchTokens(null), 0);
  assert.equal(branchTokens({ tokens: "x", children: [{ tokens: 5 }] }), 5);
  assert.equal(isCut({ children_count: 3, children: [] }), true);
});

test("sortNodes keeps the parent's link order or sorts by weight; never mutates", () => {
  const kids = TREE.root.children;
  assert.deepEqual(sortNodes(kids).map((n) => n.id), ["c.b", "c.a"]);
  assert.deepEqual(sortNodes(kids, "peso").map((n) => n.id), ["c.b", "c.a"]);
  const flip = [kids[1], kids[0]];
  assert.deepEqual(sortNodes(flip, "ordem").map((n) => n.id), ["c.a", "c.b"]);
  assert.deepEqual(sortNodes(flip, "peso").map((n) => n.id), ["c.b", "c.a"]);
  assert.deepEqual(flip.map((n) => n.id), ["c.a", "c.b"]);
  assert.deepEqual(sortNodes(null), []);
});

test("sortLoose is alphabetical without case or accent surprises", () => {
  assert.deepEqual(sortLoose(TREE.legacy).map((d) => d.title), ["alfa", "Beta"]);
});

test("indexTree, breadcrumb, initialOpen", () => {
  const idx = indexTree(TREE);
  assert.equal(idx.byId.size, 5);
  assert.equal(idx.byPath.get(".docs/b/x.md").id, "c.b.x");
  assert.deepEqual(breadcrumb(idx, "c.b.x").map((n) => n.id), ["c", "c.b", "c.b.x"]);
  assert.deepEqual(breadcrumb(idx, "nada"), []);
  assert.deepEqual(breadcrumb(idx, "c.z").map((n) => n.id), ["c.z"]);
  const open = initialOpen(idx, "c.b.x", new Set(["c.a"]));
  assert.deepEqual([...open].sort(), ["c", "c.a", "c.b", "c.b.x"]);
  assert.equal(indexTree(null).byId.size, 0);
});

test("collectTags counts, most used first", () => {
  assert.deepEqual(collectTags(TREE).slice(0, 2), [{ tag: "api", count: 2 }, { tag: "mapa", count: 2 }]);
  assert.equal(collectTags(TREE).find((t) => t.tag === "solto").count, 1);
  assert.deepEqual(collectTags(null), []);
});

test("projects and the default pick (z-cockpit)", () => {
  const opts = projectOptions({ projects: [{ project: "z-vault", count: 3, tokens_total: 9 }, { project: "z-cockpit", count: 103 }] });
  assert.deepEqual(opts.map((o) => o.project), ["z-cockpit", "z-vault"]);
  assert.equal(pickProject(opts, null), "z-cockpit");
  assert.equal(pickProject(opts, "z-vault"), "z-vault");
  assert.equal(pickProject([{ project: "a" }], null), "a");
  assert.equal(pickProject([], null), "z-cockpit");
});

test("defaultAnchor: Contexto first, then TL;DR, then the first level 2", () => {
  assert.equal(defaultAnchor([{ anchor: "x", title: "X", level: 2 }, { anchor: "contexto", title: "Contexto", level: 2 }]), "contexto");
  assert.equal(defaultAnchor([{ anchor: "x", title: "X", level: 2 }, { anchor: "context", title: "Context", level: 2 }]), "context");
  assert.equal(defaultAnchor([{ anchor: "t", title: "TL;DR", level: 2 }, { anchor: "x", title: "X", level: 2 }]), "t");
  assert.equal(defaultAnchor([{ anchor: "h1", title: "T", level: 1 }, { anchor: "s", title: "S", level: 2 }]), "s");
  assert.equal(defaultAnchor([{ anchor: "h1", title: "T", level: 1 }]), "h1");
  assert.equal(defaultAnchor([]), null);
  assert.equal(defaultAnchor(undefined), null);
});

test("docHash and requestOf round trip (deep link)", () => {
  assert.equal(docHash({ id: "cockpit.api.alertas" }), "#/conhecimento/cockpit.api.alertas");
  assert.equal(docHash({ id: "a.b", project: "z-vault", secao: "níveis", inteiro: true }), "#/conhecimento/a.b?projeto=z-vault&secao=n%C3%ADveis&inteiro=1");
  assert.equal(docHash({ path: ".docs/api.md" }), "#/conhecimento?caminho=.docs%2Fapi.md");
  assert.equal(docHash({ project: "z-vault" }), "#/conhecimento?projeto=z-vault");
  assert.deepEqual(requestOf({ slug: "a.b", params: { projeto: "z-vault", secao: "s", inteiro: "1" } }), { project: "z-vault", id: "a.b", path: null, secao: "s", inteiro: true });
  assert.deepEqual(requestOf({ slug: null, params: {} }), { project: "z-cockpit", id: null, path: null, secao: null, inteiro: false });
  assert.equal(requestOf({ slug: "../x", params: {} }).id, null);
});

test("resolvePath never leaves the project", () => {
  assert.equal(resolvePath(".docs/conhecimento/consumo.md", "../api.md"), ".docs/api.md");
  assert.equal(resolvePath(".docs/conhecimento/consumo.md", "esquema.md"), ".docs/conhecimento/esquema.md");
  assert.equal(resolvePath(".docs/x.md", "./y/z.md"), ".docs/y/z.md");
  assert.equal(resolvePath(".docs/x.md", "../../etc/passwd.md"), null);
  assert.equal(resolvePath(".docs/x.md", "../../../etc/passwd"), null);
  assert.equal(resolvePath(".docs/x.md", "/etc/passwd.md"), null);
  assert.equal(resolvePath(".docs/x.md", "a\\..\\b.md"), null);
  assert.equal(resolvePath("x.md", ".."), null);
});

test("resolveDocLink: ids, paths, anchors, external", () => {
  const index = indexTree(TREE);
  const ctx = { index, project: "z-cockpit", fromPath: ".docs/b.md", fromId: "c.b" };
  assert.deepEqual(resolveDocLink("c.a", ctx), { href: "#/conhecimento/c.a", external: false });
  assert.deepEqual(resolveDocLink("c.a#visao", ctx), { href: "#/conhecimento/c.a?secao=visao", external: false });
  assert.deepEqual(resolveDocLink("b/x.md", ctx), { href: "#/conhecimento/c.b.x", external: false }); // path -> its id
  assert.deepEqual(resolveDocLink("../b.md#contexto", { ...ctx, fromPath: ".docs/b/x.md" }), { href: "#/conhecimento/c.b?secao=contexto", external: false });
  assert.deepEqual(resolveDocLink("#minha-secao", ctx), { href: "#/conhecimento/c.b?secao=minha-secao", external: false });
  assert.deepEqual(resolveDocLink("legado.md", ctx), { href: "#/conhecimento?caminho=.docs%2Flegado.md", external: false }); // path doc not in the tree
  assert.deepEqual(resolveDocLink("https://example.com/a?b=1", ctx), { href: "https://example.com/a?b=1", external: true });
  assert.equal(resolveDocLink("http://example.com", ctx).external, true);
  assert.equal(resolveDocLink("#sec", { ...ctx, fromId: null }), null);
  assert.equal(resolveDocLink("c.a#níveis", ctx).href, "#/conhecimento/c.a?secao=n%C3%ADveis");
  assert.deepEqual(resolveDocLink("c.a", { index, project: "z-vault" }), { href: "#/conhecimento/c.a?projeto=z-vault", external: false });
});

test("resolveDocLink attacks: schemes, '..', absolute, control chars, odd anchors", () => {
  const ctx = { index: indexTree(TREE), project: "z-cockpit", fromPath: ".docs/b.md", fromId: "c.b" };
  const bad = [
    "javascript:alert(1)", " JaVaScRiPt:alert(1)", "java\tscript:alert(1)", "java\nscript:alert(1)", "jav&#x61;script:alert(1)", "data:text/html;base64,AAAA", "vbscript:msgbox", "file:///etc/passwd",
    "mailto:a@b.c", "//evil.example/x", "/etc/passwd.md", "\\\\host\\share.md", "../../../etc/passwd.md", "../../x.md", "..%2F..%2F..%2Fetc%2Fpasswd.md", "%2e%2e/%2e%2e/%2e%2e/x.md",
    "a.md\u0000.png", "script.js", "img.png", "x.md#<script>", "x.md#%3Cscript%3E", "https://user:pw@evil.example/", "", "   ", "http://[::1", "x".repeat(700) + ".md",
  ];
  for (const u of bad) assert.equal(resolveDocLink(u, ctx), null, JSON.stringify(u));
  assert.equal(resolveDocLink(null, ctx), null);
  assert.equal(resolveDocLink(42, ctx), null);
});

test("API paths: tree, doc, search (tags validated, q trimmed)", () => {
  assert.equal(treePath("z-cockpit"), "knowledge/tree?project=z-cockpit");
  assert.equal(treePath(null, 0), "knowledge/tree?depth=0");
  assert.equal(docPath({ project: "p", id: "a.b" }, { toc: 1 }), "knowledge/doc/a.b?project=p&toc=1");
  assert.equal(docPath({ project: "p", path: ".docs/api.md" }, { section: "erros" }), "knowledge/doc?project=p&path=.docs%2Fapi.md&section=erros");
  assert.equal(searchPath({ text: "  reveal ", tags: ["cofre", "BAD TAG", "api"], project: "p" }), "knowledge/search?q=reveal&tag=cofre&tag=api&project=p&limit=50");
  assert.equal(searchPath({ text: "x".repeat(300), tags: [] }).length < 160, true);
  assert.deepEqual(cleanTags(Array.from({ length: 12 }, (_, i) => `t${i}`)).length, 8);
  assert.equal(canSearch("", []), false);
  assert.equal(canSearch("  ", ["BAD"]), false);
  assert.equal(canSearch("", ["api"]), true);
});

test("loadDoc: map first, then only the chosen section (default Contexto)", async () => {
  const calls = [];
  const get = async (p) => {
    calls.push(p);
    if (p.includes("toc=1")) return { id: "a.b", tokens: 900, toc: [{ anchor: "passo", title: "Passo", level: 2, tokens: 10 }, { anchor: "contexto", title: "Contexto", level: 2, tokens: 5 }] };
    return { content: "## X\n\ntexto", content_tokens: 7 };
  };
  const d = await loadDoc(get, { project: "p", id: "a.b", path: null, secao: null, inteiro: false });
  assert.equal(d.section, "contexto");
  assert.equal(d.content, "## X\n\ntexto");
  assert.deepEqual(calls, ["knowledge/doc/a.b?project=p&toc=1", "knowledge/doc/a.b?project=p&section=contexto"]);
  const d2 = await loadDoc(get, { project: "p", id: "a.b", secao: "passo" });
  assert.equal(d2.section, "passo");
  const d3 = await loadDoc(get, { project: "p", id: "a.b", inteiro: true });
  assert.equal(d3.whole, true);
  assert.equal(calls.at(-1), "knowledge/doc/a.b?project=p");
});

test("loadDoc: no sections means whole doc; a bad section keeps the map", async () => {
  const get = async (p) => (p.includes("toc=1") ? { toc: [] } : { content: "só texto" });
  const d = await loadDoc(get, { project: "p", path: ".docs/x.md" });
  assert.equal(d.whole, true);
  assert.equal(d.content, "só texto");
  const bad = async (p) => { if (p.includes("section=")) { const e = new Error("nao"); e.status = 404; throw e; } return { toc: [{ anchor: "a", title: "A", level: 2 }] }; };
  const d2 = await loadDoc(bad, { project: "p", id: "a.b", secao: "zzz" });
  assert.equal(d2.error.status, 404);
  assert.equal(d2.toc.length, 1);
  await assert.rejects(loadDoc(async () => { throw new Error("fora"); }, { project: "p", id: "a" }));
});
