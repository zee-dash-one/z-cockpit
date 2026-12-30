import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import * as A from "../lib/alerts-view.js";
import { alertItem, emptyAlerts, channelForm, channelsPanel, settingsPanels, rulesPanel, catalogPanels, guide } from "../lib/alerts-ui.js";

installFakeDom();

const NOW = Date.parse("2026-12-05T12:00:00Z");
const walk = (n, out = []) => { out.push(n); for (const c of n.childNodes || []) walk(c, out); return out; };
const all = (nodes) => [].concat(nodes).filter(Boolean).flatMap((n) => walk(n));
const text = (nodes) => [].concat(nodes).filter(Boolean).map((n) => n.textContent).join("\n");
const attrs = (nodes) => all(nodes).flatMap((n) => (n.attributes ? [...n.attributes.entries()].map(([k, v]) => `${k}=${v}`) : [])).join("\n");
const tags = (nodes, tag) => all(nodes).filter((n) => n.tagName === tag.toUpperCase());
const slot = (nodes, name) => all(nodes).find((n) => n.getAttribute && n.getAttribute("data-slot") === name);
const err = (status, detail) => Object.assign(new Error(typeof detail === "string" ? detail : "x"), { status, detail });
const local = { ok: true, data: { mode: "local", principal: { kind: "human", id: "hil", via: "local", is_owner: true } } };
const ALLOWED = A.writeAccess(local);
const BLOCKED = A.writeAccess({ ok: false, error: { status: 401 } });
const ctx = { notify() {}, reload() {} };

const alert = (o = {}) => ({ id: 3, fingerprint: "f", source: "rotina.falhou", kind: "rotina.falhou", title: "Rotina falhou", severity: "aviso", state: "aberto", summary: "a rotina x falhou", detail: null, count: 2, oneshot: false,
  first_at: "2026-12-05T10:00:00Z", last_at: "2026-12-05T11:00:00Z", resolved_at: null, resolved_reason: null, acked_at: null, acked_by: null, dismissed_at: null, dismissed_by: null, last_notified_at: null, reminders: 1,
  routine_id: 7, job_id: null, project: "z-cockpit", agent: "claude", ...o });
const channel = (o = {}) => ({ id: 2, kind: "telegram", name: "meu-telegram", enabled: false, config: { chat_id: "-100123" }, secret_ref: "z-vault://z-cockpit/prod/TELEGRAM_BOT_TOKEN", removable: false, ...o });
const SININHO = { id: 1, kind: "sininho", name: "sininho", enabled: true, config: {}, secret_ref: null, removable: false };
const CATALOG = { kinds: { "rotina.falhou": { title: "Rotina falhou", description: "d", oneshot: false, resolve_on_ack: false, default_channels: { info: [], aviso: ["sininho"], critico: ["sininho", "telegram"] } }, "cota.agente": { title: "Cota de agente", description: "c", oneshot: false, resolve_on_ack: false, default_channels: { info: [], aviso: ["sininho"], critico: ["sininho"] } } },
  detectors: [{ name: "cota", kinds: ["cota.agente"], mode: "estado", where: ["tick"], description: "janelas", implemented: true }], not_implemented: { "disco.enchendo": "sem faixa de disco" }, severities: ["info", "aviso", "critico"] };
const SETTINGS = { reaviso: { aviso: 24, critico: 4, por_tipo: { "cota.agente": null } }, silencio_noturno: { ligado: true, inicio: "22:00", fim: "06:00", fuso: "America/Sao_Paulo", canais: ["telegram"] }, silencios: { itens: [{ tipo: "cota.agente", rotina_id: null, ate: "2026-12-05T18:00:00Z" }] },
  resumo_diario: { canais: ["sininho", "email"] }, quota_alert_windows: { padrao: ["weekly", "monthly"], por_provedor: { openrouter: ["daily"] } }, quota_contas: { provedores: {} },
  tarefas: { alta_sem_responsavel_dias: 3, em_andamento_parada_dias: 7, bloqueada_parada_dias: 7 }, prazos: { aprovacao_horas: 4, relogio_parado_min: 5, login_falhas: 10, login_janela_min: 15 },
  entrega: { max_tentativas: 3, esperas_min: [1, 5, 30], timeout_s: 10, lote: 20, link_base: null } };

// ---------------------------------------------------------------- estados e filtros

test("estado: dispensado vale mais; filtros por estado e severidade", () => {
  assert.equal(A.alertState(alert()).words, "aberto");
  assert.equal(A.alertState(alert({ dismissed_at: "x" })).words, "dispensado");
  assert.equal(A.alertState(alert({ state: "resolvido" })).words, "resolvido");
  const list = [alert({ id: 1 }), alert({ id: 2, state: "reconhecido" }), alert({ id: 3, state: "resolvido" }), alert({ id: 4, dismissed_at: "x" }), alert({ id: 5, severity: "critico" })];
  const ids = (f) => A.filterAlerts(list, f).map((a) => a.id);
  assert.deepEqual(ids({ state: "vivos" }), [1, 2, 5]);
  assert.deepEqual(ids({ state: "aberto" }), [1, 5]);
  assert.deepEqual(ids({ state: "resolvido" }), [3]);
  assert.deepEqual(ids({ state: "dispensado" }), [4]);
  assert.deepEqual(ids({ state: "todos" }), [1, 2, 3, 4, 5]);
  assert.deepEqual(ids({ state: "vivos", severity: "critico" }), [5]);
  assert.deepEqual(A.liveSummary({ "aberto:aviso": 2, "reconhecido:critico": 1 }), { aberto: 2, reconhecido: 1, total: 3, critico: 1 });
  assert.equal(A.canAck(alert()), true);
  assert.equal(A.canAck(alert({ state: "reconhecido" })), false);
  assert.equal(A.canDismiss(alert({ dismissed_at: "x" })), false);
});

test("entregas: frase por estado, agrupamento e entrega parada", () => {
  const d = { id: 1, alert_id: 3, channel_id: 2, state: "falhou", round: 2, attempts: 3, next_attempt_at: null, sent_at: null, error: "telegram: http 401", reason: null, created_at: "2026-12-05T11:00:00Z" };
  const t = A.deliveryText(d, "meu-telegram");
  assert.match(t, /meu-telegram: falhou/); assert.match(t, /reaviso 1/); assert.match(t, /3 tentativa/); assert.match(t, /erro: telegram: http 401/);
  assert.match(A.deliveryText({ ...d, state: "enviada", error: null, round: 1, sent_at: "2026-12-05T11:01:00Z" }, "x"), /primeiro aviso.*aceita pelo provedor/);
  assert.match(A.deliveryText({ ...d, state: "pulada", error: null, reason: "canal desligado" }, "x"), /pulada.*canal desligado/);
  assert.equal(A.groupDeliveries([{ ...d, id: 5 }, { ...d, id: 4 }]).get(3)[0].id, 4);
  const pend = { ...d, state: "pendente", next_attempt_at: null, created_at: "2026-12-05T11:00:00Z" };
  assert.equal(A.stuckDeliveries([pend], NOW).length, 1);
  assert.equal(A.stuckDeliveries([{ ...pend, created_at: "2026-12-05T11:58:00Z" }], NOW).length, 0);
});

test("relógio: nunca bateu, parado e em dia; parâmetro alerta do link", () => {
  assert.equal(A.clockNote({ last_tick_at: null }).kind, "none");
  assert.equal(A.clockNote({ last_tick_at: "2026-12-05T11:00:00Z", stalled: true, stall_after_min: 5 }, NOW).kind, "stalled");
  assert.equal(A.clockNote({ last_tick_at: "2026-12-05T11:59:00Z", stalled: false }, NOW).kind, "ok");
  assert.equal(A.alertParam("#/notificacoes?alerta=12"), 12);
  assert.equal(A.alertParam("#/notificacoes?alerta=<script>"), null);
  assert.equal(A.alertParam("#/notificacoes"), null);
});

// ---------------------------------------------------------------- acesso e erros 401/403/422

test("acesso: sem sessão, stub e não-dono avisam com mcmds cockpit-senha", () => {
  assert.equal(A.accessNotice(null), null);
  for (const r of ["sem-sessao", "stub"]) assert.match(A.accessNotice(r).text, /mcmds cockpit-senha/);
  assert.match(A.accessNotice("nao-dono").title, /hil/);
  assert.equal(BLOCKED.allowed, false);
  assert.equal(ALLOWED.allowed, true);
});

test("erros: 401, 403, 422 por campo (config.x vira x) e campo desconhecido vai ao texto geral", () => {
  assert.equal(A.mapAlertError(err(401, "x")).kind, "auth");
  assert.equal(A.sessionNoticeFor(A.mapAlertError(err(401, "x"))).title, "Reative a senha do cockpit para alterar");
  const f = A.mapAlertError(err(403, "agente não pode"));
  assert.equal(f.kind, "forbidden");
  assert.match(A.sessionNoticeFor(f).text, /mcmds cockpit-senha/);
  const m = A.mapAlertError(err(422, [{ field: "config.chat_id", message: "chat_id inválido" }, { field: "secret_ref", message: "ref ruim" }, { field: "zzz", message: "?" }]), A.CHANNEL_KNOWN);
  assert.equal(m.kind, "fields");
  assert.equal(m.fields.chat_id, "chat_id inválido"); assert.equal(m.fields.secret_ref, "ref ruim");
  assert.match(m.text, /zzz/);
  assert.equal(A.mapAlertError(err(409, [{ field: "id", message: "alerta já resolvido" }])).kind, "fields");
  assert.equal(A.mapAlertError(err(500, "boom")).kind, "general");
});

// ---------------------------------------------------------------- canais: validação, corpos e segredo

test("canal telegram: validação espelha o servidor e recusa valor com cara de segredo", () => {
  const ok = { ...A.formFromChannel(null, "telegram"), name: "meu-telegram", chat_id: "-100123", secret_ref: "z-vault://z-cockpit/prod/TELEGRAM_BOT_TOKEN" };
  assert.equal(A.validateChannelForm(ok).ok, true);
  assert.equal(A.validateChannelForm({ ...ok, secret_ref: "z-file://z-cockpit/prod/TELEGRAM_BOT_TOKEN" }).ok, true);
  for (const bad of ["z-file://../prod/K", "file://x/prod/K", "z-file:///etc/passwd"]) assert.ok(A.validateChannelForm({ ...ok, secret_ref: bad }).errors.secret_ref, bad);
  assert.ok(A.validateChannelForm({ ...ok, name: "A" }).errors.name);
  assert.ok(A.validateChannelForm({ ...ok, name: "meu-telegram" }, { names: ["meu-telegram"] }).errors.name);
  assert.equal(A.validateChannelForm({ ...ok }, { names: ["meu-telegram"], selfName: "meu-telegram" }).ok, true);
  assert.ok(A.validateChannelForm({ ...ok, chat_id: "abc" }).errors.chat_id);
  assert.equal(A.validateChannelForm({ ...ok, chat_id: "@meucanal" }).ok, true);
  for (const bad of ["", "TELEGRAM_BOT_TOKEN", "z-vault://x/staging/KEY", "z-vault://x/prod/minusculo"]) assert.ok(A.validateChannelForm({ ...ok, secret_ref: bad }).errors.secret_ref, bad);
  const token = "123456789:AAH-abcdefghijklmnopqrstuvwxyz0123";
  const r = A.validateChannelForm({ ...ok, secret_ref: token });
  assert.match(r.errors.secret_ref, /parece um segredo/);
  assert.ok(!JSON.stringify(r).includes(token), "o valor nunca é ecoado na mensagem");
  assert.ok(A.validateChannelForm({ ...ok, chat_id: "sk-abcdefghijklmnopqrst" }).errors.chat_id);
});

test("canal e-mail: campos, porta, tls e senha fora", () => {
  const ok = { ...A.formFromChannel(null, "email"), name: "meu-email", para: "a@b.com", de: "z@b.com", smtp_host: "smtp.b.com", smtp_porta: "465", smtp_usuario: "z@b.com", tls: "ssl", secret_ref: "z-vault://z-cockpit/prod/SMTP_PASSWORD" };
  assert.equal(A.validateChannelForm(ok).ok, true);
  assert.ok(A.validateChannelForm({ ...ok, para: "nao-e-email" }).errors.para);
  assert.ok(A.validateChannelForm({ ...ok, smtp_host: "a b" }).errors.smtp_host);
  for (const p of ["0", "70000", "x", ""]) assert.ok(A.validateChannelForm({ ...ok, smtp_porta: p }).errors.smtp_porta, p);
  assert.ok(A.validateChannelForm({ ...ok, tls: "none" }).errors.tls);
  assert.ok(A.validateChannelForm({ ...ok, smtp_usuario: "senha com espaço" }).errors.smtp_usuario);
  assert.deepEqual(A.channelCreateBody(ok), { kind: "email", name: "meu-email", config: { para: "a@b.com", de: "z@b.com", smtp_host: "smtp.b.com", smtp_porta: 465, smtp_usuario: "z@b.com", tls: "ssl" }, secret_ref: "z-vault://z-cockpit/prod/SMTP_PASSWORD" });
});

test("canal: POST nunca leva enabled; PATCH só o que mudou; null quando nada mudou", () => {
  const ch = channel();
  const v = A.formFromChannel(ch);
  assert.ok(!("enabled" in A.channelCreateBody({ ...v, kind: "telegram" })));
  assert.equal(A.channelPatchBody(ch, v), null);
  assert.deepEqual(A.channelPatchBody(ch, { ...v, name: "outro-nome" }), { name: "outro-nome" });
  assert.deepEqual(A.channelPatchBody(ch, { ...v, chat_id: "-1" }), { config: { chat_id: "-1" } });
  assert.deepEqual(A.channelPatchBody(ch, { ...v, secret_ref: "z-vault://z-cockpit/prod/OUTRA" }), { secret_ref: "z-vault://z-cockpit/prod/OUTRA" });
});

test("canal desligado explica o que falta; sininho não tem dica", () => {
  assert.match(A.enableHints(channel(), []).join(" "), /Nasceu desligado/);
  assert.match(A.enableHints(channel(), []).join(" "), /Nenhum teste/);
  assert.match(A.enableHints(channel(), [{ channel_id: 2, state: "falhou", error: "telegram: http 401" }]).join(" "), /último teste falhou/);
  assert.deepEqual(A.enableHints(channel({ enabled: true }), []), []);
  assert.deepEqual(A.enableHints(SININHO, []), []);
});

// ---------------------------------------------------------------- configuração

test("reaviso: horas 1..168 ou null explícito; tipo repetido ou desconhecido", () => {
  const base = { aviso: A.hoursState(24), critico: A.hoursState(4), por_tipo: [] };
  assert.deepEqual(A.validateReaviso(base).body, { reaviso: { por_tipo: {}, aviso: 24, critico: 4 } });
  assert.equal(A.validateReaviso({ ...base, aviso: { never: true, n: "" } }).body.reaviso.aviso, null);
  for (const n of ["0", "169", "x", "", "1.5"]) assert.ok(A.validateReaviso({ ...base, critico: { never: false, n } }).errors["reaviso.critico"], n);
  const kinds = ["cota.agente"];
  assert.deepEqual(A.validateReaviso({ ...base, por_tipo: [{ kind: "cota.agente", never: true, n: "" }] }, kinds).body.reaviso.por_tipo, { "cota.agente": null });
  assert.ok(A.validateReaviso({ ...base, por_tipo: [{ kind: "nao.existe", never: false, n: "2" }] }, kinds).errors["reaviso.por_tipo.0"]);
  assert.ok(A.validateReaviso({ ...base, por_tipo: [{ kind: "cota.agente", never: false, n: "2" }, { kind: "cota.agente", never: false, n: "3" }] }, kinds).errors["reaviso.por_tipo.1"]);
});

test("silêncio noturno: HH:MM, início diferente do fim, fuso e ao menos um canal", () => {
  const v = A.noturnoFromSettings(SETTINGS.silencio_noturno);
  assert.equal(A.validateNoturno(v).ok, true);
  assert.deepEqual(A.validateNoturno({ ...v, canais: ["email", "telegram"] }).body.silencio_noturno.canais, ["telegram", "email"]);
  assert.ok(A.validateNoturno({ ...v, inicio: "25:00" }).errors["silencio_noturno.inicio"]);
  assert.ok(A.validateNoturno({ ...v, fim: "22:00" }).errors["silencio_noturno.fim"]);
  assert.ok(A.validateNoturno({ ...v, fuso: "Marte/Olimpo" }).errors["silencio_noturno.fuso"]);
  assert.ok(A.validateNoturno({ ...v, canais: [] }).errors["silencio_noturno.canais"]);
  assert.equal(A.validateNoturno({ ...v, ligado: false }).body.silencio_noturno.ligado, false);
});

test("silêncios: máximo 24 h, tipo OU rotina, existentes preservados", () => {
  const opts = { kinds: ["cota.agente"], routineIds: [7], now: NOW };
  const keep = { tipo: "cota.agente", rotina_id: null, ate: "2026-12-05T18:00:00Z", horas: "" };
  assert.deepEqual(A.validateSilencios([keep], opts).body, { silencios: { itens: [{ tipo: "cota.agente", ate: "2026-12-05T18:00:00Z" }] } });
  const novo = (o) => ({ tipo: "", rotina_id: 7, ate: null, horas: "2", ...o });
  assert.deepEqual(A.validateSilencios([novo()], opts).body.silencios.itens, [{ rotina_id: 7, ate: "2026-12-05T14:00:00Z" }]);
  for (const hrs of ["0", "25", "24.5", "x", ""]) assert.ok(A.validateSilencios([novo({ horas: hrs })], opts).errors["silencios.itens.0.ate"], hrs);
  const e24 = A.validateSilencios([novo({ horas: "24" })], opts).body.silencios.itens[0].ate;
  assert.ok(Date.parse(e24) < NOW + 24 * 3_600_000, "24 h nunca passa do limite do servidor");
  assert.ok(A.validateSilencios([novo({ tipo: "cota.agente" })], opts).errors["silencios.itens.0.alvo"]);
  assert.ok(A.validateSilencios([novo({ rotina_id: 99 })], opts).errors["silencios.itens.0.rotina_id"]);
  assert.ok(A.validateSilencios([novo({ rotina_id: null, tipo: "x.y" })], opts).errors["silencios.itens.0.tipo"]);
  assert.match(A.silenceLeft(keep, NOW), /faltam 6 h 0 min/);
});

test("janelas de cota, tarefas e prazos", () => {
  const w = A.windowsFromSettings(SETTINGS.quota_alert_windows);
  assert.deepEqual(A.validateWindows(w).body.quota_alert_windows, { padrao: ["weekly", "monthly"].sort((a, b) => ["daily", "weekly", "monthly"].indexOf(a) - ["daily", "weekly", "monthly"].indexOf(b)), por_provedor: { openrouter: ["daily"] } });
  assert.ok(A.validateWindows({ ...w, por_provedor: [{ provedor: "Open Router", janelas: [] }] }).errors["quota_alert_windows.por_provedor.0"]);
  assert.ok(A.validateWindows({ ...w, por_provedor: [{ provedor: "a", janelas: [] }, { provedor: "a", janelas: [] }] }).errors["quota_alert_windows.por_provedor.1"]);
  assert.ok(A.validateInts("tarefas", { alta_sem_responsavel_dias: "366", em_andamento_parada_dias: "7", bloqueada_parada_dias: "7" }).errors["tarefas.alta_sem_responsavel_dias"]);
  assert.ok(A.validateInts("prazos", { aprovacao_horas: "4", relogio_parado_min: "1", login_falhas: "10", login_janela_min: "15" }).errors["prazos.relogio_parado_min"]);
  assert.deepEqual(A.resumoBody(["email", "sininho"]), { resumo_diario: { canais: ["sininho", "email"] } });
});

// ---------------------------------------------------------------- regras de aviso

test("regra de aviso: validação, corpo completo com null e patch mínimo", () => {
  const ko = A.kindOptions(CATALOG.kinds);
  assert.deepEqual(ko.prefixes.sort(), ["cota.*", "rotina.*"]);
  const opts = { kinds: ko.exact, prefixes: ko.prefixes, channelIds: [1, 2], routineIds: [7] };
  const v = { ...A.ruleFromRule(null), severity: "critico", kind: "cota.*", channels: [2, 1] };
  assert.equal(A.validateRuleForm(v, opts).ok, true);
  assert.deepEqual(A.ruleBody(v), { name: "", severity: "critico", kind: "cota.*", routine_id: null, agent: null, project: null, channels: [1, 2], enabled: true });
  assert.deepEqual(A.ruleBody({ ...A.ruleFromRule(null) }).channels, [], "channels [] = só histórico, explícito");
  assert.ok(A.validateRuleForm({ ...v, kind: "nada.*" }, opts).errors.kind);
  assert.ok(A.validateRuleForm({ ...v, channels: [9] }, opts).errors.channels);
  assert.ok(A.validateRuleForm({ ...v, agent: "gpt" }, opts).errors.agent);
  assert.ok(A.validateRuleForm({ ...v, routine_id: "55" }, opts).errors.routine_id);
  assert.ok(A.validateRuleForm({ ...v, project: "../x" }, opts).errors.project);
  const rule = { id: 4, name: "r", severity: "critico", kind: "cota.*", routine_id: null, agent: null, project: null, channels: [1, 2], enabled: true };
  assert.equal(A.rulePatchBody(rule, A.ruleFromRule(rule)), null);
  assert.deepEqual(A.rulePatchBody(rule, { ...A.ruleFromRule(rule), severity: "", enabled: false }), { severity: null, enabled: false });
  const s = A.ruleSummary(rule, new Map([[1, "sininho"], [2, "meu-telegram"]]), new Map());
  assert.match(s.when, /severidade crítico · tipo cota\.\*/); assert.equal(s.to, "sininho, meu-telegram");
  assert.equal(A.ruleSummary({ ...rule, severity: null, kind: null, channels: [] }).to, "nenhum (só histórico)");
});

// ---------------------------------------------------------------- catálogo

test("catálogo: não implementados vêm da API ou do texto da doc", () => {
  assert.deepEqual(A.notImplementedList(CATALOG), [{ name: "disco.enchendo", reason: "sem faixa de disco" }]);
  const fb = A.notImplementedList(null).map((n) => n.name);
  for (const n of ["cofre.acesso_incomum"]) assert.ok(fb.includes(n), n);
});

// ---------------------------------------------------------------- chamadas

test("chamadas: caminhos, métodos e corpos; 404 ao apagar regra já apagada é sucesso", async () => {
  const calls = [];
  const api = async (path, o) => { calls.push([path, o.method, o.body, o.redirectOn401]); return { ok: 1 }; };
  const d = { api };
  await A.ackAlert(3, d); await A.dismissAlert(3, d); await A.taskForAlert(3, d); await A.createChannel({ a: 1 }, d); await A.patchChannel(2, { enabled: true }, d); await A.testChannel(2, d);
  await A.saveSettings({ quota_faixa: {} }, d); await A.createRule({ r: 1 }, d); await A.patchRule(4, { enabled: false }, d); await A.deleteRule(4, d);
  assert.deepEqual(calls.map((c) => `${c[1]} ${c[0]}`), ["POST alerts/3/ack", "POST alerts/3/dismiss", "POST alerts/3/task", "POST alert-channels", "PATCH alert-channels/2", "POST alert-channels/2/test", "PUT alerts/settings", "POST notify-rules", "PATCH notify-rules/4", "DELETE notify-rules/4"]);
  assert.ok(calls.every((c) => c[3] === false), "401 em escrita não redireciona: a tela avisa");
  assert.deepEqual(calls[3][2], { a: 1 });
  const r = await A.deleteRule(9, { api: async () => { throw err(404, "regra não encontrada"); } });
  assert.equal(r.ok, true);
  const bad = await A.createChannel({}, { api: async () => { throw err(422, [{ field: "name", message: "nome ruim" }]); }, known: A.CHANNEL_KNOWN });
  assert.equal(bad.ok, false); assert.equal(bad.fields.name, "nome ruim");
  const e401 = await A.ackAlert(3, { api: async () => { throw err(401, "sem sessão"); } });
  assert.equal(e401.kind, "auth");
});

// ---------------------------------------------------------------- DOM

const HOSTILE = "<img src=x onerror=alert(1)>";

test("alerta: texto hostil é só texto; ações desabilitadas sem sessão local; entregas por canal com a nota de leitura", () => {
  const a = alert({ title: HOSTILE, summary: `${HOSTILE} <script>x</script>`, project: HOSTILE });
  const deliveries = [{ id: 1, alert_id: 3, channel_id: 2, state: "enviada", round: 1, attempts: 1, next_attempt_at: null, sent_at: "2026-12-05T11:01:00Z", error: null, reason: null }];
  const node = alertItem({ alert: a, deliveries, channels: new Map([[2, channel()]]), routineNames: new Map([[7, "resumo"]]), access: BLOCKED, onAct() {} });
  assert.ok(text(node).includes(HOSTILE));
  assert.equal(tags(node, "img").length, 0); assert.equal(tags(node, "script").length, 0);
  assert.ok(!/onerror/.test(attrs(node)));
  const btns = tags(node, "button");
  assert.deepEqual(btns.map((b) => b.textContent), ["Ciente", "Chamar agente", "Dispensar"]);
  assert.ok(btns.every((b) => b.getAttribute("disabled") !== null));
  assert.match(text(node), /meu-telegram: enviada/);
  assert.match(text(node), /não dizem se alguém leu/);
  assert.match(text(node), /rotina resumo/);
  const open = alertItem({ alert: alert(), deliveries: [], channels: new Map(), routineNames: new Map(), access: ALLOWED, onAct() {} });
  assert.ok(tags(open, "button").every((b) => b.getAttribute("disabled") === null));
  const ack = alertItem({ alert: alert({ state: "reconhecido" }), deliveries: [], channels: new Map(), routineNames: new Map(), access: ALLOWED, onAct() {} });
  assert.equal(tags(ack, "button")[0].getAttribute("disabled"), "");
  assert.equal(tags(ack, "button")[1].getAttribute("disabled"), null);
  const resolved = alertItem({ alert: alert({ state: "resolvido" }), deliveries: [], channels: new Map(), routineNames: new Map(), access: ALLOWED, onAct() {} });
  assert.equal(tags(resolved, "button").find((b) => b.textContent === "Chamar agente").getAttribute("disabled"), null);
  assert.match(text(open), /Sem entregas/);
});

test("estado vazio explica alerta, reaviso, sem escalada e o que falta ligar", () => {
  const t = text(emptyAlerts({ last_tick_at: null }, false));
  assert.match(t, /Nenhum alerta ainda/); assert.match(t, /Reaviso/); assert.match(t, /Sem escalada/); assert.match(t, /Hil ainda precisa ligar/); assert.match(t, /relógio/i);
  assert.match(text(emptyAlerts({ last_tick_at: null }, true)), /com esses filtros/);
});

test("formulário de canal: só referência, nenhum campo de segredo", () => {
  for (const kind of ["telegram", "email"]) {
    const f = channelForm({ channel: null, kind, names: [], disabled: false, onSave() {} });
    const inputs = tags(f.el, "input");
    assert.ok(inputs.length >= 3);
    assert.ok(inputs.every((i) => i.getAttribute("type") !== "password"), "nenhum campo de senha");
    const labels = inputs.map((i) => (i.getAttribute("aria-label") || "").toLowerCase());
    assert.ok(labels.includes("referência do segredo"));
    assert.ok(!labels.some((l) => /^(senha|token|segredo|secret|password)/.test(l)));
    assert.match(text(f.el), /nunca pede, guarda nem mostra o valor/);
  }
  const all_ = (n) => text(n);
  assert.match(all_(channelForm({ channel: null, kind: "email", names: [], disabled: false, onSave() {} }).el), /A senha NÃO vai aqui/);
});

test("canais: sininho fixo, externo desligado com 'Para ligar', segredo só como referência, sem apagar", () => {
  const secretLike = "123456789:AAH-abcdefghijklmnopqrstuvwxyz0123";
  const nodes = channelsPanel({ channels: [SININHO, channel({ config: { chat_id: "-1" } })], deliveries: [], access: ALLOWED, ctx });
  const t = text(nodes);
  assert.match(t, /O sininho existe sempre/); assert.match(t, /Para ligar/); assert.match(t, /Nasceu desligado/);
  assert.match(t, /z-vault:\/\/z-cockpit\/prod\/TELEGRAM_BOT_TOKEN/);
  assert.ok(!t.includes(secretLike));
  assert.ok(!tags(nodes, "button").some((b) => b.textContent === "Apagar"), "a API não apaga canal");
  assert.match(t, /não existe na API/);
  const sin = all(nodes).find((n) => n.getAttribute && n.getAttribute("data-channel") === "1");
  const sb = tags(sin, "button");
  assert.equal(sb.find((b) => b.textContent === "Desligar").getAttribute("disabled"), "");
  assert.equal(tags(sin, "details").length, 0, "sininho não tem edição");
  assert.ok(tags(nodes, "input").every((i) => i.getAttribute("type") !== "password"));
  const off = channelsPanel({ channels: [channel()], deliveries: [], access: BLOCKED, ctx });
  assert.ok(tags(off, "button").every((b) => b.getAttribute("disabled") !== null));
});

test("canais: nome hostil é só texto", () => {
  const nodes = channelsPanel({ channels: [channel({ name: HOSTILE, config: { chat_id: HOSTILE } })], deliveries: [], access: ALLOWED, ctx });
  assert.equal(tags(nodes, "img").length, 0);
  assert.ok(text(nodes).includes(HOSTILE));
});

test("configuração: todos os grupos, limite de 24 h visível, padrões e somente leitura", () => {
  const nodes = settingsPanels({ settings: { effective: SETTINGS, defaults: SETTINGS }, kinds: CATALOG.kinds, routines: [{ id: 7, name: "resumo" }], access: ALLOWED, ctx });
  const t = text(nodes);
  for (const s of ["Reaviso", "Silêncio noturno", "Silêncio por tipo ou rotina", "Janelas de cota que alertam", "Tarefa em danger", "Prazos dos detectores", "Resumo diário", "Só leitura"]) assert.ok(t.includes(s), s);
  assert.match(t, /MÁXIMO 24 h/);
  assert.match(t, /aviso 24 h, crítico 4 h/);
  assert.match(t, /nunca \(sem reaviso\)/);
  assert.match(t, /Link das mensagens: não configurado/);
  assert.ok(tags(nodes, "input").every((i) => i.getAttribute("type") !== "password"));
  const off = settingsPanels({ settings: { effective: SETTINGS, defaults: SETTINGS }, kinds: CATALOG.kinds, routines: [], access: BLOCKED, ctx });
  assert.ok(tags(off, "button").every((b) => b.getAttribute("disabled") !== null));
});

test("configuração: sem cartão de quota_faixa, com nota e link; chave ausente ou desconhecida não quebra", () => {
  const t = text(settingsPanels({ settings: { effective: SETTINGS, defaults: SETTINGS }, kinds: CATALOG.kinds, routines: [], access: ALLOWED, ctx }));
  assert.ok(!t.includes("Faixa dos alertas de cota"));
  assert.match(t, /faixa de cota .* régua única, em Configuração › Faixas/);
  const nodes = settingsPanels({ settings: { effective: { ...SETTINGS, chave_nova: { x: 1 } }, defaults: {} }, kinds: CATALOG.kinds, routines: [], access: ALLOWED, ctx });
  assert.ok(attrs(nodes).includes("href=/cockpit/config/"));
  for (const bad of [{ effective: {}, defaults: {} }, { effective: { tarefas: null }, defaults: { tarefas: null } }, {}, null]) assert.doesNotThrow(() => settingsPanels({ settings: bad, kinds: {}, routines: [], access: ALLOWED, ctx }));
  assert.equal(A.INT_GROUPS.quota_faixa, undefined);
});

test("rótulos dos tipos: 4 novos em português, título da API vence, desconhecido legível", () => {
  assert.equal(A.kindLabel("rotina.aviso", {}), "Rotina: só avisar");
  assert.equal(A.kindLabel("disco.enchendo", {}), "Disco enchendo");
  assert.equal(A.kindLabel("git.main_a_frente_de_prod", null), "Main à frente de prod");
  assert.equal(A.kindLabel("deploy.sem_backup", undefined), "Deploy sem backup recente");
  assert.equal(A.kindLabel("disco.enchendo", { "disco.enchendo": { title: "Título do servidor" } }), "Título do servidor");
  assert.equal(A.kindLabel("zzz.novo_tipo", {}), "Zzz novo tipo");
  assert.ok(A.kindLabel("a".repeat(200), {}).length <= 48);
  assert.equal(A.kindLabel(null, {}), "tipo desconhecido");
  const cat = { detectors: [{ name: "disco", kinds: ["disco.enchendo", "x.y"], mode: "estado", where: ["tick"], description: "d" }, { name: "novo.det", kinds: [], mode: "evento", where: [] , description: "d" }],
    kinds: { "disco.enchendo": { title: "Disco enchendo", description: "d", default_channels: {} }, "x.y": null } };
  let nodes; assert.doesNotThrow(() => { nodes = catalogPanels(cat); });
  const t = text(nodes);
  assert.match(t, /Disco\n?/); assert.match(t, /Tipos: Disco enchendo, X y/); assert.match(t, /Novo det/);
});

test("regras de aviso: lista, padrão global e estado vazio", () => {
  const rule = { id: 4, name: HOSTILE, severity: "critico", kind: null, routine_id: null, agent: null, project: null, channels: [], enabled: true };
  const nodes = rulesPanel({ rules: [rule], catalog: CATALOG, channels: [SININHO, channel()], routines: [], access: ALLOWED, ctx });
  const t = text(nodes);
  assert.ok(t.includes(HOSTILE)); assert.equal(tags(nodes, "img").length, 0);
  assert.match(t, /nenhum \(só histórico\)/); assert.match(t, /padrão global/); assert.match(t, /Vence a regra mais específica/);
  assert.match(text(rulesPanel({ rules: [], catalog: CATALOG, channels: [], routines: [], access: ALLOWED, ctx })), /Nenhuma regra: vale só o padrão global/);
});

test("catálogo: detectores, tipos e 'ainda não'; guia recolhível", () => {
  const nodes = catalogPanels(CATALOG);
  const t = text(nodes);
  assert.match(t, /Detectores/); assert.match(t, /O que dispara: janelas/); assert.match(t, /Cota de agente/); assert.match(t, /Detector: cota/);
  assert.match(t, /Ainda não implementados/); assert.match(t, /disco\.enchendo/); assert.match(t, /ainda não/);
  const g = guide();
  assert.equal(g.tagName, "DETAILS");
  assert.equal(g.getAttribute("open"), null, "o guia nasce recolhido");
  assert.match(text(g), /Enviada quer dizer que o provedor aceitou/);
});
