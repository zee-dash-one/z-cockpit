import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import {
  writeAccess, accessNotice, grantState, isFreedom, grantFacts, usageText, formFromGrant, parseRepos, validateGrantForm,
  grantBody, formWarnings, mapGrantError, sessionNoticeFor, saveGrant, revokeGrant, runGrantPanel, grantForm, PASSWORD_CMD,
} from "../lib/run-grant-view.js";

installFakeDom();

const NOW = Date.parse("2026-12-05T12:00:00Z");
const walk = (n, out = []) => { out.push(n); for (const c of n.childNodes || []) walk(c, out); return out; };
const all = (nodes) => [].concat(nodes).flatMap((n) => walk(n));
const text = (nodes) => [].concat(nodes).map((n) => n.textContent).join("\n");
const attrs = (nodes) => all(nodes).flatMap((n) => (n.attributes ? [...n.attributes.values()] : [])).join("\n");
const err = (status, detail) => Object.assign(new Error(typeof detail === "string" ? detail : "x"), { status, detail });
const grant = (o = {}) => ({ id: 3, agent: "claude", auto_run: true, tiers: ["light"], repos: ["z-cockpit"], daily_limit: 5, expires_at: "2027-01-01T00:00:00Z", allow_sensitive: false, granted_by: "hil", granted_at: "2026-12-05T11:00:00Z", revoked_at: null, revoked_by: null, ...o });
const local = { ok: true, data: { mode: "local", principal: { kind: "human", id: "hil", via: "local", is_owner: true } } };

test("PUT body: always the six fields; 'sem limite' is null", () => {
  const free = grantBody({ ...formFromGrant(null), auto_run: true });
  assert.deepEqual(free, { auto_run: true, tiers: null, repos: null, daily_limit: null, expires_at: null, allow_sensitive: false });
  assert.deepEqual(Object.keys(free).sort(), ["allow_sensitive", "auto_run", "daily_limit", "expires_at", "repos", "tiers"]);
  const v = { ...formFromGrant(null), auto_run: true, tiersMode: "some", tiers: ["senior", "junior"], reposMode: "some", repos: "b, a\na", limitMode: "limit", limit: " 7 ", expiresMode: "date", expires: "2027-01-01T10:00", allow_sensitive: true };
  const b = grantBody(v);
  assert.deepEqual(b.tiers, ["junior", "senior"]);
  assert.deepEqual(b.repos, ["b", "a"]);
  assert.equal(b.daily_limit, 7);
  assert.match(b.expires_at, /^2027-01-01T\d\d:\d\d:00Z$/);
  assert.equal(b.allow_sensitive, true);
});

test("default form for an agent with no permission: auto_run off, every limit explicitly free", () => {
  const v = formFromGrant(null);
  assert.equal(v.auto_run, false);
  assert.deepEqual([v.tiersMode, v.reposMode, v.limitMode, v.expiresMode, v.allow_sensitive], ["any", "any", "none", "none", false]);
  assert.deepEqual(validateGrantForm(v, NOW), {});
});

test("form round-trips an existing grant", () => {
  const b = grantBody(formFromGrant(grant({ expires_at: null })));
  assert.deepEqual(b, { auto_run: true, tiers: ["junior"], repos: ["z-cockpit"], daily_limit: 5, expires_at: null, allow_sensitive: false });
});

test("local validation per field", () => {
  const base = formFromGrant(null);
  assert.ok(validateGrantForm({ ...base, tiersMode: "some", tiers: [] }, NOW).tiers);
  assert.ok(validateGrantForm({ ...base, reposMode: "some", repos: " " }, NOW).repos);
  assert.match(validateGrantForm({ ...base, reposMode: "some", repos: "ok ../etc" }, NOW).repos, /inválido/);
  assert.ok(validateGrantForm({ ...base, limitMode: "limit", limit: "" }, NOW).daily_limit);
  assert.ok(validateGrantForm({ ...base, limitMode: "limit", limit: "0" }, NOW).daily_limit);
  assert.ok(validateGrantForm({ ...base, limitMode: "limit", limit: "1.5" }, NOW).daily_limit);
  assert.ok(validateGrantForm({ ...base, limitMode: "limit", limit: "10001" }, NOW).daily_limit);
  assert.ok(validateGrantForm({ ...base, expiresMode: "date", expires: "" }, NOW).expires_at);
  assert.match(validateGrantForm({ ...base, expiresMode: "date", expires: "2020-01-01T10:00" }, NOW).expires_at, /futuro/);
  assert.deepEqual(validateGrantForm({ ...base, limitMode: "limit", limit: "10000", reposMode: "some", repos: "z-cockpit" }, NOW), {});
  assert.deepEqual(parseRepos("a, b;c\n\na"), ["a", "b", "c"]);
});

test("warnings: sensitive and total freedom only when it will run on its own", () => {
  const base = formFromGrant(null);
  assert.deepEqual(formWarnings(base), []);
  assert.deepEqual(formWarnings({ ...base, allow_sensitive: true }), []);
  assert.deepEqual(formWarnings({ ...base, auto_run: true }).map((w) => w.id), ["freedom"]);
  assert.deepEqual(formWarnings({ ...base, auto_run: true, allow_sensitive: true }).map((w) => w.id), ["sensitive", "freedom"]);
  assert.deepEqual(formWarnings({ ...base, auto_run: true, limitMode: "limit", limit: "3" }), []);
});

test("grant state: none, off, expired, on, freedom", () => {
  assert.equal(grantState(null, NOW).words, "não roda sozinho");
  assert.equal(grantState(grant({ auto_run: false }), NOW).kind, "off");
  assert.equal(grantState(grant({ expires_at: "2026-12-01T00:00:00Z" }), NOW).kind, "expired");
  assert.equal(grantState(grant(), NOW).kind, "on");
  const free = grant({ tiers: null, repos: null, daily_limit: null, expires_at: null });
  assert.ok(isFreedom(free));
  assert.match(grantState(free, NOW).words, /sem nenhum limite/);
  assert.ok(!isFreedom(grant({ auto_run: false, tiers: null, repos: null, daily_limit: null, expires_at: null })));
  assert.equal(grantFacts(free).find(([k]) => k === "Limite por dia")[1], "sem limite");
  assert.equal(usageText(3, grant()), "3 de 5 hoje");
  assert.match(usageText(3, free), /sem limite/);
  assert.match(usageText(0, null), /0 jobs aprovados hoje/);
});

test("write access: only local session of the owner; 401, stub, non-owner block", () => {
  assert.deepEqual(writeAccess(local), { allowed: true, reason: null });
  assert.equal(writeAccess({ ok: false, error: err(401, "não autenticado") }).reason, "sem-sessao");
  assert.equal(writeAccess({ ok: true, data: { mode: "stub", principal: { kind: "human", id: "hil", via: "stub", is_owner: true } } }).reason, "stub");
  assert.equal(writeAccess({ ok: true, data: { mode: "local", principal: { kind: "human", id: "ana", via: "local", is_owner: false } } }).reason, "nao-dono");
  assert.equal(writeAccess({ ok: false, error: err(500, "x") }).allowed, true, "unknown failure: the server decides");
  assert.match(accessNotice("stub").text, new RegExp(PASSWORD_CMD));
  assert.match(accessNotice("sem-sessao").text, new RegExp(PASSWORD_CMD));
  assert.equal(accessNotice(null), null);
});

test("server errors: 401, 403, 422 per field in Portuguese, other", () => {
  assert.equal(mapGrantError(err(401, "x")).kind, "auth");
  const f = mapGrantError(err(403, "permissão de execução exige autenticação local"));
  assert.equal(f.kind, "forbidden");
  assert.match(sessionNoticeFor(f).text, new RegExp(PASSWORD_CMD));
  assert.match(sessionNoticeFor(mapGrantError(err(401, "x"))).text, new RegExp(PASSWORD_CMD));
  const m = mapGrantError(err(422, [{ field: "daily_limit", message: "precisa ser pelo menos 1" }, { field: "repos", message: "projeto não existe: x" }, { field: "tiers.0", message: "valor fora da lista permitida" }, { field: "(corpo)", message: "JSON inválido" }]));
  assert.equal(m.kind, "fields");
  assert.equal(m.fields.daily_limit, "precisa ser pelo menos 1");
  assert.equal(m.fields.repos, "projeto não existe: x");
  assert.equal(m.fields.tiers, "valor fora da lista permitida");
  assert.match(m.text, /JSON inválido/);
  assert.equal(sessionNoticeFor(m), null);
  assert.equal(mapGrantError(err(500, "boom")).kind, "general");
});

test("saveGrant sends PUT with the complete body and no 401 redirect; maps failures", async () => {
  const calls = [];
  const ok = await saveGrant("claude", { ...formFromGrant(null), auto_run: true }, { api: async (p, o) => { calls.push([p, o]); return { jobs_rejected: 0 }; } });
  assert.equal(ok.ok, true);
  assert.equal(calls[0][0], "agents/claude/run-grant");
  assert.equal(calls[0][1].method, "PUT");
  assert.equal(calls[0][1].redirectOn401, false);
  assert.deepEqual(calls[0][1].body, { auto_run: true, tiers: null, repos: null, daily_limit: null, expires_at: null, allow_sensitive: false });
  const bad = await saveGrant("claude", formFromGrant(null), { api: async () => { throw err(422, [{ field: "repos", message: "projeto não existe: x" }]); } });
  assert.deepEqual([bad.ok, bad.kind, bad.fields.repos], [false, "fields", "projeto não existe: x"]);
  assert.equal((await saveGrant("claude", formFromGrant(null), { api: async () => { throw err(403, "stub"); } })).kind, "forbidden");
});

test("revokeGrant: DELETE; 404 means already revoked; 403 reported", async () => {
  const calls = [];
  const ok = await revokeGrant("codex", { api: async (p, o) => { calls.push([p, o.method]); return { revoked: true, jobs_rejected: 2 }; } });
  assert.deepEqual([ok.ok, calls[0]], [true, ["agents/codex/run-grant", "DELETE"]]);
  assert.equal((await revokeGrant("codex", { api: async () => { throw err(404, "não há"); } })).already, true);
  assert.equal((await revokeGrant("codex", { api: async () => { throw err(403, "x"); } })).kind, "forbidden");
});

const panelOf = (res, session, ctx, deps) => runGrantPanel(res, "claude", session, ctx, deps);
const stateRes = (g, extra = {}) => ({ ok: true, data: { agent: "claude", grant: g, default: "não roda sozinho (todo job espera o Hil)", used_today: 2, history: g ? [g] : [], ...extra } });
const disabledControls = (el) => all(el).filter((n) => ["INPUT", "SELECT", "TEXTAREA", "BUTTON"].includes(n.tagName));

test("panel without permission: shows 'não roda sozinho', usage, guide, form enabled, auto_run off", () => {
  const p = panelOf(stateRes(null), local);
  const t = text(p);
  assert.match(t, /não roda sozinho/);
  assert.match(t, /Como funciona/);
  assert.match(t, /2 jobs aprovados hoje/);
  assert.match(t, /Dar permissão/);
  const form = all(p).find((n) => n.getAttribute && n.getAttribute("data-form") === "run-grant");
  const auto = all(form).find((n) => n.tagName === "INPUT" && n.getAttribute("type") === "checkbox");
  assert.equal(auto.checked, false);
  assert.ok(disabledControls(form).every((c) => !c.attributes.has("disabled")));
});

test("panel with stub or no session: state visible, notice with mcmds cockpit-senha, form and revoke disabled", () => {
  for (const session of [{ ok: false, error: err(401, "n") }, { ok: true, data: { mode: "stub", principal: { kind: "human", id: "hil", via: "stub", is_owner: true } } }]) {
    const p = panelOf(stateRes(grant()), session);
    const t = text(p);
    assert.match(t, /roda sozinho/);
    assert.match(t, /Limite por dia/);
    assert.match(t, new RegExp(PASSWORD_CMD));
    const ctl = disabledControls(all(p).find((n) => n.getAttribute && n.getAttribute("data-form") === "run-grant"));
    assert.ok(ctl.length >= 6 && ctl.every((c) => c.attributes.has("disabled")));
    const revoke = all(p).find((n) => n.tagName === "BUTTON" && n.textContent === "Revogar agora");
    assert.ok(revoke.attributes.has("disabled"));
  }
});

test("panel load failure keeps the guide and shows a block error", () => {
  const p = panelOf({ ok: false, error: new Error("falhou") }, local);
  assert.match(text(p), /Permissão indisponível/);
  assert.match(text(p), /Como funciona/);
});

test("hostile text from the API stays text", () => {
  const p = panelOf(stateRes(grant({ granted_by: "<img src=x onerror=alert(1)>", repos: ["<b>x</b>"] })), local);
  assert.ok(!all(p).some((n) => n.tagName === "IMG" || n.tagName === "B"));
  assert.ok(!/onerror=alert/.test(attrs(p)));
});

test("form submit: invalid blocks the call; valid sends; 422 shows per field; 403 disables", async () => {
  const shown = [];
  const form = grantForm({ grant: null, onSave: async (v, show) => { shown.push(v); show({ repos: "projeto não existe: x" }, ""); } });
  const submit = (f) => f.el.listeners.submit[0]({ preventDefault() {} });
  form.values.reposMode = "some"; form.values.repos = "";
  await submit(form);
  assert.equal(shown.length, 0);
  assert.match(text(form.el), /ao menos um repositório/);
  form.values.repos = "x";
  await submit(form);
  assert.equal(shown.length, 1);
  assert.match(text(form.el), /projeto não existe: x/);
  assert.doesNotMatch(text(form.el), /ao menos um repositório/);
});

test("panel save end to end: PUT body, notify and reload on success; 403 turns the form off", async () => {
  const notes = []; let reloaded = 0; const calls = [];
  const ctx = { notify: (...a) => notes.push(a), reload: () => { reloaded += 1; } };
  let mode = "ok";
  const api = async (p, o) => { calls.push([p, o]); if (mode === "403") throw err(403, "permissão de execução exige autenticação local"); return { jobs_rejected: 0 }; };
  const p = panelOf(stateRes(null), local, ctx, { api });
  const form = all(p).find((n) => n.getAttribute && n.getAttribute("data-form") === "run-grant");
  await form.listeners.submit[0]({ preventDefault() {} });
  assert.equal(calls.length, 1);
  assert.equal(calls[0][1].body.auto_run, false);
  assert.equal(calls[0][1].body.tiers, null);
  assert.equal(notes[0][0], "ok");
  assert.equal(reloaded, 1);
  mode = "403";
  await form.listeners.submit[0]({ preventDefault() {} });
  assert.match(text(p), new RegExp(PASSWORD_CMD));
  assert.ok(disabledControls(form).every((c) => c.attributes.has("disabled")));
});

test("revoke asks for confirmation; cancel does not call the API; confirm sends DELETE", async () => {
  const calls = []; const notes = [];
  const base = { api: async (p, o) => { calls.push([p, o.method]); return { revoked: true, jobs_rejected: 1 }; } };
  const find = (p) => all(p).find((n) => n.tagName === "BUTTON" && n.textContent === "Revogar agora");
  const cancel = panelOf(stateRes(grant()), local, { notify: (...a) => notes.push(a), reload() {} }, { ...base, confirm: async () => false });
  await find(cancel).listeners.click[0]({ currentTarget: find(cancel) });
  assert.equal(calls.length, 0);
  const yes = panelOf(stateRes(grant()), local, { notify: (...a) => notes.push(a), reload() {} }, { ...base, confirm: async (o) => { assert.equal(o.danger, true); return true; } });
  await find(yes).listeners.click[0]({ currentTarget: find(yes) });
  assert.deepEqual(calls, [["agents/claude/run-grant", "DELETE"]]);
  assert.equal(notes.at(-1)[0], "ok");
});
