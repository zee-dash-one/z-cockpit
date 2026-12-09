import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { all, byTag } from "./kn-helpers.js";
import { openWorkbench, writeBar, newDocButton, changesPanel, changeCard, fetchFile } from "../lib/kn-edit-ui.js";
import { indexTree } from "../lib/kn-data.js";
import { todayISO } from "../lib/kn-edit.js";

beforeEach(() => installFakeDom());

const nd = (id, path, children = [], extra = {}) => ({ id, path, title: id, kind: "reference", tags: [], tokens: 10, children_count: children.length, children, ...extra });
const TREE = { project: "z-cockpit", root: nd("cockpit", ".docs/INDEX.md", [nd("cockpit.api", ".docs/api.md", [nd("cockpit.api.alertas", ".docs/api/alertas.md", [], { tags: ["api"] }), nd("cockpit.api.cofre", ".docs/api/cofre.md")]), nd("cockpit.web", ".docs/web.md")]), orphans: [], legacy: [] };
const INDEX = indexTree(TREE);
const OK = { allowed: true, reason: null };
const E = (status, detail) => Object.assign(new Error(`falha ${status}`), { status, detail });
const tick = () => new Promise((r) => setImmediate(r));
const settle = async () => { for (let i = 0; i < 6; i += 1) await tick(); };
const slot = (node, name) => all(node, (n) => n.getAttribute && n.getAttribute("data-slot") === name)[0];
const btn = (node, label) => byTag(node, "button").find((b) => b.textContent === label);
const off = (el) => el.attributes.has("disabled");
const input = (node, startsWith) => byTag(node, "input").find((i) => (i.getAttribute("id") || "").startsWith(startsWith));
const select = (node, startsWith) => byTag(node, "select").find((i) => (i.getAttribute("id") || "").startsWith(startsWith));
const typeIn = (el, v) => { el.value = v; el.dispatch("input"); };

const docOf = (id, path, extra = {}) => ({ id, path, title: `Título ${id}`, summary: "Resumo", kind: "reference", tags: ["api"], parent: "cockpit", status: "stable", updated: "2026-12-01", sha256: `sha-${id}`, tokens: 100, content: "# Alertas\n\n## Contexto\n\nTexto original.\n", ...extra });
const DOCS = () => ({
  "cockpit.api.alertas": docOf("cockpit.api.alertas", ".docs/api/alertas.md", { parent: "cockpit.api" }),
  "cockpit.api": docOf("cockpit.api", ".docs/api.md", { content: "# API\n\n## Contexto\n\nfilhos.\n\n- [Alertas](api/alertas.md)\n" }),
  "cockpit.web": docOf("cockpit.web", ".docs/web.md"),
});

function fakeTimers() {
  let id = 0;
  const q = new Map();
  return { set: (fn) => { id += 1; q.set(id, fn); return id; }, clear: (i) => q.delete(i), size: () => q.size,
    async flush() { const list = [...q.values()]; q.clear(); for (const fn of list) fn(); await settle(); } };
}

function make(over = {}) {
  const calls = [];
  const docs = over.docs || DOCS();
  const api = async (path, opts = {}) => {
    const method = opts.method || "GET";
    calls.push({ path, method, body: opts.body, opts });
    const base = path.split("?")[0];
    if (method === "GET" && base.startsWith("knowledge/doc/")) { const d = docs[decodeURIComponent(base.slice(14))]; if (!d) throw E(404, "não encontrado"); return d; }
    if (method === "GET" && base === "knowledge/doc") { const p = new URLSearchParams(path.split("?")[1]).get("path"); const d = Object.values(docs).find((x) => x.path === p); if (!d) throw E(404, "não encontrado"); return d; }
    if (base === "knowledge/validate") return over.validate ? over.validate(opts.body, calls) : { ok: true, errors: [], warnings: [], ops: (opts.body.ops || []).map((o) => ({ op: o.op, path: o.path, new_path: o.new_path || null, bytes: 700, tokens: 200 })) };
    if (base === "knowledge/changes" && method === "POST") return over.changes ? over.changes(opts.body) : { id: 7, state: "proposed", reason: opts.body.reason, ops: opts.body.ops.map((o) => ({ op: o.op, path: o.path, bytes: 700, tokens: 200 })), job: { id: 1, state: "requested" }, requested_at: new Date().toISOString() };
    if (base === "knowledge/changes/7/approve") return over.approve ? over.approve() : { id: 7, state: "approved", reason: "r", job: { id: 1, state: "approved" } };
    if (base === "knowledge/changes/7/reject") return { id: 7, state: "rejected" };
    if (base === "knowledge/changes/7") return over.change ? over.change() : { id: 7, state: "approved", reason: "r", job: { id: 1, state: "approved" } };
    if (base === "knowledge/changes") return over.list ? over.list() : { changes: [] };
    throw E(404, "?");
  };
  const posts = () => calls.filter((c) => c.method === "POST" && /knowledge\/changes/.test(c.path));
  const confirms = [];
  const answers = over.answers || [];
  const confirm = async (o) => { confirms.push(o); return answers.length ? answers.shift() : true; };
  const timers = fakeTimers();
  const notes = [];
  return { api, calls, posts, confirm, confirms, answers, timers, notes, notify: (...a) => notes.push(a) };
}

async function open(t, mode, extra = {}) {
  const wb = openWorkbench({ mode, project: "z-cockpit", proj: TREE, index: INDEX, target: { id: "cockpit.api.alertas" }, api: t.api, confirm: t.confirm, timers: t.timers, notify: t.notify, access: OK, ...extra });
  await wb.ready;
  await settle();
  return wb;
}
const reasonOf = (wb) => byTag(wb.node, "input").find((i) => (i.getAttribute("placeholder") || "").startsWith("por que"));
async function edited(t, wb, text = "\nlinha nova\n") {
  const ta = byTag(wb.node, "textarea")[0];
  ta.value += text; ta.dispatch("input");
  await t.timers.flush();
  typeIn(reasonOf(wb), "ajuste do texto");
  return ta;
}

// ---------------------------------------------------------------- buttons

test("writeBar: enabled for the local hil; disabled with the `mcmds cockpit-senha` notice otherwise; root has no move or delete", () => {
  const fired = [];
  const actions = { onEdit: () => fired.push("e"), onMove: () => fired.push("m"), onDelete: () => fired.push("d"), onNew: () => fired.push("n") };
  const on = writeBar({ access: OK, actions });
  const bs = byTag(on, "button");
  assert.deepEqual(bs.map((b) => b.textContent), ["Editar", "Mover ou renomear", "Excluir", "Novo filho deste documento"]);
  assert.ok(bs.every((b) => !off(b)));
  bs.forEach((b) => b.dispatch("click"));
  assert.deepEqual(fired, ["e", "m", "d", "n"]);
  const root = writeBar({ access: OK, actions, isRoot: true });
  assert.deepEqual(byTag(root, "button").map((b) => b.textContent), ["Editar", "Novo filho deste documento"]);
  for (const reason of ["stub", "nao-dono", "sem-sessao", "indisponivel"]) {
    const bar = writeBar({ access: { allowed: false, reason }, actions });
    assert.ok(byTag(bar, "button").every(off), reason);
    byTag(bar, "button").forEach((b) => b.dispatch("click"));
    assert.ok(bar.textContent.includes("mcmds cockpit-senha"));
    assert.ok(bar.textContent.includes("Somente leitura"));
  }
  assert.deepEqual(fired, ["e", "m", "d", "n"]);
  const legacy = writeBar({ access: OK, actions, legacy: true });
  assert.ok(byTag(legacy, "button").every(off));
  assert.ok(byTag(legacy, "button")[0].getAttribute("title").includes("legado"));
  assert.ok(off(newDocButton({ access: { allowed: false, reason: "stub" }, onNew: () => fired.push("x") })));
  assert.ok(!off(newDocButton({ access: OK, onNew: () => {} })));
});

test("writeBar: a doc from an extra root (.docs/zk.json) is read-only: every button off, with the notice", () => {
  const fired = [];
  const actions = { onEdit: () => fired.push("e"), onMove: () => fired.push("m"), onDelete: () => fired.push("d"), onNew: () => fired.push("n") };
  const bar = writeBar({ access: OK, actions, readOnly: true });
  const bs = byTag(bar, "button");
  assert.ok(bs.length === 4 && bs.every(off));
  bs.forEach((b) => b.dispatch("click"));
  assert.deepEqual(fired, []);
  assert.ok(bs[0].getAttribute("title").includes("raiz extra"));
  assert.ok(slot(bar, "read-only-root") && bar.textContent.includes("Somente leitura"));
  assert.ok(byTag(writeBar({ access: OK, actions }), "button").every((b) => !off(b)));
});

// ---------------------------------------------------------------- full flow, one button

test("edit: loads the whole file, validates live (debounced), saves after one confirmation; shows 'aguardando o executor'", async () => {
  const t = make();
  const wb = await open(t, "update");
  const ta = byTag(wb.node, "textarea")[0];
  assert.ok(ta.value.startsWith("---\nid: cockpit.api.alertas\ntitle: Título cockpit.api.alertas\n"));
  assert.ok(ta.value.includes("# Alertas\n\n## Contexto\n\nTexto original."));
  assert.deepEqual(t.calls.map((c) => c.path), ["knowledge/doc/cockpit.api.alertas?project=z-cockpit"]);
  assert.ok(off(btn(wb.node, "Salvar")));

  ta.value += "\nlinha nova\n"; ta.dispatch("input");
  ta.value += "mais\n"; ta.dispatch("input");
  assert.equal(t.calls.filter((c) => c.path === "knowledge/validate").length, 0); // debounce: nothing asked yet
  assert.equal(t.timers.size(), 1);
  await t.timers.flush();
  const v = t.calls.filter((c) => c.path === "knowledge/validate");
  assert.equal(v.length, 1);
  assert.deepEqual(v[0].body, { project: "z-cockpit", ops: [{ op: "update", path: ".docs/api/alertas.md", content: ta.value, base_sha256: "sha-cockpit.api.alertas" }] });
  assert.equal(v[0].opts.redirectOn401, false);
  assert.ok(!off(btn(wb.node, "Salvar")), "the reason is optional");
  typeIn(reasonOf(wb), "ajuste do texto");

  // a cancelled confirmation writes nothing
  t.answers.push(false);
  btn(wb.node, "Salvar").dispatch("click");
  await settle();
  assert.equal(t.confirms.length, 1);
  assert.equal(t.confirms[0].confirmLabel, "Salvar");
  const sum = t.confirms[0].body.textContent;
  assert.ok(sum.includes(".docs/api/alertas.md") && sum.includes("100 → 200 tok") && sum.includes("1 arquivo") && sum.includes("git revert"));
  assert.equal(t.posts().length, 0);

  // one confirmation: request and approval in sequence
  btn(wb.node, "Salvar").dispatch("click");
  await settle();
  assert.equal(t.confirms.length, 2);
  assert.deepEqual(t.posts().map((p) => p.path), ["knowledge/changes", "knowledge/changes/7/approve"]);
  assert.deepEqual(t.posts()[0].body, { project: "z-cockpit", reason: "ajuste do texto", ops: v[0].body.ops });
  assert.ok(off(ta), "the editor is frozen after saving");
  const after = slot(wb.node, "change-card").textContent;
  assert.ok(after.includes("Aguardando o executor") && after.includes("z-cockpit-docs-writer") && after.includes("deploy/README.md"));
  assert.ok(!/gravada no commit/i.test(after));
  assert.equal(slot(wb.node, "change-card").getAttribute("data-state"), "approved");
  assert.ok(t.timers.size() >= 1, "polls GET /changes/7 lightly");
  await t.timers.flush();
  assert.ok(t.calls.some((c) => c.path === "knowledge/changes/7" && c.method === "GET"));
  wb.dispose();
  assert.equal(t.timers.size(), 0);
});

test("a change that ends 'applied' with a commit is the only thing shown as written; failed shows the code and the error", () => {
  const ok = changeCard({ id: 1, state: "applied", commit: "0123456789abcdef", reason: "r" }).textContent;
  assert.ok(ok.includes("Gravada no commit 01234567"));
  const noCommit = changeCard({ id: 1, state: "applied", commit: null }).textContent;
  assert.ok(!noCommit.includes("Gravada no commit") && noCommit.includes("sem commit"));
  const bad = changeCard({ id: 2, state: "failed", result_code: "sujo", error: "mudança em .docs" }).textContent;
  assert.ok(bad.includes("(sujo)") && bad.includes("mudança em .docs") && bad.includes("não está nos docs"));
  const wait = changeCard({ id: 3, state: "approved", job: { state: "requested" } }, { idle: true }).textContent;
  assert.ok(wait.includes("Aguardando o executor") && wait.includes("Verificar de novo"));
  assert.ok(changeCard({ id: 4, state: "rejected" }).textContent.includes("nada foi gravado"));
  assert.ok(changeCard({ id: 5, state: "expired" }).textContent.includes("expirou"));
});

test("the polling gives up after a few tries and the card still says the executor is missing (never 'gravada')", async () => {
  const t = make();
  const wb = await open(t, "update");
  await edited(t, wb);
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  for (let i = 0; i < 12; i += 1) await t.timers.flush();
  assert.equal(t.timers.size(), 0);
  const text = slot(wb.node, "change-card").textContent;
  assert.ok(text.includes("Parei de consultar") && text.includes("Aguardando o executor"));
  assert.ok(btn(wb.node, "Verificar de novo"));
  assert.ok(!/gravada no commit/i.test(text));
  btn(wb.node, "Verificar de novo").dispatch("click"); await settle();
  assert.ok(t.timers.size() >= 1);
  wb.dispose();
});

test("applied by the executor: the poll stops and the commit is shown", async () => {
  const t = make({ change: () => ({ id: 7, state: "applied", commit: "feedfacecafe1234", job: { state: "done" } }) });
  const wb = await open(t, "update");
  await edited(t, wb);
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  await t.timers.flush();
  assert.ok(slot(wb.node, "change-card").textContent.includes("Gravada no commit feedface"));
  assert.equal(t.timers.size(), 0);
  assert.ok(btn(wb.node, "Concluir"));
});

// ---------------------------------------------------------------- live validation

test("a stale validate answer never overrides the newer one", async () => {
  const pending = [];
  const t = make({ validate: (body) => new Promise((res) => { pending.push({ body, res }); }) });
  const wb = await open(t, "update");
  const ta = byTag(wb.node, "textarea")[0];
  ta.value += "\nA\n"; ta.dispatch("input");
  await t.timers.flush();
  ta.value += "B\n"; ta.dispatch("input");
  await t.timers.flush();
  assert.equal(pending.length, 2);
  typeIn(reasonOf(wb), "ajuste do texto");
  pending[1].res({ ok: true, errors: [], warnings: [], ops: [{ op: "update", path: ".docs/api/alertas.md", bytes: 70, tokens: 20 }] });
  await settle();
  assert.ok(!off(btn(wb.node, "Salvar")));
  pending[0].res({ ok: false, errors: [{ level: "error", code: "link.broken", path: ".docs/api/alertas.md", msg: "VELHO", line: 3 }], warnings: [] });
  await settle();
  assert.ok(!off(btn(wb.node, "Salvar")));
  assert.ok(!slot(wb.node, "problems").textContent.includes("VELHO"));
  // and editing again invalidates the accepted answer at once: no send on a text the server did not see
  ta.value += "C\n"; ta.dispatch("input");
  assert.ok(off(btn(wb.node, "Salvar")));
  wb.dispose();
});

test("errors from the server and local errors block the send; problems are clickable and move the cursor; warnings allow it", async () => {
  const t = make({ validate: () => ({ ok: false, errors: [{ level: "error", code: "doc.context", path: ".docs/api/alertas.md", line: 7, msg: "falta Contexto", introduced: true }], warnings: [] }) });
  const wb = await open(t, "update");
  const ta = await edited(t, wb);
  const list = slot(wb.node, "problem-list");
  assert.ok(list.textContent.includes("doc.context") && list.textContent.includes("falta Contexto") && list.textContent.includes("erro"));
  const jump = byTag(list, "button").find((b) => b.textContent === ".docs/api/alertas.md:7");
  const sel = [];
  ta.setSelectionRange = (a, b) => sel.push([a, b]);
  ta.focus = () => sel.push("focus");
  jump.dispatch("click");
  const lines = ta.value.split("\n");
  const start = lines.slice(0, 6).join("\n").length + 1;
  assert.deepEqual(sel, ["focus", [start, start + lines[6].length]]);
  assert.ok(off(btn(wb.node, "Salvar")));
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  assert.equal(t.confirms.length, 0);
  assert.equal(t.posts().length, 0);
  // local error (Contexto removed): the server is not even asked
  const before = t.calls.length;
  ta.value = ta.value.replace("## Contexto", "## Outra"); ta.dispatch("input");
  await t.timers.flush();
  assert.equal(t.calls.length, before);
  assert.ok(slot(wb.node, "problems").textContent.includes("local") === false && slot(wb.node, "problems").textContent.includes("doc.context"));
  wb.dispose();

  const t2 = make({ validate: () => ({ ok: true, errors: [], warnings: [{ level: "warning", code: "budget.context", path: ".docs/api/alertas.md", msg: "Contexto longo" }], ops: [] }) });
  const wb2 = await open(t2, "update");
  await edited(t2, wb2);
  assert.ok(slot(wb2.node, "problems").textContent.includes("Contexto longo") && slot(wb2.node, "problems").textContent.includes("aviso"));
  assert.ok(!off(btn(wb2.node, "Salvar")));
  wb2.dispose();
});

test("the size meter shows bytes and tokens against the budget of the level", async () => {
  const t = make();
  const wb = await open(t, "update");
  const m = all(wb.node, (n) => n.getAttribute && n.getAttribute("role") === "meter")[0];
  assert.ok(m.getAttribute("aria-valuetext").includes("12288") && m.getAttribute("aria-valuetext").includes("tok"));
  const ta = byTag(wb.node, "textarea")[0];
  ta.value = `${ta.value}${"x".repeat(13000)}`; ta.dispatch("input");
  const m2 = all(wb.node, (n) => n.getAttribute && n.getAttribute("role") === "meter")[0];
  assert.ok(m2.getAttribute("aria-valuetext").startsWith("Crítico"));
  assert.ok(slot(wb.node, "problems").textContent.includes("budget.doc"));
  wb.dispose();
});

// ---------------------------------------------------------------- create, guided

test("create: guided form fills id, path and front matter; editing the text stops the sync; the body is a create op", async () => {
  const t = make();
  const wb = await open(t, "create", { parentId: "cockpit.api" });
  const ta = byTag(wb.node, "textarea")[0];
  typeIn(input(wb.node, "kn-f-title"), "Passo a passo do zk");
  assert.equal(wb.form.id, "cockpit.api.passo-a-passo-do-zk");
  assert.equal(wb.form.path, ".docs/api/passo-a-passo-do-zk.md");
  assert.equal(input(wb.node, "kn-f-id").value, "cockpit.api.passo-a-passo-do-zk");
  for (const frag of ["id: cockpit.api.passo-a-passo-do-zk", "title: Passo a passo do zk", "parent: cockpit.api", "status: draft", `updated: ${todayISO()}`, "## Contexto", "# Passo a passo do zk"]) assert.ok(ta.value.includes(frag), frag);
  const parent = select(wb.node, "kn-f-parent");
  parent.value = "cockpit.web"; parent.dispatch("change");
  assert.equal(wb.form.id, "cockpit.web.passo-a-passo-do-zk");
  assert.equal(wb.form.path, ".docs/web/passo-a-passo-do-zk.md");
  assert.ok(ta.value.includes("parent: cockpit.web"));
  const kind = select(wb.node, "kn-f-kind");
  kind.value = "runbook"; kind.dispatch("change");
  assert.ok(ta.value.includes("kind: runbook"));
  typeIn(input(wb.node, "kn-f-tags"), "Cofre, api x_y");
  assert.deepEqual(wb.form.tags, ["cofre", "api"]);
  assert.ok(ta.value.includes("tags: [cofre, api]"));
  const sugg = byTag(wb.node, "button").find((b) => b.textContent === "#api");
  assert.ok(sugg, "tag already used in the tree is suggested");
  typeIn(input(wb.node, "kn-f-summary"), "O que é e quando ler");
  assert.ok(ta.value.includes("summary: O que é e quando ler"));
  // the user edits the text: the form stops rewriting it, and a manual id sticks
  ta.value += "\nminha nota\n"; ta.dispatch("input");
  typeIn(input(wb.node, "kn-f-title"), "Outro título");
  assert.ok(ta.value.includes("minha nota") && ta.value.includes("# Passo a passo do zk"));
  typeIn(input(wb.node, "kn-f-id"), "cockpit.web.meu-id");
  typeIn(input(wb.node, "kn-f-title"), "Terceiro");
  assert.equal(wb.form.id, "cockpit.web.meu-id");
  await t.timers.flush();
  const v = t.calls.filter((c) => c.path === "knowledge/validate").pop();
  assert.equal(v.body.ops[0].op, "create");
  assert.equal(v.body.ops[0].path, ".docs/web/terceiro.md");
  assert.equal(v.body.ops[0].content, wb.state.files[0].text);
  assert.equal("base_sha256" in v.body.ops[0], false);
  // "Refazer o modelo" asks before dropping the typed text
  t.answers.push(false);
  btn(wb.node, "Refazer o modelo a partir dos campos").dispatch("click"); await settle();
  assert.ok(ta.value.includes("minha nota"));
  btn(wb.node, "Refazer o modelo a partir dos campos").dispatch("click"); await settle();
  assert.ok(!ta.value.includes("minha nota"));
  wb.dispose();
});

test("create: 'Linkar no pai' opens the parent in the same change and appends a relative link", async () => {
  const t = make();
  const wb = await open(t, "create", { parentId: "cockpit.api" });
  typeIn(input(wb.node, "kn-f-title"), "Novo nó");
  btn(wb.node, "Linkar no pai (abre o pai nesta mudança)").dispatch("click"); await settle();
  assert.equal(wb.state.files.length, 2);
  assert.ok(wb.state.files[1].text.endsWith("- [Novo nó](api/novo-no.md): quando ler\n"));
  await t.timers.flush();
  const ops = t.calls.filter((c) => c.path === "knowledge/validate").pop().body.ops;
  assert.deepEqual(ops.map((o) => [o.op, o.path]), [["create", ".docs/api/novo-no.md"], ["update", ".docs/api.md"]]);
  assert.equal(ops[1].base_sha256, "sha-cockpit.api");
  wb.dispose();
});

// ---------------------------------------------------------------- delete and move

test("delete: needs the typed id; a node with children forces choosing the new parent (never itself or a child); sends reparent_children_to", async () => {
  const t = make();
  const wb = await open(t, "delete", { target: { id: "cockpit.api" } });
  const sel = select(wb.node, "kn-rp");
  const options = byTag(sel, "option").map((o) => o.getAttribute("value"));
  assert.deepEqual(options, ["", "cockpit", "cockpit.web"]);
  assert.ok(slot(wb.node, "reparent").textContent.includes("2 filhos"));
  typeIn(reasonOf(wb), "tirar o nó obsoleto");
  await t.timers.flush();
  assert.equal(t.calls.filter((c) => c.path === "knowledge/validate").length, 0, "no local blocker released: not even asked");
  assert.ok(off(btn(wb.node, "Salvar")));
  typeIn(input(wb.node, "kn-dc"), "cockpit.api");
  assert.ok(off(btn(wb.node, "Salvar")));
  sel.value = "cockpit.web"; sel.dispatch("change");
  await t.timers.flush();
  const v = t.calls.filter((c) => c.path === "knowledge/validate").pop();
  assert.deepEqual(v.body.ops, [{ op: "delete", path: ".docs/api.md", base_sha256: "sha-cockpit.api", reparent_children_to: "cockpit.web" }]);
  assert.ok(!off(btn(wb.node, "Salvar")));
  typeIn(input(wb.node, "kn-dc"), "cockpit.ap");
  assert.ok(off(btn(wb.node, "Salvar")));
  typeIn(input(wb.node, "kn-dc"), "cockpit.api");
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  assert.deepEqual(t.posts()[0].body.ops[0].reparent_children_to, "cockpit.web");
  wb.dispose();
});

test("delete a leaf: no reparent field; the parent that still links it is offered for editing in the same change", async () => {
  const t = make({ validate: () => ({ ok: false, errors: [{ level: "error", code: "link.broken", path: ".docs/api.md", line: 6, msg: "link para api/alertas.md não existe", introduced: true }], warnings: [], ops: [] }) });
  const wb = await open(t, "delete", { target: { id: "cockpit.api.alertas" } });
  assert.equal(slot(wb.node, "reparent"), undefined);
  typeIn(input(wb.node, "kn-dc"), "cockpit.api.alertas");
  typeIn(reasonOf(wb), "tirar o nó");
  await t.timers.flush();
  assert.deepEqual(t.calls.filter((c) => c.path === "knowledge/validate").pop().body.ops, [{ op: "delete", path: ".docs/api/alertas.md", base_sha256: "sha-cockpit.api.alertas" }]);
  const edit = btn(wb.node, "Editar este arquivo nesta mudança");
  assert.ok(edit);
  edit.dispatch("click"); await settle();
  assert.ok(t.calls.some((c) => c.path.startsWith("knowledge/doc?") && c.path.includes("path=.docs%2Fapi.md")));
  assert.equal(wb.state.files.length, 2);
  const extra = byTag(slot(wb.node, "extras"), "textarea")[0];
  extra.value = extra.value.replace("- [Alertas](api/alertas.md)\n", ""); extra.dispatch("input");
  await t.timers.flush();
  const ops = t.calls.filter((c) => c.path === "knowledge/validate").pop().body.ops;
  assert.deepEqual(ops.map((o) => o.op), ["delete", "update"]);
  assert.equal(ops[1].path, ".docs/api.md");
  wb.dispose();
});

test("the root is never moved or deleted", async () => {
  for (const mode of ["delete", "move"]) {
    const t = make();
    const wb = await open(t, mode, { target: { id: "cockpit" } });
    assert.ok(wb.node.textContent.includes("nunca"));
    assert.equal(t.calls.length, 0);
    assert.equal(btn(wb.node, "Salvar"), undefined);
  }
});

test("move: keeps the id, warns about links, sends move with the new path (content only if asked) and shows the server's link error", async () => {
  const t = make({ validate: (b) => ({ ok: false, errors: [{ level: "error", code: "link.broken", path: ".docs/api.md", line: 6, msg: "link quebrado", introduced: true }], warnings: [], ops: [] }) });
  const wb = await open(t, "move");
  const panel = slot(wb.node, "move");
  assert.ok(panel.textContent.includes("O id é mantido") && panel.textContent.includes("Links que apontam para o arquivo antigo quebram") && panel.textContent.includes("na mesma mudança"));
  assert.equal(byTag(wb.node, "textarea").length, 0);
  typeIn(input(wb.node, "kn-mv"), ".docs/web/alertas.md");
  typeIn(reasonOf(wb), "reorganizar a área");
  await t.timers.flush();
  assert.deepEqual(t.calls.filter((c) => c.path === "knowledge/validate").pop().body.ops, [{ op: "move", path: ".docs/api/alertas.md", new_path: ".docs/web/alertas.md", base_sha256: "sha-cockpit.api.alertas" }]);
  assert.ok(slot(wb.node, "problems").textContent.includes("link quebrado"));
  assert.ok(off(btn(wb.node, "Salvar")));
  typeIn(input(wb.node, "kn-mv"), "alertas.txt");
  assert.ok(off(btn(wb.node, "Salvar")));
  const edit = input(wb.node, "kn-mvc"); edit.checked = true; edit.dispatch("change");
  assert.equal(byTag(wb.node, "textarea").length, 1);
  typeIn(input(wb.node, "kn-mv"), ".docs/web/alertas.md");
  await t.timers.flush();
  assert.equal(t.calls.filter((c) => c.path === "knowledge/validate").pop().body.ops[0].content, wb.state.files[0].text);
  wb.dispose();
});

// ---------------------------------------------------------------- errors of the write routes

async function ready(t, status, detail) {
  const wb = await open(t, "update");
  await edited(t, wb);
  assert.ok(!off(btn(wb.node, "Salvar")));
  return wb;
}

test("409 conflict.base: reloads the new version and keeps the user's text to compare or reuse", async () => {
  const docs = DOCS();
  const t = make({ docs, changes: () => { docs["cockpit.api.alertas"] = { ...docs["cockpit.api.alertas"], sha256: "sha-novo", content: "# Alertas\n\n## Contexto\n\nTexto de OUTRA pessoa.\n" }; throw E(409, [{ field: "ops[0].base_sha256", message: "o arquivo mudou", code: "conflict.base", path: ".docs/api/alertas.md", level: "error" }]); } });
  const wb = await ready(t);
  const mine = byTag(wb.node, "textarea")[0].value;
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  assert.ok(slot(wb.node, "errors").textContent.includes("O arquivo mudou"));
  assert.ok(byTag(wb.node, "textarea")[0].value.includes("Texto de OUTRA pessoa."));
  assert.equal(wb.state.files[0].baseSha, "sha-novo");
  const kept = slot(wb.node, "conflict");
  const keptTa = byTag(kept, "textarea")[0];
  assert.equal(keptTa.value, mine);
  assert.ok(keptTa.attributes.has("readonly"));
  assert.ok(kept.textContent.includes("preservado"));
  btn(kept, "Usar o meu texto sobre a versão nova").dispatch("click");
  assert.equal(byTag(wb.node, "textarea")[0].value, mine);
  assert.equal(wb.state.files[0].text, mine);
  await t.timers.flush();
  assert.equal(t.calls.filter((c) => c.path === "knowledge/validate").pop().body.ops[0].base_sha256, "sha-novo");
  wb.dispose();
});

for (const [status, mark] of [[401, "sessão"], [403, "recusou"]]) {
  test(`${status} on propose turns the form off with the notice (late session loss)`, async () => {
    const t = make({ changes: () => { throw E(status, "só o hil"); } });
    const wb = await ready(t);
    btn(wb.node, "Salvar").dispatch("click"); await settle();
    assert.equal(t.posts().length, 1);
    assert.ok(off(byTag(wb.node, "textarea")[0]) && off(btn(wb.node, "Salvar")) && off(reasonOf(wb)));
    const n = slot(wb.node, "notice").textContent;
    assert.ok(n.includes("mcmds cockpit-senha") && n.toLowerCase().includes(mark === "sessão" ? "sessão" : "recusou"));
    wb.dispose();
  });
}

for (const [status, detail, expect] of [
  [413, "<html><body>Request Entity Too Large</body></html>", "64 KB"],
  [429, "20 mudanças abertas", "limite é 20"],
  [410, "conteúdo apagado", "já foi apagado"],
  [422, [{ field: "reason", message: "motivo curto demais" }], "recusou os campos"],
  [500, "boom", "falha 500"],
]) {
  test(`${status} on propose is shown in Portuguese, as text, and the editor stays usable`, async () => {
    const t = make({ changes: () => { throw E(status, detail); } });
    const wb = await ready(t);
    btn(wb.node, "Salvar").dispatch("click"); await settle();
    const text = slot(wb.node, "errors").textContent;
    assert.ok(text.includes(expect), text);
    assert.ok(!text.includes("<html>"));
    assert.ok(!off(byTag(wb.node, "textarea")[0]));
    if (status === 422) assert.equal(all(wb.node, (n) => (n.getAttribute("class") || "") === "z-field__error").find((n) => n.textContent)?.textContent, "motivo curto demais");
    wb.dispose();
  });
}

test("approve answering 409 (file changed) keeps the proposal, says so and reloads; 403 locks", async () => {
  const docs = DOCS();
  const t = make({ docs, approve: () => { docs["cockpit.api.alertas"] = { ...docs["cockpit.api.alertas"], sha256: "sha-2" }; throw E(409, [{ field: "ops[0].base_sha256", message: "mudou", code: "conflict.base", path: ".docs/api/alertas.md", level: "error" }]); } });
  const wb = await ready(t);
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  assert.ok(slot(wb.node, "change-card").textContent.includes("Rejeite esta proposta"));
  assert.equal(wb.state.files[0].baseSha, "sha-2");
  wb.dispose();
  const t2 = make({ approve: () => { throw E(403, "sessão emprestada"); } });
  const wb2 = await ready(t2);
  btn(wb2.node, "Salvar").dispatch("click"); await settle();
  assert.ok(slot(wb2.node, "notice").textContent.includes("mcmds cockpit-senha"));
  assert.ok(off(btn(wb2.node, "Aprovar e gravar")));
  wb2.dispose();
});

test("validate answering 401 or 403 turns the form off; other failures only say validation is unavailable", async () => {
  const t = make({ validate: () => { throw E(401); } });
  const wb = await open(t, "update");
  const ta = byTag(wb.node, "textarea")[0];
  ta.value += "x"; ta.dispatch("input"); await t.timers.flush();
  assert.ok(off(ta));
  assert.ok(slot(wb.node, "notice").textContent.includes("mcmds cockpit-senha"));
  wb.dispose();
  const t2 = make({ validate: () => { throw E(500, "x"); } });
  const wb2 = await open(t2, "update");
  const ta2 = byTag(wb2.node, "textarea")[0];
  ta2.value += "x"; ta2.dispatch("input"); await t2.timers.flush();
  assert.ok(!off(ta2));
  assert.ok(slot(wb2.node, "problems").textContent.includes("indisponível"));
  typeIn(reasonOf(wb2), "motivo ok");
  assert.ok(off(btn(wb2.node, "Salvar")));
  wb2.dispose();
});

test("the reason is optional, but a bad one (too short, too long, two lines) blocks saving", async () => {
  const t = make();
  const wb = await open(t, "update");
  const ta = byTag(wb.node, "textarea")[0];
  ta.value += "x"; ta.dispatch("input"); await t.timers.flush();
  for (const bad of ["ab", "a".repeat(201), "duas\nlinhas"]) { typeIn(reasonOf(wb), bad); assert.ok(off(btn(wb.node, "Salvar")), JSON.stringify(bad)); }
  typeIn(reasonOf(wb), "motivo bom");
  assert.ok(!off(btn(wb.node, "Salvar")));
  wb.dispose();
});

test("session denied: the workbench is born off and sends nothing", async () => {
  const t = make();
  const wb = await open(t, "update", { access: { allowed: false, reason: "stub" } });
  assert.ok(off(byTag(wb.node, "textarea")[0]) && off(btn(wb.node, "Salvar")));
  assert.ok(slot(wb.node, "notice").textContent.includes("mcmds cockpit-senha"));
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  assert.equal(t.posts().length, 0);
  wb.dispose();
});

test("no write route is called before confirming, whatever is clicked", async () => {
  const t = make({ answers: [false, false] });
  const wb = await open(t, "update");
  await edited(t, wb);
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  assert.equal(t.posts().length, 0);
  assert.equal(t.calls.filter((c) => c.method === "POST" && c.path !== "knowledge/validate").length, 0);
  wb.dispose();
});

test("legacy doc (no front matter) does not open the editor", async () => {
  const t = make({ docs: { "cockpit.api.alertas": { ...docOf("x", ".docs/legado.md"), id: null } } });
  const wb = await open(t, "update");
  assert.ok(wb.node.textContent.includes("legado"));
  assert.equal(byTag(wb.node, "textarea").length, 0);
  await assert.rejects(fetchFile(t.api, "z-cockpit", { id: "cockpit.api.alertas" }), /legado/);
});

// ---------------------------------------------------------------- hostile text

test("hostile text from the API stays text: titles, problems, reasons, previews", async () => {
  const evil = "<img src=x onerror=alert(1)><script>alert(2)</script>";
  const docs = DOCS();
  docs["cockpit.api.alertas"].title = evil;
  docs["cockpit.api.alertas"].content = `# ${evil}\n\n## Contexto\n\n${evil}\n\n[x](javascript:alert(1))\n`;
  const t = make({ docs, validate: () => ({ ok: false, errors: [{ level: "error", code: evil, path: ".docs/api/alertas.md", msg: evil, line: 2 }], warnings: [] }), changes: () => { throw E(422, [{ field: "reason", message: evil }]); } });
  const wb = await open(t, "update");
  await edited(t, wb);
  Array.from(byTag(wb.node, "button")).find((b) => b.textContent === "Prévia").dispatch("click"); // the rendered, editable tab
  const bad = (n) => byTag(n, "img").length + byTag(n, "script").length;
  assert.equal(bad(wb.node), 0);
  assert.ok(slot(wb.node, "problems").textContent.includes(evil));
  assert.ok(!all(wb.node, (n) => n.getAttribute && n.getAttribute("href") && /javascript/i.test(n.getAttribute("href"))).length);
  assert.ok(all(wb.node, (n) => n.getAttribute && n.getAttribute("role") === "textbox")[0].textContent.includes("<img src=x"), "the rendered tab shows it as text");
  const card = changeCard({ id: 1, state: "failed", result_code: "git", error: evil, reason: evil, warnings: [evil] });
  assert.equal(bad(card), 0);
  assert.ok(card.textContent.includes(evil));
  wb.dispose();
});

test("the rendered tab edits the body only: front matter stays out of it and comes back untouched", async () => {
  const t = make();
  const wb = await open(t, "update");
  assert.ok(!byTag(wb.node, "button").some((b) => b.textContent === "Pré-visualizar"), "no separate preview button any more");
  const before = wb.state.files[0].text;
  Array.from(byTag(wb.node, "button")).find((b) => b.textContent === "Prévia").dispatch("click");
  const rich = all(wb.node, (n) => n.getAttribute && n.getAttribute("role") === "textbox")[0];
  assert.ok(rich.textContent.includes("Texto original."));
  assert.ok(!rich.textContent.includes("id: cockpit.api.alertas"), "front matter is not part of the rendered text");
  assert.equal(wb.state.files[0].text, before, "looking at it changes nothing");
  const p = all(rich, (n) => n.tagName === "P")[0];
  p.childNodes[0].data = "Texto novo.";
  rich.dispatch("input");
  assert.equal(wb.state.files[0].text, before.replace("Texto original.", "Texto novo."), "only that paragraph changed");
  wb.dispose();
});

test("the footer says agents do not write and the tips carry the principle", async () => {
  const t = make();
  const wb = await open(t, "update");
  const text = wb.node.textContent;
  assert.ok(text.includes("Agentes não gravam docs") && text.includes("proposta"));
  for (const k of ["Ideia geral", "Ponto a ponto", "Com exemplos", "Progressivo"]) assert.ok(text.includes(k), k);
  wb.dispose();
});

// ---------------------------------------------------------------- recent changes

const LIST = { changes: [
  { id: 9, state: "proposed", reason: "rascunho", requested_at: "2026-12-06T10:00:00Z", ops: [{ op: "update", path: ".docs/a.md", bytes: 10, tokens: 3 }], job: { state: "requested" } },
  { id: 8, state: "approved", reason: "esperando", requested_at: "2026-12-06T09:00:00Z", ops: [], job: { state: "approved" } },
  { id: 7, state: "failed", reason: "falhou", result_code: "conflito", error: "arquivo mudou", requested_at: "2026-12-06T08:00:00Z", ops: [] },
  { id: 6, state: "applied", reason: "ok", commit: "abcdef0123456789", requested_at: "2026-12-06T07:00:00Z", ops: [] },
] };

test("recent changes: loads when opened; state, commit and error in words; the waiting executor is explicit", async () => {
  const t = make({ list: () => LIST });
  const p = changesPanel({ project: "z-cockpit", deps: { api: t.api, confirm: t.confirm, access: OK, notify: t.notify } });
  assert.equal(t.calls.length, 0, "nothing is loaded before opening");
  p.node.open = true; p.node.dispatch("toggle"); await settle();
  assert.equal(t.calls[0].path, "knowledge/changes?project=z-cockpit&limit=20");
  const text = p.node.textContent;
  assert.ok(text.includes("#9") && text.includes("proposta: falta aprovar"));
  assert.ok(text.includes("aprovada: aguardando o executor") && text.includes("deploy/README.md"));
  assert.ok(text.includes("o arquivo mudou antes de gravar (conflito): arquivo mudou"));
  assert.ok(text.includes("commit abcdef01") && text.includes("gravada"));
  assert.equal(all(p.node, (n) => n.tagName === "LI" && n.getAttribute("data-state") === "applied")[0].textContent.includes("Aguardando"), false);
});

test("recent changes: approving or rejecting an old proposal needs the confirmation; denied session disables both", async () => {
  const t = make({ list: () => LIST, answers: [false] });
  const p = changesPanel({ project: "z-cockpit", deps: { api: t.api, confirm: t.confirm, access: OK, notify: t.notify } });
  p.node.open = true; p.node.dispatch("toggle"); await settle();
  btn(p.node, "Aprovar e gravar").dispatch("click"); await settle();
  assert.ok(t.confirms[0].title.includes("Aprovar a mudança #9"));
  assert.equal(t.posts().length, 0);
  btn(p.node, "Aprovar e gravar").dispatch("click"); await settle();
  assert.equal(t.posts().length, 0 + 1);
  assert.equal(t.posts()[0].path, "knowledge/changes/9/approve");
  btn(p.node, "Rejeitar").dispatch("click"); await settle();
  assert.equal(t.posts().length, 2);
  const t2 = make({ list: () => LIST });
  const denied = changesPanel({ project: "z-cockpit", deps: { api: t2.api, confirm: t2.confirm, access: { allowed: false, reason: "stub" }, notify: t2.notify } });
  denied.node.open = true; denied.node.dispatch("toggle"); await settle();
  assert.ok(off(btn(denied.node, "Aprovar e gravar")) && off(btn(denied.node, "Rejeitar")));
  const t3 = make({ list: () => { throw E(500, "x"); } });
  const bad = changesPanel({ project: "z-cockpit", deps: { api: t3.api, access: OK } });
  bad.node.open = true; bad.node.dispatch("toggle"); await settle();
  assert.ok(bad.node.textContent.includes("Lista indisponível"));
});

test("after a 409 at approval, rejecting the old proposal frees the editor: the user's text goes on top of the new version and a second proposal carries the new hash", async () => {
  const docs = DOCS();
  let first = true;
  const t = make({ docs, approve: () => { if (first) { first = false; docs["cockpit.api.alertas"] = { ...docs["cockpit.api.alertas"], sha256: "sha-2", content: "# Alertas\n\n## Contexto\n\nOUTRA pessoa.\n" }; } throw E(409, [{ field: "ops[0].base_sha256", message: "mudou", code: "conflict.base", path: ".docs/api/alertas.md", level: "error" }]); } });
  const wb = await open(t, "update");
  await edited(t, wb);
  const mine = wb.state.files[0].text;
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  assert.equal(wb.state.change, null);
  assert.ok(!off(reasonOf(wb)) && !off(byTag(wb.node, "textarea")[0]));
  btn(wb.node, "Rejeitar").dispatch("click"); await settle();
  assert.equal(t.posts().filter((c) => c.path.endsWith("/reject")).length, 1);
  btn(slot(wb.node, "conflict"), "Usar o meu texto sobre a versão nova").dispatch("click");
  await t.timers.flush();
  assert.equal(wb.state.files[0].text, mine);
  assert.ok(!off(btn(wb.node, "Salvar")));
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  const proposals = t.posts().filter((c) => c.path === "knowledge/changes");
  assert.equal(proposals.length, 2);
  assert.equal(proposals[1].body.ops[0].base_sha256, "sha-2");
  wb.dispose();
});

test("rejecting a proposal left open (approval failed) also frees the editor", async () => {
  const t = make({ approve: () => { throw E(500, "falhou"); } });
  const wb = await open(t, "update");
  await edited(t, wb);
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  assert.ok(off(byTag(wb.node, "textarea")[0]));
  btn(wb.node, "Rejeitar").dispatch("click"); await settle();
  await t.timers.flush();
  assert.ok(!off(byTag(wb.node, "textarea")[0]) && !off(btn(wb.node, "Salvar")));
  wb.dispose();
});

test("saving without a reason sends the default one", async () => {
  const t = make();
  const wb = await open(t, "update");
  await edited(t, wb);
  typeIn(reasonOf(wb), "");
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  assert.equal(t.posts()[0].body.reason, "edição pela tela");
  wb.dispose();
});

test("the editor keeps Salvar and Fechar together in a bar that stays visible", async () => {
  const t = make();
  const wb = await open(t, "update");
  const bar = all(wb.node, (n) => (n.getAttribute("class") || "").includes("z-docedit__bar"))[0];
  assert.ok(bar && btn(bar, "Salvar") && btn(bar, "Fechar"));
  wb.dispose();
});

test("closing with unsaved text asks before discarding; untouched text closes at once", async () => {
  let closed = 0;
  const t = make();
  const wb = await open(t, "update", { onClose: () => { closed += 1; } });
  btn(wb.node, "Fechar").dispatch("click"); await settle();
  assert.equal(closed, 1);
  assert.equal(t.confirms.length, 0);
  const wb2 = await open(t, "update", { onClose: () => { closed += 1; } });
  await edited(t, wb2);
  t.answers.push(false);
  btn(wb2.node, "Fechar").dispatch("click"); await settle();
  assert.equal(closed, 1, "kept open");
  assert.equal(t.confirms[0].confirmLabel, "Descartar");
  btn(wb2.node, "Fechar").dispatch("click"); await settle();
  assert.equal(closed, 2);
});

test("editing has the section menu: one entry per ## heading, and a click puts the cursor there", async () => {
  const t = make();
  const wb = await open(t, "update");
  const ta = byTag(wb.node, "textarea")[0];
  const nav = () => all(wb.node, (n) => (n.getAttribute("class") || "").split(" ").includes("app-kn-sections"))[0];
  assert.deepEqual(byTag(nav(), "button").map((b) => b.textContent), ["Contexto"]);
  ta.value += "\n## Outra parte\n\ntexto\n"; ta.dispatch("input");
  assert.deepEqual(byTag(nav(), "button").map((b) => b.textContent), ["Contexto", "Outra parte"]);
  const sel = [];
  ta.focus = () => {};
  ta.setSelectionRange = (a, b) => sel.push(ta.value.slice(a, b));
  byTag(nav(), "button")[1].dispatch("click");
  assert.deepEqual(sel, ["## Outra parte"]);
  wb.dispose();
});

test("unsaved(): only typed and unsent text counts", async () => {
  const t = make();
  const wb = await open(t, "update");
  assert.equal(wb.unsaved(), false);
  await edited(t, wb);
  assert.equal(wb.unsaved(), true);
  btn(wb.node, "Salvar").dispatch("click"); await settle();
  assert.equal(wb.unsaved(), false);
  wb.dispose();
});

test("approving a save tells the screen, which keeps following it even if the editor is closed", async () => {
  const t = make();
  const approved = [];
  const wb = await open(t, "update", { onApproved: (c) => approved.push(c.id) });
  await edited(t, wb);
  btn(wb.node, "Salvar").dispatch("click");
  await settle();
  assert.deepEqual(approved, [7]);
  wb.dispose();
});
