import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { loadDocs, docsTab } from "../views/conhecimento.js";
import { parseHash } from "../lib/router.js";
import { byTag, byClass, hrefs } from "./kn-helpers.js";

beforeEach(() => installFakeDom());

const node = (id, title, tokens, children = [], extra = {}) => ({ id, path: `.docs/${id}.md`, title, summary: `s ${title}`, kind: "index", status: "stable", tags: ["t"], updated: "2026-12-06", bytes: 1, tokens, issues: 0, children_count: children.length, children, ...extra });
const TREE = { projects: [{ project: "z-cockpit", root: node("cockpit", "Raiz", 700, [node("cockpit.api", "API", 800, [node("cockpit.api.alertas", "Alertas", 2500)])]), orphans: [], legacy: [], count: 3, tokens_total: 4000 }] };
const LIST = { projects: [{ project: "z-vault", count: 2, tokens_total: 5 }, { project: "z-cockpit", count: 3, tokens_total: 4000 }] };

function fakeApi({ fail = {} } = {}) {
  const calls = [];
  const get = async (path, opts) => {
    calls.push({ path, opts });
    for (const [needle, status] of Object.entries(fail)) if (path.includes(needle)) throw Object.assign(new Error(`falha ${status}`), { status });
    if (path.startsWith("knowledge/tree?depth=0")) return LIST;
    if (path.startsWith("knowledge/tree?project=z-cockpit")) return TREE;
    if (path.startsWith("knowledge/tree?project=z-vault")) return { projects: [{ project: "z-vault", root: null, orphans: [], legacy: [], count: 0, tokens_total: 0 }] };
    if (path.includes("/cockpit.api.alertas?") && path.includes("toc=1")) return { id: "cockpit.api.alertas", path: ".docs/cockpit.api.alertas.md", title: "Alertas", kind: "reference", tags: [], parent: "cockpit.api", status: "stable", bytes: 9000, tokens: 2500, issues: [], toc: [{ anchor: "contexto", title: "Contexto", level: 2, tokens: 70 }, { anchor: "outra", title: "Outra", level: 2, tokens: 99 }] };
    if (path.includes("/cockpit.api.alertas?") && path.includes("section=")) return { content: `## ${decodeURIComponent(path.split("section=")[1])}\n\ncorpo`, content_tokens: 70 };
    throw Object.assign(new Error("?"), { status: 404 });
  };
  return { get, calls };
}

test("default route loads the z-cockpit tree only (no document)", async () => {
  const { get, calls } = fakeApi();
  const r = await loadDocs(parseHash("#/conhecimento"), get);
  assert.equal(r.view.data.project, "z-cockpit");
  assert.equal(r.doc, undefined);
  assert.deepEqual(calls.map((c) => c.path), ["knowledge/tree?depth=0", "knowledge/tree?project=z-cockpit"]);
  assert.ok(calls.every((c) => c.opts && c.opts.redirectOn401 === false)); // reads are open: never bounce to login
  const ui = docsTab(r);
  assert.ok(ui.textContent.includes("Como consumir"));
  assert.equal(byClass(ui, "app-kn-split").length, 0);
  assert.ok(ui.textContent.includes("API") && ui.textContent.includes("3 nós"));
});

test("deep link by id with a section loads the map and only that section", async () => {
  const { get, calls } = fakeApi();
  const r = await loadDocs(parseHash("#/conhecimento/cockpit.api.alertas?secao=outra"), get);
  assert.deepEqual(calls.slice(1).map((c) => c.path).sort(), [
    "knowledge/doc/cockpit.api.alertas?project=z-cockpit&section=outra",
    "knowledge/doc/cockpit.api.alertas?project=z-cockpit&toc=1",
    "knowledge/tree?project=z-cockpit"].sort());
  const ui = docsTab(r);
  assert.equal(byClass(ui, "app-kn-split").length, 1);
  assert.ok(ui.textContent.includes("Seção “Outra” · 70 tok"));
  assert.ok(ui.textContent.includes("corpo"));
  assert.ok(hrefs(ui).includes("#/conhecimento/cockpit.api")); // breadcrumb
  const cur = byTag(ui, "a").filter((a) => a.getAttribute("aria-current") === "page");
  assert.ok(cur.length >= 1);
});

test("deep link without ?secao opens the Contexto block", async () => {
  const { get } = fakeApi();
  const ui = docsTab(await loadDocs(parseHash("#/conhecimento/cockpit.api.alertas"), get));
  assert.ok(ui.textContent.includes("Seção “Contexto”"));
});

test("a project with no docs shows the empty state, not an error", async () => {
  const { get } = fakeApi();
  const ui = docsTab(await loadDocs(parseHash("#/conhecimento?projeto=z-vault"), get));
  assert.ok(ui.textContent.includes("ainda não tem documentação em níveis"));
});

test("API errors are handled: tree 500, doc 404, doc 403/401 shown as messages (never a crash or a redirect)", async () => {
  const t = docsTab(await loadDocs(parseHash("#/conhecimento"), fakeApi({ fail: { "tree?project": 500 } }).get));
  assert.ok(t.textContent.includes("Árvore indisponível") && t.textContent.includes("erro do servidor (500)"));
  assert.ok(t.textContent.includes("Como consumir")); // the guide survives the failure
  const nf = docsTab(await loadDocs(parseHash("#/conhecimento/nada.nada"), fakeApi().get));
  assert.ok(nf.textContent.includes("Nó não encontrado"));
  assert.ok(nf.textContent.includes("Voltar à árvore"));
  assert.ok(nf.textContent.includes("Raiz")); // the tree is still there
  for (const status of [401, 403]) {
    const ui = docsTab(await loadDocs(parseHash("#/conhecimento/cockpit.api.alertas"), fakeApi({ fail: { "toc=1": status } }).get));
    assert.ok(ui.textContent.includes("Documento indisponível"), String(status));
  }
});

test("project list failing does not block the tree (falls back to z-cockpit)", async () => {
  const r = await loadDocs(parseHash("#/conhecimento"), fakeApi({ fail: { "depth=0": 500 } }).get);
  assert.equal(r.view.data.project, "z-cockpit");
  assert.equal(r.tree.ok, true);
  assert.ok(docsTab(r).textContent.includes("Alertas") || docsTab(r).textContent.includes("API"));
});

test("malicious deep links are dropped by the router before any request", async () => {
  const { get, calls } = fakeApi();
  const route = parseHash("#/conhecimento/..%2F..%2Fetc?caminho=../../etc/passwd.md&secao=<script>&projeto=../x");
  assert.equal(route.slug, null);
  assert.deepEqual(route.params, { projeto: null, secao: null, caminho: null, inteiro: null });
  await loadDocs(route, get);
  assert.ok(calls.every((c) => !/\.\./.test(c.path)));
});
