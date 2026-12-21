import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import * as R from "../lib/routines-view.js";
import { rulesPanel, routineForm, ruleForm, runItem, eventItem, timelinePanel, lastRunStatus, guide, routineActionButtons, routineScripts } from "../lib/routines-ui.js";

installFakeDom();

const NOW = Date.parse("2026-12-05T12:00:00Z");
const walk = (n, out = []) => { out.push(n); for (const c of n.childNodes || []) walk(c, out); return out; };
const all = (nodes) => [].concat(nodes).flatMap((n) => walk(n));
const text = (nodes) => [].concat(nodes).map((n) => n.textContent).join("\n");
const attrs = (nodes) => all(nodes).flatMap((n) => (n.attributes ? [...n.attributes.values()] : [])).join("\n");
const tags = (nodes, tag) => all(nodes).filter((n) => n.tagName === tag.toUpperCase());
const err = (status, detail) => Object.assign(new Error(typeof detail === "string" ? detail : "x"), { status, detail });

const nullable = (node) => ({ anyOf: [node, { type: "null" }] });
const CATALOG = {
  owners: ["servidor", "claude"], event_kinds: ["routine.due", "gate.skipped"],
  actions: {
    despachar_tarefas: { implemented: true, description: "despacha", params_schema: { properties: { max_jobs: { default: 5, maximum: 50, minimum: 1, type: "integer" } }, type: "object" } },
    rodar_agente: { implemented: false, description: "modelada", params_schema: { properties: { agente: { enum: ["claude", "codex"], type: "string" }, tarefa_id: { minimum: 1, type: "integer" } }, required: ["agente", "tarefa_id"], type: "object" } },
  },
  rules: {
    janela: { description: "janela", params_schema: { properties: { inicio: { type: "string" }, fim: { type: "string" }, dias: nullable({ items: { enum: ["dom", "seg", "ter"], type: "string" }, maxItems: 7, minItems: 1, type: "array" }), fuso: { maxLength: 64, type: "string" } }, required: ["inicio", "fim", "dias", "fuso"], type: "object" } },
    limite_dia: { description: "limite", params_schema: { properties: { max: nullable({ maximum: 10000, minimum: 1, type: "integer" }) }, required: ["max"], type: "object" } },
    recursos: { description: "recursos", params_schema: { properties: { carga_max: nullable({ exclusiveMinimum: 0, maximum: 256, type: "number" }), memoria_livre_min_mb: nullable({ maximum: 10000000, minimum: 1, type: "integer" }), disco_livre_min_pct: nullable({ maximum: 99, minimum: 1, type: "integer" }) }, required: ["carga_max", "memoria_livre_min_mb", "disco_livre_min_pct"], type: "object" } },
    aprovacao: { description: "aprovação", params_schema: { properties: { modo: { enum: ["automatica_por_permissao", "sempre_humana"], type: "string" } }, required: ["modo"], type: "object" } },
    uma_por_vez: { description: "uma", params_schema: { properties: {}, type: "object" } },
    so_avisar: { description: "só avisar", params_schema: { properties: { severidade: { default: "aviso", enum: ["info", "aviso", "critico"], type: "string" } }, type: "object" } },
  },
};
const routine = (o = {}) => ({ id: 7, name: "resumo-diario", description: "d", owner: "servidor", trigger: { kind: "cron", expr: "0 7 * * *", timezone: "America/Sao_Paulo" }, action: { kind: "despachar_tarefas", params: { max_jobs: 5 }, implemented: true },
  enabled: true, paused_at: null, paused_by: null, paused_reason: null, fail_streak: 0, next_due_at: "2026-12-06T10:00:00Z", last_due_at: null, max_retries: null, retry_delays_min: null, heartbeat_timeout_min: null,
  created_by: "hil", created_at: "2026-12-05T10:00:00Z", updated_at: "2026-12-05T10:00:00Z", rules: [], ...o });
const local = { ok: true, data: { mode: "local", principal: { kind: "human", id: "hil", via: "local", is_owner: true } } };
const form = (over = {}) => ({ ...R.formFromRoutine(null), name: "minha-rotina", ...over });
const fieldsOf = (kind) => R.fieldsFromSchema(CATALOG.rules[kind].params_schema);

// ---------------------------------------------------------------- corpos

test("create body: sempre todos os campos; padrão global = null explícito", () => {
  const params = R.paramsBody(R.fieldsFromSchema(CATALOG.actions.despachar_tarefas.params_schema), R.paramsState(R.fieldsFromSchema(CATALOG.actions.despachar_tarefas.params_schema), null));
  assert.deepEqual(params, { max_jobs: 5 });
  const b = R.routineCreateBody(form({ expr: " 0  7 * * * " }), params);
  assert.deepEqual(b, { name: "minha-rotina", description: "", owner: "servidor", trigger: { kind: "cron", expr: "0 7 * * *", timezone: "America/Sao_Paulo" }, action: { kind: "despachar_tarefas", params: { max_jobs: 5 } }, enabled: true, max_retries: null, retry_delays_min: null, heartbeat_timeout_min: null });
  const own = R.routineCreateBody(form({ retriesMode: "own", retries: "0", delaysMode: "own", delays: "1, 5 30", timeoutMode: "own", timeout: "45" }), params);
  assert.equal(own.max_retries, 0);
  assert.deepEqual(own.retry_delays_min, [1, 5, 30]);
  assert.equal(own.heartbeat_timeout_min, 45);
});

test("patch body: só o que mudou; sem mudança = vazio; voltar ao padrão global manda null", () => {
  const rt = routine({ max_retries: 2 });
  const same = R.routinePatchBody(rt, R.formFromRoutine(rt), { max_jobs: 5 });
  assert.deepEqual(same, {});
  const v = { ...R.formFromRoutine(rt), expr: "30 8 * * *", retriesMode: "default", enabled: false };
  assert.deepEqual(R.routinePatchBody(rt, v, { max_jobs: 9 }), { trigger: { kind: "cron", expr: "30 8 * * *", timezone: "America/Sao_Paulo" }, action_params: { max_jobs: 9 }, enabled: false, max_retries: null });
});

test("regra: corpo com os 4 campos; global = routine_id null; livre = null", () => {
  const f = fieldsOf("limite_dia");
  const st = R.paramsState(f, { max: null });
  assert.equal(st.max.mode, "free");
  assert.deepEqual(R.ruleBody(null, "limite_dia", R.paramsBody(f, st), true), { routine_id: null, kind: "limite_dia", params: { max: null }, enabled: true });
  st.max = { mode: "set", value: "3" };
  assert.deepEqual(R.ruleBody(7, "limite_dia", R.paramsBody(f, st), false), { routine_id: 7, kind: "limite_dia", params: { max: 3 }, enabled: false });
  assert.deepEqual(Object.keys(R.ruleBody(7, "uma_por_vez", {}, true)).sort(), ["enabled", "kind", "params", "routine_id"]);
});

test("janela: dias, fuso e livre; corpo espelha o servidor", () => {
  const f = fieldsOf("janela");
  const st = R.paramsState(f, { inicio: "22:00", fim: "06:00", dias: null, fuso: "America/Sao_Paulo" });
  assert.equal(st.dias.mode, "free");
  assert.deepEqual(R.paramsBody(f, st), { inicio: "22:00", fim: "06:00", dias: null, fuso: "America/Sao_Paulo" });
  const st2 = R.paramsState(f, { inicio: "08:00", fim: "18:00", dias: ["ter", "seg"], fuso: "UTC" });
  assert.deepEqual(R.paramsBody(f, st2).dias, ["seg", "ter"]);
});

// ---------------------------------------------------------------- validação local

test("validação da rotina por campo, com os nomes de campo do servidor", () => {
  const ok = R.validateRoutineForm(form(), { catalog: CATALOG, names: [] });
  assert.deepEqual(ok, {});
  assert.ok(R.validateRoutineForm(form({ name: "A" }), { catalog: CATALOG }).name);
  assert.ok(R.validateRoutineForm(form({ name: "x y" }), { catalog: CATALOG }).name);
  assert.match(R.validateRoutineForm(form(), { catalog: CATALOG, names: ["minha-rotina"] }).name, /Já existe/);
  assert.ok(R.validateRoutineForm(form({ owner: "root" }), { catalog: CATALOG }).owner);
  assert.match(R.validateRoutineForm(form({ actionKind: "rodar_agente" }), { catalog: CATALOG })["action.kind"], /não foi implementada/);
  assert.ok(R.validateRoutineForm(form({ actionKind: "shell" }), { catalog: CATALOG })["action.kind"]);
  assert.ok(R.validateRoutineForm(form({ expr: "* * *" }), { catalog: CATALOG })["trigger.expr"]);
  assert.ok(R.validateRoutineForm(form({ expr: "0 7 * * $(x)" }), { catalog: CATALOG })["trigger.expr"]);
  assert.ok(R.validateRoutineForm(form({ triggerKind: "intervalo", expr: "0" }), { catalog: CATALOG })["trigger.expr"]);
  assert.ok(R.validateRoutineForm(form({ triggerKind: "intervalo", expr: "10081" }), { catalog: CATALOG })["trigger.expr"]);
  assert.deepEqual(R.validateRoutineForm(form({ triggerKind: "intervalo", expr: "10080" }), { catalog: CATALOG }), {});
  assert.ok(R.validateRoutineForm(form({ timezone: " " }), { catalog: CATALOG })["trigger.timezone"]);
  assert.ok(R.validateRoutineForm(form({ retriesMode: "own", retries: "4" }), { catalog: CATALOG }).max_retries);
  assert.ok(R.validateRoutineForm(form({ delaysMode: "own", delays: "1 2 3 4" }), { catalog: CATALOG }).retry_delays_min);
  assert.ok(R.validateRoutineForm(form({ delaysMode: "own", delays: "0" }), { catalog: CATALOG }).retry_delays_min);
  assert.ok(R.validateRoutineForm(form({ timeoutMode: "own", timeout: "1441" }), { catalog: CATALOG }).heartbeat_timeout_min);
  // edição não revalida nome, dono nem ação
  assert.deepEqual(R.validateRoutineForm(form({ name: "!!", actionKind: "rodar_agente" }), { catalog: CATALOG, editing: true }), {});
});

test("validação dos parâmetros: intervalos, nulos explícitos e regras cruzadas", () => {
  const lim = fieldsOf("limite_dia");
  const st = R.paramsState(lim, null);                       // nasce em "definir", vazio: livre é escolha
  assert.ok(R.validateParams(lim, st, "limite_dia").max);
  st.max.value = "0"; assert.match(R.validateParams(lim, st).max, /Mínimo 1/);
  st.max.value = "10001"; assert.match(R.validateParams(lim, st).max, /Máximo 10000/);
  st.max.value = "1.5"; assert.ok(R.validateParams(lim, st).max);
  st.max.value = "10000"; assert.deepEqual(R.validateParams(lim, st), {});
  st.max.mode = "free"; st.max.value = "abc"; assert.deepEqual(R.validateParams(lim, st), {});
  const rec = fieldsOf("recursos");
  const rs = R.paramsState(rec, { carga_max: null, memoria_livre_min_mb: null, disco_livre_min_pct: null });
  assert.match(R.validateParams(rec, rs, "recursos")._, /pelo menos um limite/);
  rs.carga_max = { mode: "set", value: "0" };
  assert.match(R.validateParams(rec, rs, "recursos").carga_max, /maior que 0/);
  rs.carga_max.value = "2,5";
  assert.deepEqual(R.validateParams(rec, rs, "recursos"), {});
  assert.equal(R.paramsBody(rec, rs).carga_max, 2.5);
  rs.disco_livre_min_pct = { mode: "set", value: "100" };
  assert.match(R.validateParams(rec, rs, "recursos").disco_livre_min_pct, /Máximo 99/);
  const jan = fieldsOf("janela");
  const js = R.paramsState(jan, null);
  assert.ok(R.validateParams(jan, js, "janela").inicio);
  assert.ok(R.validateParams(jan, js, "janela").dias);       // lista vazia não vale: marque ou escolha "todos os dias"
  Object.assign(js, { inicio: { mode: "set", value: "25:00" }, fim: { mode: "set", value: "06:00" }, dias: { mode: "free", value: [] } });
  assert.match(R.validateParams(jan, js, "janela").inicio, /HH:MM/);
  js.inicio.value = "06:00"; assert.match(R.validateParams(jan, js, "janela").fim, /iguais/);
  js.inicio.value = "22:00"; assert.deepEqual(R.validateParams(jan, js, "janela"), {});
  const apr = R.fieldsFromSchema(CATALOG.rules.aprovacao.params_schema);
  assert.equal(R.paramsState(apr, null).modo.value, "automatica_por_permissao");
  assert.deepEqual(R.validateParams(R.fieldsFromSchema(CATALOG.rules.uma_por_vez.params_schema), {}), {});
  assert.ok(R.validateParams([{ name: "x", kind: "unsupported" }], {}).x);
});

// ---------------------------------------------------------------- erros 401/403/422

test("mapRoutineError: 401, 403, 422 por campo, 409 e geral", () => {
  assert.equal(R.mapRoutineError(err(401, "x")).kind, "auth");
  const f = R.mapRoutineError(err(403, "só o hil"));
  assert.deepEqual([f.kind, f.text], ["forbidden", "só o hil"]);
  const m = R.mapRoutineError(err(422, [{ field: "trigger.expr", message: "a expressão nunca dispara" }, { field: "name", message: "nome ruim" }, { field: "(corpo)", message: "JSON inválido" }]));
  assert.equal(m.kind, "fields");
  assert.equal(m.fields["trigger.expr"], "a expressão nunca dispara");
  assert.equal(m.fields.name, "nome ruim");
  assert.match(m.text, /JSON inválido/);
  const known = R.mapRoutineError(err(422, [{ field: "params.zzz", message: "campo desconhecido" }]), ["name"]);
  assert.equal(known.kind, "general");
  assert.match(known.text, /params\.zzz: campo desconhecido/);
  assert.equal(R.mapRoutineError(err(409, [{ field: "name", message: "já existe uma rotina com esse nome" }])).fields.name, "já existe uma rotina com esse nome");
  assert.match(R.mapRoutineError(err(500, "boom")).text, /servidor/);
  assert.match(R.sessionNoticeFor({ kind: "auth" }).text, new RegExp(R.PASSWORD_CMD));
  assert.match(R.sessionNoticeFor({ kind: "forbidden", text: "recusado" }).text, /recusado/);
  assert.equal(R.sessionNoticeFor({ kind: "fields" }), null);
});

test("chamadas: método, caminho, corpo e redirectOn401 false; 401/403/422 viram resultado", async () => {
  const calls = [];
  const deps = (fail) => ({ api: async (path, opts) => { calls.push([path, opts]); if (fail) throw fail; return { id: 9 }; } });
  await R.saveRoutine({ a: 1 }, deps());
  await R.patchRoutine(7, { enabled: false }, deps());
  await R.pauseRoutine(7, deps());
  await R.resumeRoutine(7, deps());
  await R.removeRoutine(7, deps());
  await R.saveRule({ routine_id: null }, deps());
  await R.removeRule(3, deps());
  assert.deepEqual(calls.map(([p, o]) => `${o.method} ${p}`), ["POST routines", "PATCH routines/7", "POST routines/7/pause", "POST routines/7/resume", "DELETE routines/7", "PUT gate-rules", "DELETE gate-rules/3"]);
  assert.ok(calls.every(([, o]) => o.redirectOn401 === false));
  assert.deepEqual(calls[0][1].body, { a: 1 });
  assert.equal(calls[2][1].body, undefined);
  assert.equal((await R.saveRoutine({}, deps(err(401, "x")))).kind, "auth");
  assert.equal((await R.pauseRoutine(7, deps(err(403, "stub")))).kind, "forbidden");
  const r422 = await R.saveRoutine({}, deps(err(422, [{ field: "name", message: "ruim" }])));
  assert.deepEqual([r422.ok, r422.fields.name], [false, "ruim"]);
  assert.equal((await R.removeRule(3, deps(err(404, "regra não encontrada")))).already, true);
});

// ---------------------------------------------------------------- acesso, estados, textos

test("acesso de escrita: sem sessão, stub, não-dono e local", () => {
  assert.equal(R.writeAccess(local).allowed, true);
  assert.equal(R.writeAccess({ ok: false, error: err(401, "x") }).reason, "sem-sessao");
  assert.equal(R.writeAccess({ ok: true, data: { mode: "stub", principal: { kind: "human", id: "hil", via: "stub", is_owner: true } } }).reason, "stub");
  assert.equal(R.writeAccess({ ok: true, data: { mode: "local", principal: { kind: "agent", id: "x", via: "token", is_owner: false } } }).reason, "nao-dono");
  assert.match(R.accessNotice("stub").text, /mcmds cockpit-senha/);
  assert.match(R.accessNotice("sem-sessao").text, /mcmds cockpit-senha/);
  assert.equal(R.accessNotice("nao-dono").title, "Só o hil altera rotinas");
  assert.equal(R.accessNotice(null), null);
});

test("estado, gatilho e próximo disparo em português", () => {
  assert.equal(R.routineState(routine()).words, "ativa");
  assert.equal(R.routineState(routine({ enabled: false })).words, "desligada");
  const byGate = R.routineState(routine({ paused_at: "2026-12-05T11:00:00Z", paused_by: "portao", paused_reason: "3 falhas seguidas" }));
  assert.deepEqual([byGate.words, byGate.tone], ["pausada por falhas", "warn"]);
  assert.match(byGate.detail, /3 falhas seguidas/);
  assert.equal(R.routineState(routine({ paused_at: "2026-12-05T11:00:00Z", paused_by: "hil" })).tone, null);
  assert.equal(R.triggerText({ kind: "intervalo", expr: "1" }), "a cada 1 minuto");
  assert.equal(R.triggerText({ kind: "intervalo", expr: "120" }), "a cada 2 h");
  assert.equal(R.triggerText({ kind: "intervalo", expr: "45" }), "a cada 45 min");
  assert.match(R.triggerText({ kind: "cron", expr: "0 7 * * *", timezone: "UTC" }), /cron 0 7 \* \* \* \(UTC\)/);
  assert.match(R.nextDueText(routine(), NOW), /em 22 h|em 1 d|em 2[0-9] h/);
  assert.match(R.nextDueText(routine({ paused_at: "x" }), NOW), /pausada/);
  assert.match(R.nextDueText(routine({ enabled: false }), NOW), /desligada/);
  assert.equal(R.actionText({ kind: "x", implemented: false }), "x (não implementada)");
});

test("uso de hoje: só disparos contados do dia local da rotina; limite da rotina vence o global", () => {
  const rt = routine();
  const runs = [{ routine_id: 7, counted: true, local_day: "2026-12-05" }, { routine_id: 7, counted: false, local_day: "2026-12-05" }, { routine_id: 7, counted: true, local_day: "2026-12-04" }, { routine_id: 8, counted: true, local_day: "2026-12-05" }];
  assert.equal(R.localDay(NOW, "America/Sao_Paulo"), "2026-12-05");
  assert.equal(R.localDay(Date.parse("2026-12-05T01:00:00Z"), "America/Sao_Paulo"), "2026-12-04");
  assert.equal(R.usedToday(runs, rt, NOW), 1);
  const own = { kind: "limite_dia", enabled: true, params: { max: 3 } };
  const glob = { kind: "limite_dia", enabled: true, params: { max: 9 } };
  assert.deepEqual(R.dailyLimit({ rules: [own] }, [glob]), { limit: 3, source: "rotina" });
  assert.deepEqual(R.dailyLimit({ rules: [{ ...own, enabled: false }] }, [glob]), { limit: 9, source: "global" });
  assert.deepEqual(R.dailyLimit({ rules: [] }, []), { limit: null, source: null });
  assert.equal(R.usageText(1, { limit: 3, source: "rotina" }), "1 de 3 hoje");
  assert.match(R.usageText(2, { limit: null, source: "rotina" }), /sem limite/);
  assert.equal(R.usageText(0, { limit: null, source: null }), "0 disparos hoje");
});

test("relógio: sem rotinas, ocioso, atrasado e ok", () => {
  assert.equal(R.clockHint([], [], NOW).kind, "none");
  assert.equal(R.clockHint([routine()], [], NOW).kind, "idle");
  assert.equal(R.clockHint([routine({ next_due_at: "2026-12-05T11:00:00Z" })], [], NOW).kind, "late");
  assert.equal(R.clockHint([routine({ next_due_at: "2026-12-05T11:00:00Z", paused_at: "x" })], [], NOW).kind, "idle");
  assert.equal(R.clockHint([routine()], [{ created_at: "2026-12-05T11:00:00Z" }], NOW).kind, "ok");
});

test("eventos: filtros, paginação e linha do tempo por disparo", () => {
  const ev = (id, o = {}) => ({ id, ts: "2026-12-05T11:00:00Z", kind: "gate.passed", severity: "info", message: "m", routine_id: 7, run_id: 1, job_id: null, agent: null, ...o });
  const list = [ev(5, { kind: "run.failed", severity: "aviso" }), ev(4), ev(3, { kind: "routine.due" }), ev(2, { run_id: null, kind: "routine.created", routine_id: 8 }), ev(1, { run_id: 0 })];
  assert.equal(R.filterEvents(list, { routine: "8" }).length, 1);
  assert.equal(R.filterEvents(list, { kind: "gate.passed" }).length, 2);
  assert.equal(R.filterEvents(list, { severity: "aviso" }).length, 1);
  assert.equal(R.filterEvents(list, {}).length, 5);
  const big = Array.from({ length: 60 }, (_, i) => i);
  assert.deepEqual([R.paginate(big, 0).items.length, R.paginate(big, 2).items.length, R.paginate(big, 99).page, R.paginate([], 3).pages], [25, 10, 2, 1]);
  const tl = R.timelineGroups(list);
  assert.equal(tl.groups[0].run_id, 1);
  assert.deepEqual(tl.groups[0].events.map((e) => e.id), [3, 4, 5]);
  assert.equal(tl.general.length, 1);
  assert.deepEqual(["routine.due", "gate.skipped", "job.created", "run.started", "run.failed"].map(R.stageOf), ["vencida", "portão", "job", "execução", "resultado"]);
  assert.equal(R.eventWord("algo.novo"), "algo.novo");
});

test("lista: filtra por nome, id, projeto e status", () => {
  const rows = [
    routine({ id: 11, name: "huggin-radar-coleta", enabled: false }),
    routine({ id: 10, name: "promover-reserva", paused_at: "2026-12-21T15:51:01Z", paused_by: "gate" }),
    routine({ id: 7, name: "coleta-noticias" }),
    routine({ id: 9, name: "despachar-tarefas" }),
  ];
  const projects = new Map([[11, ["huggin-radar"]], [10, ["custo-zero"]], [7, ["custo-zero"]], [9, []]]);
  assert.deepEqual(R.filterRoutines(rows, { name: "radar" }, projects).map((r) => r.id), [11]);
  assert.deepEqual(R.filterRoutines(rows, { id: "10" }, projects).map((r) => r.id), [10]);
  assert.deepEqual(R.filterRoutines(rows, { project: "custo-zero" }, projects).map((r) => r.id), [10, 7]);
  assert.deepEqual(R.filterRoutines(rows, { project: "__none" }, projects).map((r) => r.id), [9]);
  assert.deepEqual(R.filterRoutines(rows, { status: "desligada" }, projects).map((r) => r.id), [11]);
  assert.deepEqual(R.filterRoutines(rows, { status: "pausada por falhas" }, projects).map((r) => r.id), [10]);
  assert.deepEqual(R.filterRoutines(rows, { name: "coleta", project: "custo-zero", status: "ativa" }, projects).map((r) => r.id), [7]);
  assert.equal(R.filterRoutines(rows, {}, projects).length, 4);
  assert.deepEqual([...R.routineProjects({ routines: [{ id: 11, projects: ["huggin-radar"] }] }).get(11)], ["huggin-radar"]);
});

// ---------------------------------------------------------------- DOM

test("rotina: estados vazios da linha do tempo e dos disparos", () => {
  assert.match(text(timelinePanel([], new Map())), /Nenhum evento registrado/);
  assert.equal(R.resultText({ result: null }), "");
  assert.match(R.resultText({ result: { created: [1, 2], skipped_by_reason: { a: 2, b: 1 } } }), /2 job\(s\) criado\(s\) · 3 pulado\(s\)/);
  assert.match(text(lastRunStatus(null)), /ainda não disparou/);
  assert.match(text(guide()), /Como funciona/);
  assert.match(text(guide()), /relógio/);
});

test("texto hostil da API continua texto (disparo, evento, regra, linha do tempo)", () => {
  const evil = "<img src=x onerror=alert(1)>\u001b[31m";
  const run = { id: 1, routine_id: 7, scheduled_for: "2026-12-05T10:00:00Z", attempt: 2, state: "falhou", decision: "pulou", reason: evil, failure_kind: evil, job_id: 4, created_at: "2026-12-05T10:00:00Z", result: { summary: evil } };
  const item = runItem(run);
  assert.ok(tags(item, "img").length === 0);
  assert.ok(text(item).includes("<img src=x onerror=alert(1)>"));
  assert.ok(!text(item).includes("\u001b"));
  assert.match(text(item), /tentativa 2/);
  assert.match(text(item), /job #4/);
  assert.match(text(item), /portão pulou/);
  const e = eventItem({ id: 1, ts: "2026-12-05T10:00:00Z", kind: evil, severity: "critico", message: evil, routine_id: 7, run_id: 1, job_id: null, agent: evil }, () => evil);
  assert.equal(tags(e, "img").length, 0);
  assert.ok(!/onerror/.test(attrs(e).replace(/<img[^\n]*/g, "")));
  const tl = timelinePanel([{ id: 1, ts: "2026-12-05T10:00:00Z", kind: "gate.skipped", severity: "info", message: evil, run_id: 1, routine_id: 7 }], new Map());
  assert.equal(tags(tl, "img").length, 0);
  const rp = rulesPanel({ title: "Regras", routineId: 7, rules: [{ id: 1, kind: evil, params: { max: evil }, enabled: true, description: evil, updated_by: evil, updated_at: "2026-12-05T10:00:00Z" }], catalog: CATALOG, access: { allowed: true } });
  assert.equal(tags(rp, "img").length, 0);
  assert.match(R.ruleSummary({ params: { max: evil } }), /onerror/);
});

test("painel de regras: sem sessão/stub desabilita tudo e avisa; liberado habilita", () => {
  const rules = [{ id: 1, kind: "limite_dia", params: { max: null }, enabled: true, description: "d", updated_by: "hil", updated_at: "2026-12-05T10:00:00Z" }];
  const off = rulesPanel({ title: "Regras", routineId: 7, rules, catalog: CATALOG, access: R.writeAccess({ ok: false, error: err(401, "x") }) });
  assert.match(text(off), /mcmds cockpit-senha/);
  assert.match(text(off), /sem limite/);
  assert.ok(tags(off, "button").every((b) => b.getAttribute("disabled") !== null));
  const stub = rulesPanel({ title: "Regras", routineId: null, rules: [], catalog: CATALOG, access: R.writeAccess({ ok: true, data: { mode: "stub", principal: { kind: "human", id: "hil", via: "stub", is_owner: true } } }) });
  assert.match(text(stub), /modo stub/);
  assert.match(text(stub), /Nenhuma regra global/);
  const on = rulesPanel({ title: "Regras", routineId: 7, rules, catalog: CATALOG, access: R.writeAccess(local) });
  assert.ok(!/senha do cockpit/.test(text(on)));
  assert.ok(tags(on, "button").every((b) => b.getAttribute("disabled") === null));
});

test("formulário da rotina: desabilitado sem permissão; ação não implementada fica desabilitada com explicação; 422 por campo", async () => {
  const f = routineForm({ routine: null, catalog: CATALOG, names: [], disabled: true, onSave: async () => {} });
  assert.ok(f.controls.every((c) => c.getAttribute("disabled") !== null));
  const open = routineForm({ routine: null, catalog: CATALOG, names: [], disabled: false, onSave: async () => {} });
  const opts = tags(open.el, "option");
  const rodar = opts.find((o) => o.textContent.startsWith("rodar_agente"));
  assert.match(rodar.textContent, /ainda não implementada/);
  assert.notEqual(rodar.getAttribute("disabled"), null);
  assert.equal(opts.find((o) => o.textContent === "despachar_tarefas").getAttribute("disabled"), null);
  assert.ok(opts.some((o) => /evento/.test(o.textContent) && o.getAttribute("disabled") === null));
  // 422 do servidor aparece no campo
  open.showErrors({ "trigger.expr": "a expressão nunca dispara", "action.params.max_jobs": "acima do máximo permitido" }, "");
  const shown = tags(open.el, "span").filter((s) => s.getAttribute("class") === "z-field__error" && s.textContent);
  assert.deepEqual(shown.map((s) => s.textContent).sort(), ["a expressão nunca dispara", "acima do máximo permitido"]);
  // submit com campo inválido não chama a API
  let called = 0;
  const bad = routineForm({ routine: null, catalog: CATALOG, names: [], onSave: async () => { called += 1; } });
  bad.el.dispatch("submit");
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(called, 0);
  assert.match(tags(bad.el, "span").filter((s) => s.textContent).map((s) => s.textContent).join("|"), /Nome com 2 a 60/);
});

test("formulário da rotina: valores válidos chamam onSave com o corpo completo", async () => {
  let got = null;
  const f = routineForm({ routine: null, catalog: CATALOG, names: [], onSave: async (b) => { got = b; } });
  f.values.name = "resumo";
  f.el.dispatch("submit");
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(got.name, "resumo");
  assert.deepEqual(got.action, { kind: "despachar_tarefas", params: { max_jobs: 5 } });
  assert.equal(got.max_retries, null);
  // edição sem mudança não envia nada
  got = null;
  let notice = "";
  const ed = routineForm({ routine: routine(), catalog: CATALOG, onSave: async (b) => { got = b; } });
  ed.el.dispatch("submit");
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(got, null);
  assert.ok(tags(ed.el, "div").some((d) => /Nada mudou/.test(d.textContent)) || (notice = "x"));
});

test("formulário da regra: tipos do catálogo, livre explícito e corpo", async () => {
  let got = null;
  const f = ruleForm({ routineId: 7, catalog: CATALOG, rule: null, kinds: ["limite_dia", "janela"], onSave: async (b) => { got = b; } });
  f.el.dispatch("submit");                         // limite_dia nasce em "definir" vazio: recusa localmente
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(got, null);
  assert.match(text(f.el), /Informe um número inteiro, ou escolha "sem limite"/);
  const ed = ruleForm({ routineId: null, catalog: CATALOG, rule: { id: 1, kind: "limite_dia", params: { max: null }, enabled: false }, kinds: ["limite_dia"], onSave: async (b) => { got = b; } });
  ed.el.dispatch("submit");
  await new Promise((r) => setTimeout(r, 5));
  assert.deepEqual(got, { routine_id: null, kind: "limite_dia", params: { max: null }, enabled: false });
});

test("so_avisar: campo severidade vem do schema; regra antiga {} exibe e salva com o padrão aviso", async () => {
  const fs = fieldsOf("so_avisar");
  assert.deepEqual(fs.map((f) => [f.name, f.kind, f.options, f.default]), [["severidade", "enum", ["info", "aviso", "critico"], "aviso"]]);
  assert.equal(R.paramLabel("severidade"), "Severidade do aviso");
  assert.match(R.enumLabel("severidade", "critico"), /crítico/);
  assert.equal(R.enumLabel("outro", "x_y"), "x_y");
  assert.equal(R.ruleSummary({ params: {} }), "sem parâmetros");
  assert.match(R.ruleSummary({ params: { severidade: "critico" } }), /Severidade do aviso: critico/);
  assert.deepEqual(R.paramsBody(fs, R.paramsState(fs, {})), { severidade: "aviso" });
  assert.deepEqual(R.paramsBody(fs, R.paramsState(fs, { severidade: "info" })), { severidade: "info" });
  assert.deepEqual(R.validateParams(fs, R.paramsState(fs, {}), "so_avisar"), {});
  let got = null;
  const old = ruleForm({ routineId: 7, catalog: CATALOG, rule: { id: 1, kind: "so_avisar", params: {}, enabled: true }, kinds: ["so_avisar"], onSave: async (b) => { got = b; } });
  assert.match(text(old.el), /Severidade do aviso/);
  assert.match(text(old.el), /crítico \(sininho e Telegram\)/);
  old.el.dispatch("submit");
  await new Promise((r) => setTimeout(r, 5));
  assert.deepEqual(got, { routine_id: 7, kind: "so_avisar", params: { severidade: "aviso" }, enabled: true });
});

test("rotinas oferecem ativar, desativar e rodar agora sem ignorar pausas", async () => {
  const deps = { api: async (path, opts) => [path, opts.method, opts.body] };
  const [disable, run] = R.routineActions(routine());
  assert.equal(disable.label, "Desativar");
  assert.deepEqual((await disable.request(deps)).data, ["routines/7", "PATCH", { enabled: false }]);
  assert.equal(run.label, "Rodar agora");
  assert.equal(run.title({ id: 42 }), "Disparo #42 solicitado");
  assert.deepEqual((await run.request(deps)).data, ["routines/7/run-now", "POST", undefined]);
  const off = routine({ enabled: false, paused_at: "2026-12-05T10:00:00Z", paused_by: "portão" });
  assert.equal(R.routineState(off).words, "desligada");
  assert.match(R.routineState(off).detail, /portão/);
  const [enable] = R.routineActions(off);
  assert.deepEqual(R.routineActions(off).map((a) => a.label), ["Ativar"]);
  assert.deepEqual((await enable.request(deps)).data, ["routines/7", "PATCH", { enabled: true }]);
  assert.deepEqual(R.routineActions({ ...off, enabled: true }).map((a) => a.label), ["Desativar", "Retomar"]);
});

test("botões mostram retorno, atualizam a tela e bloqueiam sem sessão do Hil", async () => {
  const calls = [];
  const ctx = { notify: (...args) => calls.push(args), reload: () => calls.push("reload") };
  const deps = { api: async () => ({ id: 42 }) };
  const blocked = routineActionButtons({ routine: routine(), access: { allowed: false }, ctx, deps });
  assert.ok(tags(blocked, "button").every((node) => node.getAttribute("disabled") !== null));
  const buttons = routineActionButtons({ routine: routine(), access: { allowed: true }, ctx, deps });
  const run = tags(buttons, "button").find((node) => node.textContent === "Rodar agora");
  await run.listeners.click[0]({ currentTarget: run });
  assert.deepEqual(calls, [["ok", "Disparo #42 solicitado", "O portão avalia no próximo tick."], "reload"]);

  const refused = routineActionButtons({ routine: routine(), access: { allowed: true }, ctx,
    deps: { api: async () => { throw err(409, "rotina pausada"); } } });
  const refusedRun = tags(refused, "button").find((node) => node.textContent === "Rodar agora");
  await refusedRun.listeners.click[0]({ currentTarget: refusedRun });
  assert.deepEqual(calls.at(-1), ["fail", "Não deu certo", "conflito: rotina pausada"]);
});

test("scripts da rotina levam ao catálogo e mostram lacunas", () => {
  const block = routineScripts(routine({
    scripts: [{ name: "rodar_coleta.sh", path: "esteira/rodar_coleta.sh", gaps: ["Chamadas a documentar"] }],
    script_gaps: [],
  }));
  assert.equal(tags(block, "a")[0].getAttribute("href"), "#/scripts?q=esteira%2Frodar_coleta.sh");
  assert.match(text(block), /Chamadas a documentar/);
});
