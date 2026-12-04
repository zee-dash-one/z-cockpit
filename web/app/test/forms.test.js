import { test } from "node:test";
import assert from "node:assert/strict";
import * as f from "../lib/forms.js";

test("task validation mirrors TaskCreate", () => {
  assert.deepEqual(f.validateTask({ scope: "servidor", title: "Subir o nginx", status: "aberta" }), {});
  assert.match(f.validateTask({ scope: "servidor", title: "ab", status: "aberta" }).title, /mínimo 3/);
  assert.ok(f.validateTask({ scope: "servidor", title: "x".repeat(201), status: "aberta" }).title);
  assert.ok(f.validateTask({ scope: "projeto", title: "Tarefa ok", status: "aberta" }).project);
  assert.ok(f.validateTask({ scope: "servidor", project: "z-cockpit", title: "Tarefa ok", status: "aberta" }).project);
  assert.ok(f.validateTask({ scope: "servidor", title: "Tarefa ok", status: "feita" }).status, "creation is aberta or proposta");
  assert.deepEqual(f.validateTask({ title: "Tarefa ok", status: "feita" }, { editing: true }), {});
  assert.ok(f.validateTask({ scope: "servidor", title: "Tarefa ok", status: "aberta", priority: "urgente" }).priority);
});

test("task bodies carry only model fields", () => {
  const b = f.taskCreateBody({ scope: "projeto", project: " z-cockpit ", title: " Fazer X ", body: "", status: "proposta", priority: "", depends_on: "01, 02  03" });
  assert.deepEqual(b, { scope: "projeto", project: "z-cockpit", title: "Fazer X", status: "proposta", depends_on: ["01", "02", "03"] });
  assert.deepEqual(f.taskCreateBody({ scope: "servidor", project: "ignored", title: "Tarefa ok", status: "aberta" }), { scope: "servidor", title: "Tarefa ok", status: "aberta" });
});

test("task patch sends only what changed", () => {
  const orig = { title: "A tarefa", body: "b", status: "aberta", priority: "alta", depends_on: ["01"] };
  assert.deepEqual(f.taskPatchBody(orig, { title: "A tarefa", body: "b", status: "aberta", priority: "alta", depends_on: "01" }), {});
  assert.deepEqual(f.taskPatchBody(orig, { title: "A tarefa", body: "b", status: "feita", priority: "", depends_on: "01,02" }), { status: "feita", priority: null, depends_on: ["01", "02"] });
});

test("change validation and body", () => {
  const ok = { env: "prod", kind: "deploy", what_changed: "Subiu a versão" };
  assert.deepEqual(f.validateChange(ok), {});
  assert.ok(f.validateChange({ ...ok, env: "dev" }).env);
  assert.ok(f.validateChange({ ...ok, what_changed: "ab" }).what_changed);
  assert.ok(f.validateChange({ ...ok, why: "x".repeat(4001) }).why);
  assert.ok(f.validateChange({ ...ok, occurred_at: "ontem" }).occurred_at);
  const b = f.changeBody({ ...ok, ref: " abc ", files: "a.py, b.py\nc.py", why: "", occurred_at: "" });
  assert.deepEqual(b, { env: "prod", kind: "deploy", what_changed: "Subiu a versão", ref: "abc", files: ["a.py", "b.py", "c.py"] });
  assert.match(f.localToIso("2026-12-03T14:30"), /^2026-12-03T\d\d:30:00Z$/);
  assert.equal(f.localToIso(""), null);
  assert.deepEqual(f.summaryBody({ body: "  resumo longo o bastante  " }), { body: "resumo longo o bastante" });
  assert.ok(f.validateSummary({ body: "curto" }).body);
});

test("doc validation and body", () => {
  const ok = { kind: "prd", title: "PRD do app", body: "conteúdo longo", status: "rascunho" };
  assert.deepEqual(f.validateDoc(ok), {});
  assert.ok(f.validateDoc({ ...ok, body: "curto" }).body);
  assert.ok(f.validateDoc({ ...ok, body: "x".repeat(500_001) }).body);
  assert.ok(f.validateDoc({ ...ok, status: "substituido" }).status);
  assert.deepEqual(f.docBody({ ...ok, title: " PRD do app " }), ok);
});

test("database validation follows the registry rules", () => {
  const ok = { engine: "sqlite", path: "/data/x/app.sqlite", scope: "local", monitor: "full" };
  assert.deepEqual(f.validateDatabase(ok), {});
  assert.ok(f.validateDatabase({ ...ok, path: "relativo.db" }).path);
  assert.ok(f.validateDatabase({ ...ok, path: "/data/../etc/x" }).path);
  assert.ok(f.validateDatabase({ ...ok, path: "/data/a\u0000b" }).path);
  assert.ok(f.validateDatabase({ ...ok, path: "" }).path);
  assert.ok(f.validateDatabase({ engine: "postgres", path: "/x", label: "pg" }).path);
  assert.ok(f.validateDatabase({ engine: "postgres" }).label);
  assert.deepEqual(f.validateDatabase({ engine: "supabase", label: "prod db" }), {});
  assert.ok(f.validateDatabase({ ...ok, budget_mb: "0" }).budget_mb);
  assert.ok(f.validateDatabase({ ...ok, budget_mb: "1.5" }).budget_mb);
  assert.ok(f.validateDatabase({ ...ok, project: "Meu Projeto" }).project);
  assert.deepEqual(f.validateDatabase({ ...ok, budget_mb: "500" }), {});
});

test("database body drops the path of non-sqlite engines and empty fields", () => {
  assert.deepEqual(f.databaseBody({ engine: "sqlite", path: " /a/b.db ", label: "", scope: "production", role: "app", critical: true, budget_mb: "100", monitor: "metadata", project: "z-bots" }),
    { engine: "sqlite", scope: "production", critical: true, monitor: "metadata", path: "/a/b.db", project: "z-bots", role: "app", budget_mb: 100 });
  assert.deepEqual(f.databaseBody({ engine: "postgres", path: "/x", label: "pg" }), { engine: "postgres", scope: "local", critical: false, monitor: "full", label: "pg" });
});

test("agent validation: slug rules and reserved names", () => {
  const ok = { slug: "novo-agente", name: "Novo", default_grants: "none" };
  assert.deepEqual(f.validateAgent(ok), {});
  for (const bad of ["hil", "runs", "overview", "Com Espaço", "-x", "a".repeat(41), ""]) assert.ok(f.validateAgent({ ...ok, slug: bad }).slug, bad);
  assert.ok(f.validateAgent({ ...ok, name: "x" }).name);
  assert.ok(f.validateAgent({ ...ok, ssh_key_ref: "k".repeat(121) }).ssh_key_ref);
  assert.deepEqual(f.validateAgent({ name: "Novo nome" }, { editing: true }), {});
  assert.deepEqual(f.agentCreateBody({ ...ok, slug: " Novo-Agente ", ssh_key_ref: "" }), { slug: "novo-agente", name: "Novo", default_grants: "none" });
  assert.deepEqual(f.agentPatchBody({ name: "A", ssh_key_ref: null }, { name: "B", ssh_key_ref: "" }), { name: "B" });
});

test("grant validation and bodies", () => {
  assert.deepEqual(f.validateGrant({ agent: "codex", scope: "projetos", actions: ["editar"] }), {});
  assert.ok(f.validateGrant({ scope: "projetos", actions: [] }).agent);
  assert.ok(f.validateGrant({ agent: "codex", scope: "servidor", project: "z-cockpit", actions: [] }).project);
  assert.ok(f.validateGrant({ agent: "codex", scope: "projetos", actions: ["apagar"] }).actions);
  assert.deepEqual(f.grantCreateBody({ agent: "codex", scope: "projetos", project: "z-cockpit", actions: ["editar", "criar"] }), { agent: "codex", scope: "projetos", actions: ["criar", "editar"], project: "z-cockpit" });
  assert.deepEqual(f.grantCreateBody({ agent: "codex", scope: "servidor", project: "x", actions: [] }), { agent: "codex", scope: "servidor", actions: [] });
  assert.deepEqual(f.grantPatchBody({ actions: ["concluir"] }), { actions: ["concluir"] });
});

test("event validation and body", () => {
  assert.deepEqual(f.validateEvent({ kind: "incident", severity: "critical", body: "caiu" }), {});
  assert.ok(f.validateEvent({ kind: "incident", body: "   " }).body);
  assert.ok(f.validateEvent({ kind: "x", body: "a" }).kind);
  assert.ok(f.validateEvent({ kind: "note", body: "x".repeat(4001) }).body);
  assert.deepEqual(f.eventBody({ kind: "note", body: " texto ", project: "" }), { kind: "note", severity: "info", body: "texto" });
});

test("mapApiErrors maps 422 shapes to fields and the rest to general", () => {
  const pyd = { status: 422, detail: [{ loc: ["body", "title"], msg: "String should have at least 3 characters" }, { loc: ["body", "weird"], msg: "x" }] };
  assert.deepEqual(f.mapApiErrors(pyd, ["title"]), { fields: { title: "String should have at least 3 characters" }, general: "weird: x" });
  assert.deepEqual(f.mapApiErrors({ detail: [{ field: "quota.warn_pct", message: "fora" }] }, ["quota.warn_pct"]).fields, { "quota.warn_pct": "fora" });
  assert.deepEqual(f.mapApiErrors({ detail: "já existe agente com esse slug" }), { fields: {}, general: "já existe agente com esse slug" });
  assert.deepEqual(f.mapApiErrors({ detail: [{ loc: ["body"], msg: "corpo inválido" }] }), { fields: {}, general: "corpo inválido" });
  assert.deepEqual(f.mapApiErrors(null), { fields: {}, general: "" });
  assert.equal(f.mapApiErrors({ detail: { a: 1 } }).general, '{"a":1}');
});

test("hostError mirrors the server host rules", () => {
  assert.equal(f.hostError("one.one.one.one", "tcp"), "");
  assert.equal(f.hostError("example.com.", "dns"), "");
  assert.equal(f.hostError("8.8.8.8", "tcp"), "");
  assert.equal(f.hostError("2606:4700:4700::1111", "tcp"), "");
  for (const bad of ["", "  ", "a b.com", "a\u0000.com", "http://x.com", "user@x.com", "x.com/path", "x.com:443", "fe80::1%eth0", "ünï.com", "-bad.com", "a..b", "x".repeat(254), "localhost", "foo.localhost", "2130706433", "0x7f000001", "127.0.0.1", "169.254.169.254", "0.0.0.0", "224.0.0.1", "300.1.1.1", "::1", "::", "fe80::1", "ff02::1"]) {
    assert.notEqual(f.hostError(bad, "tcp"), "", JSON.stringify(bad));
  }
  assert.match(f.hostError("8.8.8.8", "dns"), /nome, não de um IP/);
  assert.equal(f.hostError("10.0.0.5", "tcp"), "", "private ranges are valid targets");
});

test("target validation: port rules per kind and the 20 target limit", () => {
  const tcp = { kind: "tcp", label: "Cloudflare", host: "one.one.one.one", port: "443", enabled: true };
  assert.deepEqual(f.validateTarget(tcp), {});
  assert.ok(f.validateTarget({ ...tcp, port: "" }).port);
  assert.ok(f.validateTarget({ ...tcp, port: "0" }).port);
  assert.ok(f.validateTarget({ ...tcp, port: "65536" }).port);
  assert.ok(f.validateTarget({ ...tcp, port: "44.5" }).port);
  assert.ok(f.validateTarget({ ...tcp, port: "http" }).port);
  assert.deepEqual(f.validateTarget({ ...tcp, port: "65535" }), {});
  const dns = { kind: "dns", label: "Resolver", host: "example.com", port: "", enabled: true };
  assert.deepEqual(f.validateTarget(dns), {});
  assert.ok(f.validateTarget({ ...dns, port: "53" }).port);
  assert.ok(f.validateTarget({ ...dns, host: "1.1.1.1" }).host);
  assert.ok(f.validateTarget({ ...tcp, label: "" }).label);
  assert.ok(f.validateTarget({ ...tcp, label: "x".repeat(81) }).label);
  assert.ok(f.validateTarget({ ...tcp, label: "a\u0007b" }).label);
  assert.ok(f.validateTarget({ ...tcp, kind: "udp" }).kind);
  assert.match(f.validateTarget(tcp, { count: 20 }).kind, /Limite de 20/);
  assert.deepEqual(f.validateTarget(tcp, { count: 19 }), {});
  assert.deepEqual(f.validateTarget({ kind: "tcp", label: "x", host: "ok.com", port: "1" }, { count: 20, editing: true }), {}, "editing is not blocked by the limit");
});

test("target bodies: port only for tcp, patch only what changed", () => {
  assert.deepEqual(f.targetCreateBody({ kind: "tcp", label: " CF ", host: " one.one.one.one ", port: "443", enabled: true }), { label: "CF", kind: "tcp", host: "one.one.one.one", enabled: true, port: 443 });
  assert.deepEqual(f.targetCreateBody({ kind: "dns", label: "R", host: "example.com", port: "53", enabled: false }), { label: "R", kind: "dns", host: "example.com", enabled: false });
  const orig = { kind: "tcp", label: "CF", host: "one.one.one.one", port: 443, enabled: true };
  assert.deepEqual(f.targetPatchBody(orig, { label: "CF", host: "one.one.one.one", port: "443", enabled: true }), {});
  assert.deepEqual(f.targetPatchBody(orig, { label: "CF2", host: "dns.google", port: "853", enabled: false }), { label: "CF2", host: "dns.google", port: 853, enabled: false });
  assert.deepEqual(f.targetPatchBody({ ...orig, kind: "dns", port: null }, { label: "CF", host: "one.one.one.one", port: "", enabled: true }), {});
});

test("mapNetworkError puts the server's plain 422 messages on the right field", () => {
  assert.deepEqual(f.mapNetworkError({ status: 422, detail: "tcp exige porta inteira de 1 a 65535" }), { fields: { port: "tcp exige porta inteira de 1 a 65535" }, general: "" });
  assert.ok(f.mapNetworkError({ status: 422, detail: "localhost não é aceito" }).fields.host);
  assert.ok(f.mapNetworkError({ status: 422, detail: "IP de loopback, link-local, reservado ou não especificado não é aceito" }).fields.host);
  assert.ok(f.mapNetworkError({ status: 422, detail: "label vazio, longo demais (80) ou com caracteres de controle" }).fields.label);
  assert.equal(f.mapNetworkError({ status: 409, detail: "alvo já registrado (mesmo tipo, host e porta)" }).general, "alvo já registrado (mesmo tipo, host e porta)");
  assert.equal(f.mapNetworkError({ status: 403, detail: "só o dono humano" }).general, "só o dono humano");
  assert.ok(f.mapNetworkError({ status: 422, detail: [{ loc: ["body", "port"], msg: "Input should be a valid integer" }] }).fields.port);
});
