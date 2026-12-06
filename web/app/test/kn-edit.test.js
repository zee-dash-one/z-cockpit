import { test } from "node:test";
import assert from "node:assert/strict";
import {
  buildOps, validateBody, changeBody, composeFile, buildFrontMatter, splitFrontMatter, bodyOf, fmValue, localCheck, hasError, slugify, suggestId,
  childPath, relPath, validPath, newDocTemplate, todayISO, nodeFacts, reparentCandidates, stateBlockers, summaryRows, summaryTotals,
  docsAccess, accessNotice, mapChangeError, changeStatus, failureText, waitingExecutor, createTracker, validateReason, lineRange, estimateTokens,
  normalizeText, parseTagInput, stamp, MAX_CONTENT_BYTES,
} from "../lib/kn-edit.js";
import { indexTree } from "../lib/kn-data.js";

const n = (id, path, children = [], extra = {}) => ({ id, path, title: id, kind: "reference", tokens: 1, children_count: children.length, children, ...extra });
const TREE = { project: "z-cockpit", root: n("cockpit", ".docs/INDEX.md", [n("cockpit.api", ".docs/api.md", [n("cockpit.api.alertas", ".docs/api/alertas.md"), n("cockpit.api.cofre", ".docs/api/cofre.md")]), n("cockpit.web", ".docs/web.md")]), orphans: [], legacy: [] };
const GOOD = `---
id: cockpit.api.novo
title: "Novo"
summary: "Resumo curto"
kind: guide
tags: [api, cofre]
parent: cockpit.api
status: draft
updated: 2026-12-06
---

# Novo

## Contexto

Texto.
`;

test("buildOps: the four operations have the exact body the API expects", () => {
  const file = (o) => ({ path: ".docs/api/x.md", id: "cockpit.api.x", baseSha: "abc", loaded: "a", text: "b", ...o });
  assert.deepEqual(buildOps({ op: "create", files: [file({ baseSha: null, text: "a\r\nb\r\n" })] }), [{ op: "create", path: ".docs/api/x.md", content: "a\nb\n" }]);
  assert.deepEqual(buildOps({ op: "update", files: [file()] }), [{ op: "update", path: ".docs/api/x.md", content: "b", base_sha256: "abc" }]);
  assert.deepEqual(buildOps({ op: "delete", files: [file()], hasChildren: false, reparentTo: "ignored" }), [{ op: "delete", path: ".docs/api/x.md", base_sha256: "abc" }]);
  assert.deepEqual(buildOps({ op: "delete", files: [file()], hasChildren: true, reparentTo: "cockpit.web" }), [{ op: "delete", path: ".docs/api/x.md", base_sha256: "abc", reparent_children_to: "cockpit.web" }]);
  assert.deepEqual(buildOps({ op: "move", files: [file()], newPath: ".docs/y.md", moveEdit: false }), [{ op: "move", path: ".docs/api/x.md", new_path: ".docs/y.md", base_sha256: "abc" }]);
  assert.deepEqual(buildOps({ op: "move", files: [file()], newPath: ".docs/y.md", moveEdit: true }), [{ op: "move", path: ".docs/api/x.md", new_path: ".docs/y.md", base_sha256: "abc", content: "b" }]);
});

test("buildOps: extra files go as updates only when their text changed", () => {
  const main = { path: ".docs/a.md", baseSha: "1", loaded: "x", text: "y" };
  const same = { path: ".docs/p.md", baseSha: "2", loaded: "p", text: "p" };
  const edited = { path: ".docs/q.md", baseSha: "3", loaded: "q", text: "q\n- link" };
  assert.deepEqual(buildOps({ op: "update", files: [main, same, edited] }).map((o) => o.path), [".docs/a.md", ".docs/q.md"]);
  assert.deepEqual(validateBody({ project: "p", ops: [] }), { project: "p", ops: [] });
  assert.deepEqual(changeBody({ project: "p", reason: "  motivo  ", ops: [1] }), { project: "p", reason: "motivo", ops: [1] });
});

test("front matter: rebuilt from the fields, quoted when needed, and read back", () => {
  const meta = { id: "cockpit.x", title: "Cofre: integração", summary: "Leia # antes", kind: "reference", tags: ["a", "b"], parent: "cockpit", status: "stable", updated: "2026-12-06" };
  const fm = buildFrontMatter(meta);
  assert.ok(fm.startsWith('---\nid: cockpit.x\ntitle: "Cofre: integração"\nsummary: "Leia # antes"\nkind: reference\ntags: [a, b]\nparent: cockpit\n'));
  const file = composeFile(meta, "\n\n# T\n\n## Contexto\n\nx\n");
  const s = splitFrontMatter(file);
  assert.equal(s.ok, true);
  assert.equal(s.fm.title, "Cofre: integração");
  assert.deepEqual(s.fm.tags, ["a", "b"]);
  assert.equal(bodyOf(file), "# T\n\n## Contexto\n\nx\n");
  assert.equal(fmValue("simples"), "simples");
  assert.equal(fmValue('com "aspas": sim'), "'com \"aspas\": sim'");
  assert.equal(splitFrontMatter("sem front matter").ok, false);
  assert.ok(!buildFrontMatter({ ...meta, parent: undefined }).includes("parent"));
});

test("localCheck: a good file passes; each rule of the schema is caught with its line", () => {
  assert.equal(hasError(localCheck(GOOD, { ids: new Set(["cockpit.api"]) })), false);
  const codes = (t, o) => localCheck(t, o).filter((p) => p.level === "erro").map((p) => p.code);
  assert.ok(codes(GOOD.replace("## Contexto", "## Outra")).includes("doc.context"));
  assert.ok(!codes(GOOD.replace("## Contexto", "## Context")).includes("doc.context"), "docs in English use ## Context");
  assert.ok(codes(GOOD.replace("id: cockpit.api.novo", "id: Cockpit Novo")).includes("fm.field"));
  assert.ok(codes(GOOD.replace("kind: guide", "kind: manual")).includes("fm.field"));
  assert.ok(codes(GOOD.replace("tags: [api, cofre]", "tags: [Api, cofre]")).includes("fm.field"));
  assert.ok(codes(GOOD.replace("updated: 2026-12-06", "updated: 2026-13-40")).includes("fm.field"));
  assert.ok(codes(GOOD.replace("status: draft\n", "status: draft\nextra: 1\n")).includes("fm.unknown_key"));
  assert.ok(codes(GOOD.replace("status: draft\n", "")).includes("fm.field"));
  assert.ok(codes("# so corpo").includes("fm.syntax"));
  assert.ok(codes(GOOD, { ids: new Set(["outro"]) }).includes("parent.missing"));
  assert.deepEqual(codes(GOOD.replace("parent: cockpit.api\n", ""), { isRoot: true }), []);
  const line = localCheck(GOOD.replace("kind: guide", "kind: manual"))[0].line;
  assert.equal(line, 5);
  const big = GOOD + "x".repeat(MAX_CONTENT_BYTES);
  assert.ok(codes(big).includes("content.too_big"));
  const over = GOOD.replace("Texto.", "y".repeat(13000));
  assert.ok(codes(over).includes("budget.doc"));
  assert.ok(codes(over.replace("kind: guide", "kind: index").replace("y".repeat(13000), "y".repeat(5000))).includes("budget.doc"));
  assert.ok(codes(`${GOOD}\u0000`).includes("content.chars"));
  // a heading inside a code fence does not count
  assert.deepEqual(codes(GOOD.replace("Texto.", "```\n## Falso\n```")), []);
});

test("slug, id, path and relative link helpers", () => {
  assert.equal(slugify("Passo a passo do zk!"), "passo-a-passo-do-zk");
  assert.equal(slugify("  Ação Rápida — v2 "), "acao-rapida-v2");
  assert.equal(slugify("x".repeat(80)).length, 40);
  assert.equal(slugify("!!!"), "");
  assert.equal(suggestId("cockpit.api", "novo"), "cockpit.api.novo");
  assert.equal(suggestId("cockpit.api", ""), "");
  assert.equal(childPath(".docs/INDEX.md", "api"), ".docs/api.md");
  assert.equal(childPath(".docs/api.md", "novo"), ".docs/api/novo.md");
  assert.equal(childPath(".docs/api/INDEX.md", "novo"), ".docs/api/novo.md");
  assert.equal(relPath(".docs/api.md", ".docs/api/novo.md"), "api/novo.md");
  assert.equal(relPath(".docs/api/alertas.md", ".docs/web.md"), "../web.md");
  for (const ok of [".docs/a.md", ".docs/a/b/c/d/e.md"]) assert.equal(validPath(ok), true, ok);
  for (const bad of ["docs/a.md", ".docs/a.txt", ".docs/../x.md", ".docs/_x.md", ".docs/.x.md", ".docs/a b.md", ".docs/a/b/c/d/e/f.md", "/etc/x.md", ".docs/_index.json", `.docs/${"a".repeat(200)}.md`]) assert.equal(validPath(bad), false, bad);
  assert.deepEqual(parseTagInput("API, cofre; cofre  x_y"), ["api", "cofre"]);
});

test("new doc template: filled front matter, draft, today and the skeleton", () => {
  const now = new Date(2026, 11, 6);
  const t = newDocTemplate({ id: "cockpit.api.novo", title: "Novo", summary: "S", kind: "guide", tags: ["api"], parent: "cockpit.api", now });
  assert.equal(todayISO(now), "2026-12-06");
  for (const frag of ["id: cockpit.api.novo", "parent: cockpit.api", "status: draft", "updated: 2026-12-06", "tags: [api]", "# Novo", "## Contexto", "## Regras", "## Exemplo"]) assert.ok(t.includes(frag), frag);
  assert.equal(hasError(localCheck(t, { ids: new Set(["cockpit.api"]) })), false);
});

test("delete facts: root is flagged, candidates for the children exclude the node and its descendants", () => {
  const idx = indexTree(TREE);
  assert.equal(nodeFacts(idx, "cockpit").isRoot, true);
  assert.equal(nodeFacts(idx, "cockpit.api").isRoot, false);
  assert.deepEqual(nodeFacts(idx, "cockpit.api").children.map((c) => c.id), ["cockpit.api.alertas", "cockpit.api.cofre"]);
  const ids = reparentCandidates(TREE, idx, "cockpit.api").map((o) => o.id);
  assert.deepEqual(ids, ["cockpit", "cockpit.web"]);
});

test("stateBlockers: delete needs the typed id and, with children, a destination; never the root; move needs a valid new path", () => {
  const f = [{ path: ".docs/api.md", id: "cockpit.api", baseSha: "1", loaded: "t", text: "t" }];
  assert.ok(stateBlockers({ op: "delete", files: f, hasChildren: false, confirmId: "" })[0].includes("Digite o id"));
  assert.deepEqual(stateBlockers({ op: "delete", files: f, hasChildren: false, confirmId: "cockpit.api" }), []);
  assert.ok(stateBlockers({ op: "delete", files: f, hasChildren: true, confirmId: "cockpit.api", reparentTo: "" }).some((m) => m.includes("tem filhos")));
  assert.deepEqual(stateBlockers({ op: "delete", files: f, hasChildren: true, confirmId: "cockpit.api", reparentTo: "cockpit.web" }), []);
  assert.ok(stateBlockers({ op: "delete", files: f, isRoot: true, confirmId: "cockpit.api" }).some((m) => m.includes("raiz")));
  assert.ok(stateBlockers({ op: "move", files: f, newPath: ".docs/api.md" }).some((m) => m.includes("igual")));
  assert.ok(stateBlockers({ op: "move", files: f, newPath: "api.txt" }).some((m) => m.includes("novo caminho")));
  assert.deepEqual(stateBlockers({ op: "move", files: f, newPath: ".docs/z.md" }), []);
  assert.ok(stateBlockers({ op: "update", files: f }).includes("Nada mudou ainda."));
  assert.ok(stateBlockers({ op: "create", files: [{ path: "x.md", text: "a", baseSha: null, loaded: "" }] }).some((m) => m.includes("caminho do arquivo novo")));
});

test("summary rows and totals: before and after tokens, automatic children, delete goes to zero", () => {
  const rows = summaryRows({ ops: [
    { op: "update", path: ".docs/a.md", bytes: 700, tokens: 200 },
    { op: "delete", path: ".docs/b.md", tokens: 5 },
    { op: "update", path: ".docs/c.md", bytes: 70, tokens: 20, auto: true },
    { op: "create", path: ".docs/d.md", bytes: 35, tokens: 10 },
  ] }, { ".docs/a.md": 150, ".docs/b.md": 90 });
  assert.deepEqual(rows.map((r) => [r.word, r.tokensBefore, r.tokensAfter]), [["alterar", 150, 200], ["excluir", 90, 0], ["alterar", null, 20], ["criar", 0, 10]]);
  assert.equal(rows[2].auto, true);
  const t = summaryTotals(rows.filter((r) => r.tokensBefore !== null));
  assert.deepEqual([t.before, t.after, t.files, t.known], [240, 210, 3, true]);
  assert.equal(summaryTotals(rows).known, false);
  assert.equal(estimateTokens(7), 2);
  assert.equal(estimateTokens(3500), 1000);
});

test("docsAccess: only the local hil; an unreadable session keeps the buttons off", () => {
  const ok = (p, mode = "local") => ({ ok: true, data: { principal: p, mode }, error: null });
  const hil = { kind: "human", is_owner: true, via: "local" };
  assert.equal(docsAccess(ok(hil)).allowed, true);
  assert.equal(docsAccess(ok({ ...hil, is_owner: false })).reason, "nao-dono");
  assert.equal(docsAccess(ok({ kind: "agent", is_owner: false })).reason, "nao-dono");
  assert.equal(docsAccess(ok(hil, "stub")).reason, "stub");
  assert.equal(docsAccess({ ok: false, error: { status: 401 } }).reason, "sem-sessao");
  assert.equal(docsAccess({ ok: false, error: { status: 500 } }).reason, "indisponivel");
  assert.equal(docsAccess(undefined).reason, "indisponivel");
  assert.equal(accessNotice(null), null);
  for (const r of ["sem-sessao", "stub", "nao-dono", "indisponivel"]) assert.ok(accessNotice(r).text.includes("mcmds cockpit-senha"));
});

test("mapChangeError: 401, 403, 409 (file changed and rule problems), 410, 413 (never reads HTML), 422 by field, 429", () => {
  const E = (status, detail) => Object.assign(new Error("x"), { status, detail });
  assert.equal(mapChangeError(E(401)).kind, "auth");
  assert.equal(mapChangeError(E(403, "só o hil")).kind, "forbidden");
  assert.equal(mapChangeError(E(403, "só o hil")).text, "só o hil");
  const c = mapChangeError(E(409, [{ field: "ops[0].base_sha256", message: "mudou", code: "conflict.base", path: ".docs/a.md", level: "error" }]));
  assert.equal(c.kind, "conflict");
  assert.equal(c.problems[0].path, ".docs/a.md");
  assert.equal(mapChangeError(E(409, [{ field: "ops", message: "link quebrado", code: "link.broken", path: ".docs/p.md", line: 9, level: "error" }])).kind, "refused");
  assert.equal(mapChangeError(E(409, "mudança está 'approved'")).text, "mudança está 'approved'");
  assert.equal(mapChangeError(E(410, "apagado")).kind, "gone");
  const big = mapChangeError(E(413, "<html><script>alert(1)</script></html>"));
  assert.equal(big.kind, "too_big");
  assert.ok(!big.text.includes("<"));
  const inv = mapChangeError(E(422, [{ field: "reason", message: "motivo curto" }, { field: "ops[0].content", message: "sem Contexto" }, { field: "ops[1].path", message: "caminho ruim" }, { field: "ops", message: "outro" }]));
  assert.deepEqual(inv.fields, { reason: "motivo curto", content: "sem Contexto", path: "caminho ruim", ops: "outro" });
  assert.equal(mapChangeError(E(429)).kind, "rate");
  assert.equal(mapChangeError(E(500, "x")).kind, "general");
});

test("change status: only applied with a commit is written; approved with a requested/approved job is waiting for the executor", () => {
  const job = (s) => ({ id: 1, state: s });
  for (const s of ["requested", "approved"]) {
    const st = changeStatus({ state: "approved", job: job(s) });
    assert.equal(st.waiting, true);
    assert.equal(st.written, false);
    assert.ok(st.words.includes("aguardando o executor"));
  }
  assert.equal(waitingExecutor({ state: "approved", job: job("running") }), false);
  assert.equal(waitingExecutor({ state: "proposed", job: job("requested") }), false);
  assert.equal(changeStatus({ state: "applied", commit: "abcdef1234" }).written, true);
  const bad = changeStatus({ state: "applied", commit: null });
  assert.equal(bad.written, false);
  assert.ok(!/^gravada/.test(bad.words));
  assert.equal(changeStatus({ state: "failed" }).tone, "fail");
  assert.equal(changeStatus({ state: "proposed" }).words, "proposta: falta aprovar");
  assert.equal(failureText({ result_code: "conflito", error: "mudou" }), "o arquivo mudou antes de gravar (conflito): mudou");
  assert.equal(failureText({ result_code: "novo" }), "novo");
});

test("reason, line range, text normalisation and the stamp", () => {
  assert.ok(validateReason("ab"));
  assert.ok(validateReason("a\nb c"));
  assert.ok(validateReason("x".repeat(201)));
  assert.equal(validateReason("motivo ok"), null);
  assert.deepEqual(lineRange("abc\ndef\nghi", 2), { start: 4, end: 7 });
  assert.deepEqual(lineRange("abc", 99), { start: 0, end: 3 });
  assert.equal(normalizeText("a\r\nb\rc"), "a\nb\nc");
  assert.notEqual(stamp("a"), stamp("b"));
});

function fakeTimers() {
  let id = 0;
  const q = new Map();
  return { set: (fn) => { id += 1; q.set(id, fn); return id; }, clear: (i) => q.delete(i), size: () => q.size,
    async runNext() { const [k, fn] = [...q][0]; q.delete(k); await fn(); } };
}

test("tracker: polls until a final state, then stops on its own", async () => {
  const timers = fakeTimers();
  const states = ["proposed", "approved", "applied"];
  const seen = [];
  const get = async () => ({ id: 3, state: states.shift(), commit: "abc" });
  const t = createTracker({ get, id: 3, timers, onChange: (c) => seen.push(c.state) });
  await t.start();
  assert.equal(timers.size(), 1);
  await timers.runNext();
  await timers.runNext();
  assert.deepEqual(seen, ["proposed", "approved", "applied"]);
  assert.equal(timers.size(), 0);
  assert.equal(t.running, false);
});

test("tracker: stuck waiting for the executor stops after a few tries (idle) and 'again' restarts it", async () => {
  const timers = fakeTimers();
  const idle = [];
  let calls = 0;
  const get = async () => { calls += 1; return { id: 3, state: "approved", job: { state: "approved" } }; };
  const t = createTracker({ get, id: 3, timers, maxTries: 3, onChange: (c, m) => { if (m.idle) idle.push(c.state); } });
  await t.start();
  await timers.runNext();
  await timers.runNext();
  assert.equal(calls, 3);
  assert.deepEqual(idle, ["approved"]);
  assert.equal(timers.size(), 0);
  await t.again();
  assert.equal(calls, 4);
  assert.equal(timers.size(), 1);
  t.stop();
  assert.equal(timers.size(), 0);
});

test("tracker: errors are reported without ending the poll; stop() drops a late answer", async () => {
  const timers = fakeTimers();
  const errs = [];
  const seen = [];
  let n = 0;
  let release;
  const get = () => { n += 1; if (n === 1) return Promise.reject(new Error("rede")); return new Promise((res) => { release = () => res({ id: 1, state: "applied", commit: "abc" }); }); };
  const t = createTracker({ get, id: 1, timers, onChange: (c) => seen.push(c.state), onError: (e) => errs.push(e.message) });
  await t.start();
  assert.deepEqual(errs, ["rede"]);
  assert.equal(timers.size(), 1);
  const second = timers.runNext();
  await new Promise((r) => setImmediate(r));
  t.stop();
  release();
  await second;
  assert.deepEqual(seen, []);
});
