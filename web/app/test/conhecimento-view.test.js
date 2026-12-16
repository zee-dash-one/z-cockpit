import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { loadDocs, docsTab, resetEditor } from "../views/conhecimento.js";
import { parseHash } from "../lib/router.js";
import { byTag, byClass, hrefs } from "./kn-helpers.js";

beforeEach(() => { installFakeDom(); resetEditor(); });

const node = (id, title, tokens, children = [], extra = {}) => ({ id, path: `.docs/${id}.md`, title, summary: `s ${title}`, kind: "index", status: "stable", tags: ["t"], updated: "2026-12-06", bytes: 1, tokens, issues: 0, children_count: children.length, children, ...extra });
const TREE = { projects: [{ project: "z-cockpit", root: node("cockpit", "Raiz", 700, [node("cockpit.api", "API", 800, [node("cockpit.api.alertas", "Alertas", 2500)])]), orphans: [], legacy: [], count: 3, tokens_total: 4000 }] };
const LIST = { projects: [{ project: "z-vault", count: 2, tokens_total: 5 }, { project: "z-cockpit", count: 3, tokens_total: 4000 }] };

function fakeApi({ fail = {} } = {}) {
  const calls = [];
  const get = async (path, opts) => {
    calls.push({ path, opts });
    for (const [needle, status] of Object.entries(fail)) if (path.includes(needle)) throw Object.assign(new Error(`falha ${status}`), { status });
    if (path === "auth/me") return { principal: { kind: "human", is_owner: true, via: "local" }, mode: "local" };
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
  assert.deepEqual(calls.map((c) => c.path), ["knowledge/tree?depth=0", "knowledge/tree?project=z-cockpit", "auth/me", "tasks?project=z-cockpit"]);
  assert.ok(calls.every((c) => c.opts && c.opts.redirectOn401 === false)); // reads are open: never bounce to login
  const ui = docsTab(r);
  assert.ok(ui.textContent.includes("Como consumir"));
  assert.equal(byClass(ui, "app-kn-window").length, 0);
  assert.ok(ui.textContent.includes("API") && ui.textContent.includes("3 nós"));
});

test("deep link by id with a section loads the map and only that section", async () => {
  const { get, calls } = fakeApi();
  const r = await loadDocs(parseHash("#/conhecimento/cockpit.api.alertas?secao=outra"), get);
  assert.deepEqual(calls.slice(1).map((c) => c.path).sort(), [
    "knowledge/doc/cockpit.api.alertas?project=z-cockpit&section=outra",
    "knowledge/doc/cockpit.api.alertas?project=z-cockpit&toc=1",
    "auth/me",
    "knowledge/tree?project=z-cockpit"].sort());
  const ui = docsTab(r);
  assert.equal(byClass(ui, "app-kn-window").length, 1);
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
  assert.ok(nf.textContent.includes("Fechar"));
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

const btnOf = (node, label) => byTag(node, "button").find((b) => b.textContent === label);
const STUB = { ok: true, data: { principal: { kind: "human", is_owner: true, via: "local" }, mode: "stub" }, error: null };

test("management buttons: on for the local hil, off (with `mcmds cockpit-senha`) for any other session; reading stays intact", async () => {
  const { get } = fakeApi();
  const r = await loadDocs(parseHash("#/conhecimento/cockpit.api.alertas"), get);
  assert.equal(r.session.ok, true);
  const on = docsTab(r);
  for (const label of ["Editar", "Mover ou renomear", "Excluir", "Novo filho deste documento", "Novo documento"]) assert.equal(btnOf(on, label).attributes.has("disabled"), false, label);
  for (const session of [STUB, { ok: false, data: null, error: { status: 401 } }, { ok: false, data: null, error: { status: 500 } }, undefined]) {
    const off = docsTab({ ...r, session });
    for (const label of ["Editar", "Mover ou renomear", "Excluir", "Novo filho deste documento", "Novo documento"]) assert.equal(btnOf(off, label).attributes.has("disabled"), true, label);
    assert.ok(off.textContent.includes("mcmds cockpit-senha"));
    assert.ok(off.textContent.includes("Seção “Contexto”") && off.textContent.includes("corpo")); // the reader works as before
  }
});

test("the root has no move or delete button; 'Novo documento' opens the editor without calling any route", async () => {
  const { get, calls } = fakeApi();
  const r = await loadDocs(parseHash("#/conhecimento"), get);
  const ui = docsTab(r);
  assert.equal(byClass(ui, "app-kn-window").length, 0);
  const n = calls.length;
  btnOf(ui, "Novo documento").dispatch("click");
  assert.equal(byClass(ui, "app-kn-window").length, 1);
  assert.equal(byClass(ui, "app-kn-doc").length, 1);
  assert.equal(calls.length, n, "opening the creation form reads and writes nothing");
  assert.ok(byTag(ui, "textarea")[0].value.includes("status: draft"));
});

test("the open editor survives a redraw of the same node and is dropped when the route changes", async () => {
  const { get } = fakeApi();
  const r = await loadDocs(parseHash("#/conhecimento/cockpit.api.alertas"), get);
  const first = docsTab(r);
  btnOf(first, "Novo filho deste documento").dispatch("click");
  const editor = byClass(first, "app-kn-doc")[0];
  assert.ok(editor);
  const second = docsTab(r); // what the live refresh does
  assert.equal(byClass(second, "app-kn-doc")[0], editor);
  const other = docsTab(await loadDocs(parseHash("#/conhecimento/cockpit.api"), get));
  assert.equal(byClass(other, "app-kn-doc").length, 0);
  assert.equal(byClass(docsTab(r), "app-kn-doc").length, 0);
});

test("closing the editor after a redraw repaints the screen that is showing, not the old one", async () => {
  const { get } = fakeApi();
  const r = await loadDocs(parseHash("#/conhecimento/cockpit.api.alertas"), get);
  const first = docsTab(r);
  btnOf(first, "Novo filho deste documento").dispatch("click");
  const second = docsTab(r); // soft redraw while the editor is open
  assert.equal(byClass(second, "app-kn-doc").length, 1);
  btnOf(second, "Fechar").dispatch("click");
  assert.equal(byClass(second, "app-kn-doc").length, 0);
  assert.ok(second.textContent.includes("Seção “Contexto”"));
});

test("typed text survives going back or opening another node; it only goes when closed on purpose", async () => {
  const { get } = fakeApi();
  const r = await loadDocs(parseHash("#/conhecimento/cockpit.api.alertas"), get);
  const first = docsTab(r);
  btnOf(first, "Novo filho deste documento").dispatch("click");
  const ta = byTag(first, "textarea")[0];
  ta.value += "\nrascunho meu\n"; ta.dispatch("input");
  const editor = byClass(first, "app-kn-doc")[0];
  const back = docsTab(await loadDocs(parseHash("#/conhecimento"), get));
  assert.equal(byClass(back, "app-kn-doc")[0], editor);
  assert.ok(byTag(editor, "textarea")[0].value.includes("rascunho meu"));
  resetEditor();
});

test("direct doc link without ?projeto= resolves project from doc_id prefix or search fallback", async () => {
  const projectsResp = { projects: [{ project: "z-cockpit", count: 3, tokens_total: 4000 }, { project: "dark-channel-pipeline", count: 2, tokens_total: 500 }, { project: "cubu-bot", count: 1, tokens_total: 200 }] };
  const dcpTree = { projects: [{ project: "dark-channel-pipeline", root: node("dark-channel-pipeline.prd", "PRD DCP", 300), orphans: [], legacy: [], count: 1, tokens_total: 300 }] };
  const cubuTree = { projects: [{ project: "cubu-bot", root: node("anima.spec", "Anima Spec", 200), orphans: [], legacy: [], count: 1, tokens_total: 200 }] };
  const get = async (path) => {
    if (path === "auth/me") return { principal: { kind: "human", is_owner: true, via: "local" }, mode: "local" };
    if (path.startsWith("knowledge/tree?depth=0")) return projectsResp;
    if (path.startsWith("knowledge/tree?project=dark-channel-pipeline")) return dcpTree;
    if (path.startsWith("knowledge/tree?project=cubu-bot")) return cubuTree;
    if (path.startsWith("knowledge/tree?project=z-cockpit")) return TREE;
    if (path.includes("/dark-channel-pipeline.prd?project=dark-channel-pipeline&toc=1")) {
      return { id: "dark-channel-pipeline.prd", project: "dark-channel-pipeline", path: ".docs/prd.md", title: "PRD DCP", kind: "plan", tags: ["prd"], parent: null, status: "stable", bytes: 400, tokens: 300, issues: [], toc: [] };
    }
    if (path === "knowledge/doc/dark-channel-pipeline.prd?project=dark-channel-pipeline") {
      return { content: "# PRD DCP\n\nConteúdo do PRD.", content_tokens: 300 };
    }
    if (path.startsWith("knowledge/search?") && path.includes("q=anima.spec")) {
      return { results: [{ id: "anima.spec", project: "cubu-bot" }] };
    }
    if (path.includes("/anima.spec?project=cubu-bot&toc=1")) {
      return { id: "anima.spec", project: "cubu-bot", path: ".docs/anima.md", title: "Anima Spec", kind: "reference", tags: [], parent: null, status: "stable", bytes: 200, tokens: 200, issues: [], toc: [] };
    }
    if (path === "knowledge/doc/anima.spec?project=cubu-bot") {
      return { content: "# Anima\n\nDetalhes.", content_tokens: 200 };
    }
    throw Object.assign(new Error("not found"), { status: 404 });
  };

  // 1) Prefix match: dark-channel-pipeline.prd -> dark-channel-pipeline without 404
  const r1 = await loadDocs(parseHash("#/conhecimento/dark-channel-pipeline.prd"), get);
  assert.equal(r1.view.data.project, "dark-channel-pipeline");
  assert.equal(r1.doc.ok, true);
  assert.equal(r1.doc.data.meta.title, "PRD DCP");

  // 2) Non-prefix match: anima.spec -> resolved via search fallback to cubu-bot
  const r2 = await loadDocs(parseHash("#/conhecimento/anima.spec"), get);
  assert.equal(r2.view.data.project, "cubu-bot");
  assert.equal(r2.doc.ok, true);
  assert.equal(r2.doc.data.meta.title, "Anima Spec");

  // 3) English ?project= alias works in router
  const parsed = parseHash("#/conhecimento/dark-channel-pipeline.prd?project=dark-channel-pipeline");
  assert.equal(parsed.params.projeto, "dark-channel-pipeline");
});
