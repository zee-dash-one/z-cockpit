// Tela "Notificações" (plano 09, fase 3, segunda parte): lógica pura (textos, estados, filtros, validação local, corpos, erros e chamadas).
// Contrato: server/api_alerts.py + server/alerts.py. GET é aberto; TODA escrita (inclusive "Ciente" e dispensar) é só do `hil` com sessão LOCAL.
// Regras:
// - o segredo NUNCA passa por aqui: o canal guarda só a REFERÊNCIA (z-vault:// ou z-file://<ns>/<env>/<CHAVE>); valor com cara de segredo é recusado antes de sair;
// - "sem limite / nunca" é escolha explícita e vai como `null`, nunca como omissão;
// - toda validação local espelha o servidor; o servidor valida de novo e o 422 por campo aparece na tela;
// - texto vindo da API é sempre texto (a camada de DOM usa h()).
import { agoText, parseTs } from "./format.js";
import { EXEC_AGENTS } from "./agents-view.js";   // the agents a rule can name come from the registry
/** Agents a rule can name (the registry, read when the form opens). */
export const agentChoices = () => [...EXEC_AGENTS];
import { mapRoutineError, PASSWORD_CMD } from "./routines-view.js";
import { writeAccess as grantWriteAccess } from "./run-grant-view.js";

export { PASSWORD_CMD };
export const writeAccess = grantWriteAccess;

export const SEVERITIES = ["info", "aviso", "critico"];
export const SEVERITY_WORD = { info: "info", aviso: "aviso", critico: "crítico" };
export const STATE_WORD = { aberto: "aberto", reconhecido: "reconhecido", resolvido: "resolvido" };
export const DELIVERY_WORD = { pendente: "pendente", enviada: "enviada", falhou: "falhou", pulada: "pulada" };
export const CHANNEL_KIND_WORD = { sininho: "sininho (no cockpit)", telegram: "Telegram", email: "e-mail" };
export const SILENCE_MAX_H = 24;
export const WINDOWS = [["daily", "diária"], ["weekly", "semanal"], ["monthly", "mensal"]];
export const STUCK_MIN = 10;

export const GUIDE = [
  "Alerta é um aviso do cockpit sobre algo que pede atenção (rotina que falhou, relógio parado, cota perto do fim). Ele nasce de um detector, por transição: abre quando a condição aparece e resolve sozinho quando ela some. Não repete a cada minuto.",
  "Estados: aberto (ninguém viu), reconhecido (o Hil deu Ciente; o reaviso para) e resolvido (a condição acabou). Dispensar tira do sininho; se a condição continua, o alerta fica vivo e calado.",
  "Reaviso: enquanto o alerta está aberto, o cockpit avisa de novo (padrão: aviso a cada 24 h, crítico a cada 4 h). Não há escalada: o reaviso usa os mesmos canais de quando o alerta abriu, nunca passa para outro canal.",
  "Canais: o sininho existe sempre. Telegram e e-mail são cadastrados aqui, nascem desligados, guardam só a referência do segredo no cofre e só entram em uso depois do teste e de você ligar. Enviada quer dizer que o provedor aceitou a mensagem; não prova que alguém leu.",
  "Quem manda para fora é o passo de entrega (`python -m server.notify --deliver`), separado do relógio. Enquanto o relógio (tick) e a entrega não estiverem ligados, os alertas externos ficam pendentes.",
  "Só o hil, com a senha do cockpit ativa, dá Ciente, dispensa, cria ou muda canais, regras e configuração. A leitura é aberta. O link das mensagens só abre esta tela.",
];

export const NOT_IMPLEMENTED_FALLBACK = {
  "cofre.acesso_incomum": "acesso incomum ao cofre: não há definição de \"incomum\" nem fonte de auditoria do broker",
  "cota.agente (openrouter, coletor)": "cota OpenRouter por conta: o detector está pronto, mas nenhum coletor grava as requisições e o cadastro de contas começa vazio",
};

/** Rótulos em português dos tipos de alerta e dos detectores conhecidos. O título da API vence; tipo novo cai em `humanizeId`. */
export const KIND_LABEL = {
  "rotina.falhou": "Rotina falhou", "rotina.pausada": "Rotina pausada por falhas", "rotina.aviso": "Rotina: só avisar",
  "relogio.parado": "Relógio parado", "disco.enchendo": "Disco enchendo", "git.main_a_frente_de_prod": "Main à frente de prod",
  "deploy.sem_backup": "Deploy sem backup recente", "cofre.acesso_incomum": "Acesso incomum ao cofre", "cota.agente": "Cota de agente",
};
export const DETECTOR_LABEL = { "rotina.aviso": "Rotina: só avisar", disco: "Disco", "git.main": "Git: main contra prod", "deploy.backup": "Deploy sem backup" };

/** Id técnico -> texto legível e curto (nunca o id cru comprido quebrando a linha). */
export function humanizeId(id) {
  const t = String(id ?? "").replace(/[._-]+/g, " ").trim();
  if (!t) return "tipo desconhecido";
  const short = t.length > 48 ? `${t.slice(0, 47)}…` : t;
  return short.charAt(0).toUpperCase() + short.slice(1);
}
export const kindLabel = (k, kinds) => {
  const t = kinds && kinds[k] && kinds[k].title;
  return (typeof t === "string" && t.trim()) || KIND_LABEL[k] || humanizeId(k);
};
export const detectorLabel = (name) => DETECTOR_LABEL[name] || KIND_LABEL[name] || humanizeId(name);

// ---------------------------------------------------------------- estados e textos

export const severityWord = (s) => SEVERITY_WORD[s] || String(s || "?");
export const severityTone = (s) => (s === "critico" ? "fail" : s === "aviso" ? "warn" : null);
export const deliveryWord = (s) => DELIVERY_WORD[s] || String(s || "?");
export const deliveryTone = (s) => (s === "falhou" ? "fail" : s === "pendente" ? "warn" : null);

/** Estado em palavras. Dispensado é à parte (some do sininho), vale mais que o estado. -> { words, tone } */
export function alertState(a) {
  if (a && a.dismissed_at) return { words: "dispensado", tone: null };
  const s = a && a.state;
  return { words: STATE_WORD[s] || String(s || "?"), tone: s === "aberto" ? severityTone(a.severity) || "warn" : null };
}

export const STATE_FILTERS = [["vivos", "abertos e reconhecidos"], ["aberto", "só abertos"], ["reconhecido", "só reconhecidos"], ["resolvido", "resolvidos"], ["dispensado", "dispensados"], ["todos", "todos"]];

/** Filtros no cliente (a tela carrega uma vez com include_dismissed e filtra sem refetch). */
export function filterAlerts(alerts, { state = "vivos", severity = "" } = {}) {
  return (alerts || []).filter((a) => {
    if (severity && a.severity !== severity) return false;
    if (state === "todos") return true;
    if (state === "dispensado") return !!a.dismissed_at;
    if (a.dismissed_at) return false;
    if (state === "vivos") return a.state === "aberto" || a.state === "reconhecido";
    return a.state === state;
  });
}

/** Contagem de vivos a partir de `live_counts` ("aberto:aviso": n). -> { aberto, reconhecido, total, critico } */
export function liveSummary(counts) {
  const out = { aberto: 0, reconhecido: 0, total: 0, critico: 0 };
  for (const [k, v] of Object.entries(counts || {})) {
    const [st, sev] = k.split(":");
    const n = Number(v) || 0;
    if (st === "aberto" || st === "reconhecido") { out[st] += n; out.total += n; if (sev === "critico") out.critico += n; }
  }
  return out;
}

export const canAck = (a) => !!a && !a.dismissed_at && a.state === "aberto";
export const canDismiss = (a) => !!a && !a.dismissed_at;

/** Origem do alerta em uma linha: rotina, projeto, agente, detector. */
export function originText(a, routineNames) {
  const bits = [];
  if (a.routine_id != null) bits.push(`rotina ${(routineNames && routineNames.get(a.routine_id)) || a.routine_id}`);
  if (a.project) bits.push(`projeto ${a.project}`);
  if (a.agent) bits.push(`agente ${a.agent}`);
  if (a.job_id != null) bits.push(`job ${a.job_id}`);
  if (a.source) bits.push(`detector ${a.source}`);
  return bits.join(" · ") || "sem origem";
}

export function remindersText(a) {
  const n = Number(a && a.reminders) || 0;
  return n ? `${n} reaviso(s)` : "sem reaviso";
}

/** Entregas agrupadas por alerta, em ordem de criação. -> Map<alert_id, delivery[]> */
export function groupDeliveries(list) {
  const m = new Map();
  for (const d of [...(list || [])].sort((a, b) => a.id - b.id)) {
    if (!m.has(d.alert_id)) m.set(d.alert_id, []);
    m.get(d.alert_id).push(d);
  }
  return m;
}

/** Uma entrega em frase: "telegram-hil: enviada (aviso), 1 tentativa". `error` é categoria fixa do servidor, nunca segredo. */
export function deliveryText(d, channelName) {
  const bits = [`${channelName || `canal ${d.channel_id}`}: ${deliveryWord(d.state)}`];
  bits.push(d.round > 1 ? `reaviso ${d.round - 1}` : "primeiro aviso");
  bits.push(`${d.attempts || 0} tentativa(s)`);
  if (d.state === "enviada" && d.sent_at) bits.push(`aceita pelo provedor ${agoText(d.sent_at)}`);
  if (d.state === "falhou" && d.next_attempt_at) bits.push(`nova tentativa ${agoText(d.next_attempt_at)}`);
  if (d.error) bits.push(`erro: ${d.error}`);
  if (d.reason) bits.push(d.reason);
  return bits.join(" · ");
}

/** Entregas pendentes há mais de STUCK_MIN min: sinal de que o passo de entrega (ou o relógio) não está ligado. */
export function stuckDeliveries(deliveries, now = Date.now()) {
  return (deliveries || []).filter((d) => d.state === "pendente" && !d.next_attempt_at && (() => { const t = parseTs(d.created_at); return t !== null && now - t > STUCK_MIN * 60_000; })());
}

/** Aviso sobre o relógio a partir de `clock` de GET /alerts. -> { kind: "none"|"stalled"|"ok", text } */
export function clockNote(clock, now = Date.now()) {
  if (!clock || clock.last_tick_at == null) return { kind: "none", text: "O relógio (tick) ainda não bateu nenhuma vez: sem ele os detectores não rodam e nenhum alerta nasce. Quem liga é o Hil." };
  if (clock.stalled) return { kind: "stalled", text: `O relógio parou: o último tick foi ${agoText(clock.last_tick_at, now)} (prazo de ${clock.stall_after_min} min). Sem ele os detectores não rodam.` };
  return { kind: "ok", text: `Relógio em dia: último tick ${agoText(clock.last_tick_at, now)}.` };
}

// ---------------------------------------------------------------- acesso e erros

/** Aviso de bloqueio de escrita; null quando liberado. */
export function accessNotice(reason) {
  if (!reason) return null;
  if (reason === "nao-dono") return { title: "Só o hil mexe nos alertas", text: "Esta conta não é o dono do cockpit. O que está na tela é só leitura." };
  const why = reason === "stub" ? "O cockpit está em modo stub (sem senha): ele não vale como autenticação para alterar alertas." : "Você não está com sessão aberta.";
  return { title: "Reative a senha do cockpit para alterar", text: `${why} Rode \`${PASSWORD_CMD}\` no terminal, entre com o usuário hil e volte aqui. Tudo continua visível; só Ciente, dispensar, canais, regras e configuração ficam desligados.` };
}

/** Aviso de sessão para 401/403 tardios; null para os demais erros. */
export function sessionNoticeFor(mapped) {
  if (mapped.kind === "auth") return accessNotice("sem-sessao");
  if (mapped.kind === "forbidden") return { title: "O servidor recusou a alteração", text: `${mapped.text}. Se o cockpit estiver em modo stub ou sem sessão, rode \`${PASSWORD_CMD}\` no terminal, entre como hil e tente de novo.` };
  return null;
}

/**
 * Erro da API -> { kind, fields, text }. O servidor chama o campo do canal de "config.chat_id"; a tela usa o nome curto ("chat_id").
 * Campos que não existem em `known` vão para o texto geral (nada se perde). `known` = null aceita todos.
 */
export function mapAlertError(err, known = null) {
  const m = mapRoutineError(err, null);
  const fields = {};
  const extra = [];
  for (const [f, msg] of Object.entries(m.fields)) {
    const short = f.replace(/^config\./, "");
    if (!known || known.includes(short)) fields[short] = msg; else extra.push(`${f}: ${msg}`);
  }
  const text = [m.text, ...extra].filter(Boolean).join("; ");
  return { kind: Object.keys(fields).length ? "fields" : m.kind === "fields" ? "general" : m.kind, fields, text };
}

// ---------------------------------------------------------------- canais (formulário)

export const NAME_RE = /^[a-z0-9][a-z0-9_-]{1,39}$/;
export const SECRET_REF_RE = /^z-(?:vault|file):\/\/[a-z0-9][a-z0-9-]{0,62}\/(dev|homol|prod)\/[A-Z][A-Z0-9_]{0,127}$/;
const CHAT_RE = /^(-?[0-9]{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31})$/;
const EMAIL_RE = /^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,63}$/;
const HOST_RE = /^(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9-]{0,62})(\.[A-Za-z0-9]([A-Za-z0-9-]{0,62}))*$/;
const USER_RE = /^[A-Za-z0-9._%+@-]{1,254}$/;
// Mesma lista do servidor (_TOKENISH): token do Telegram, chave PEM, tokens do Slack e chaves sk-.
const TOKENISH = [/\d{5,}:[A-Za-z0-9_-]{20,}/, /bot\d{5,}:/i, /-----BEGIN/, /xox[abp]-/i, /sk-[a-z0-9]{16,}/i];
export const looksLikeSecret = (s) => typeof s === "string" && TOKENISH.some((re) => re.test(s));

export const CHANNEL_FIELDS = { telegram: ["chat_id"], email: ["para", "de", "smtp_host", "smtp_porta", "smtp_usuario", "tls"] };
export const CHANNEL_KNOWN = ["name", "secret_ref", "kind", "enabled", "chat_id", "para", "de", "smtp_host", "smtp_porta", "smtp_usuario", "tls"];
export const SECRET_REF_EXAMPLE = "z-vault://z-cockpit/prod/TELEGRAM_BOT_TOKEN";

export function formFromChannel(ch, kind = "telegram") {
  const cfg = (ch && ch.config) || {};
  const k = ch ? ch.kind : kind;
  return { kind: k, name: ch ? ch.name : "", secret_ref: ch && ch.secret_ref ? ch.secret_ref : "", chat_id: cfg.chat_id || "", para: cfg.para || "", de: cfg.de || "", smtp_host: cfg.smtp_host || "",
    smtp_porta: cfg.smtp_porta != null ? String(cfg.smtp_porta) : (k === "email" ? "465" : ""), smtp_usuario: cfg.smtp_usuario || "", tls: cfg.tls || "ssl" };
}

/** Espelha o servidor (ChannelIn + TelegramConfig/EmailConfig). -> { ok, errors: { campo: msg } } */
export function validateChannelForm(v, { names = [], selfName = null } = {}) {
  const e = {};
  const name = String(v.name || "").trim();
  if (!NAME_RE.test(name)) e.name = "2 a 40 caracteres: minúsculas, dígitos, - e _";
  else if (name !== selfName && names.includes(name)) e.name = "já existe um canal com esse nome";
  const ref = String(v.secret_ref || "").trim();
  if (looksLikeSecret(ref)) e.secret_ref = "isto parece um segredo. Aqui vai só a referência (z-vault:// ou z-file://<ns>/<env>/<CHAVE>); o valor fica no cofre ou no arquivo do servidor.";
  else if (!SECRET_REF_RE.test(ref)) e.secret_ref = `referência: z-vault:// ou z-file://<ns>/<env>/<CHAVE> (env dev, homol ou prod), ex.: ${SECRET_REF_EXAMPLE}`;
  if (v.kind === "telegram") {
    const c = String(v.chat_id || "").trim();
    if (!CHAT_RE.test(c)) e.chat_id = "número (pode ser negativo) ou @canal";
  } else if (v.kind === "email") {
    if (!EMAIL_RE.test(String(v.para || "").trim())) e.para = "endereço de e-mail inválido";
    if (!EMAIL_RE.test(String(v.de || "").trim())) e.de = "endereço de e-mail inválido";
    if (!HOST_RE.test(String(v.smtp_host || "").trim())) e.smtp_host = "host SMTP inválido";
    const p = Number(String(v.smtp_porta).trim());
    if (!/^\d{1,5}$/.test(String(v.smtp_porta).trim()) || p < 1 || p > 65535) e.smtp_porta = "porta de 1 a 65535";
    const u = String(v.smtp_usuario || "").trim();
    if (looksLikeSecret(u)) e.smtp_usuario = "isto parece um segredo; a senha vai no cofre, nunca aqui";
    else if (!USER_RE.test(u)) e.smtp_usuario = "usuário SMTP inválido (sem espaço; a senha vai no cofre, nunca aqui)";
    if (!["ssl", "starttls"].includes(v.tls)) e.tls = "escolha ssl ou starttls";
  } else e.kind = "escolha telegram ou e-mail";
  for (const k of ["chat_id", "para", "de", "smtp_host", "smtp_usuario"]) if (!e[k] && looksLikeSecret(String(v[k] || ""))) e[k] = "parece um segredo: não vai aqui";
  return { ok: Object.keys(e).length === 0, errors: e };
}

export function channelConfig(v) {
  if (v.kind === "telegram") return { chat_id: String(v.chat_id).trim() };
  return { para: String(v.para).trim(), de: String(v.de).trim(), smtp_host: String(v.smtp_host).trim(), smtp_porta: Number(String(v.smtp_porta).trim()), smtp_usuario: String(v.smtp_usuario).trim(), tls: v.tls };
}

/** POST: nunca leva `enabled` (o canal nasce desligado; o servidor recusa o campo). */
export const channelCreateBody = (v) => ({ kind: v.kind, name: String(v.name).trim(), config: channelConfig(v), secret_ref: String(v.secret_ref).trim() });

/** PATCH só com o que mudou; null = nada a enviar. `config` vai inteiro quando qualquer campo dele mudou. */
export function channelPatchBody(orig, v) {
  const body = {};
  if (String(v.name).trim() !== orig.name) body.name = String(v.name).trim();
  if (String(v.secret_ref).trim() !== (orig.secret_ref || "")) body.secret_ref = String(v.secret_ref).trim();
  const cfg = channelConfig(v);
  const old = orig.config || {};
  if (Object.keys(cfg).some((k) => cfg[k] !== old[k])) body.config = cfg;
  return Object.keys(body).length ? body : null;
}

/** O que falta para ligar um canal externo, em frases. Vazio = pode ligar (depois do teste). */
export function enableHints(ch, deliveries = []) {
  if (!ch || ch.kind === "sininho" || ch.enabled) return [];
  const out = ["Nasceu desligado. Guarde o segredo no cofre ou no arquivo do servidor, com a chave da referência (o cockpit só guarda a referência), clique em Testar e confira se chegou, e só então ligue."];
  if (!ch.secret_ref) out.push("Sem referência do segredo: edite e informe.");
  const mine = (deliveries || []).filter((d) => d.channel_id === ch.id);
  if (!mine.length) out.push("Nenhum teste ainda. O teste só enfileira a mensagem; quem envia é o passo de entrega, que o Hil precisa ligar.");
  else if (mine[0].state === "falhou") out.push(`O último teste falhou${mine[0].error ? ` (${mine[0].error})` : ""}. Confira a referência e o cofre.`);
  else if (mine[0].state === "enviada") out.push("O último teste foi aceito pelo provedor: confira no destino e ligue.");
  return out;
}

/** Linhas de configuração do canal para exibir (só campos que a API devolve; nunca valor de segredo). */
export function configLines(ch) {
  const c = (ch && ch.config) || {};
  if (ch && ch.kind === "telegram") return [`chat: ${c.chat_id ?? "?"}`];
  if (ch && ch.kind === "email") return [`para: ${c.para ?? "?"}`, `de: ${c.de ?? "?"}`, `SMTP: ${c.smtp_host ?? "?"}:${c.smtp_porta ?? "?"} (${c.tls ?? "?"}), usuário ${c.smtp_usuario ?? "?"}`];
  return [];
}

// ---------------------------------------------------------------- configuração: reaviso

export const hoursState = (h) => ({ never: h === null, n: h === null || h === undefined ? "" : String(h) });
function parseHours(st, label) {
  if (st.never) return { value: null };
  const s = String(st.n).trim();
  if (!/^\d{1,3}$/.test(s) || Number(s) < 1 || Number(s) > 168) return { error: `${label}: horas de 1 a 168, ou marque "nunca"` };
  return { value: Number(s) };
}

export const reavisoFromSettings = (s) => ({ aviso: hoursState(s.aviso), critico: hoursState(s.critico), por_tipo: Object.entries(s.por_tipo || {}).map(([kind, h]) => ({ kind, ...hoursState(h) })) });

export function validateReaviso(v, kinds = []) {
  const e = {};
  const body = { por_tipo: {} };
  for (const k of ["aviso", "critico"]) { const r = parseHours(v[k], `reaviso do ${severityWord(k)}`); if (r.error) e[`reaviso.${k}`] = r.error; else body[k] = r.value; }
  const seen = new Set();
  v.por_tipo.forEach((row, i) => {
    const key = `reaviso.por_tipo.${i}`;
    if (!row.kind || (kinds.length && !kinds.includes(row.kind))) e[key] = "escolha um tipo da lista";
    else if (seen.has(row.kind)) e[key] = "tipo repetido";
    else { seen.add(row.kind); const r = parseHours(row, "reaviso do tipo"); if (r.error) e[key] = r.error; else body.por_tipo[row.kind] = r.value; }
  });
  if (v.por_tipo.length > 50) e["reaviso.por_tipo"] = "no máximo 50 tipos";
  return { ok: Object.keys(e).length === 0, errors: e, body: { reaviso: body } };
}

// ---------------------------------------------------------------- configuração: silêncio noturno

export const noturnoFromSettings = (s) => ({ ligado: !!s.ligado, inicio: s.inicio, fim: s.fim, fuso: s.fuso, canais: [...(s.canais || [])] });
const HHMM = /^([01][0-9]|2[0-3]):[0-5][0-9]$/;

export function validateNoturno(v) {
  const e = {};
  const p = "silencio_noturno";
  if (!HHMM.test(String(v.inicio).trim())) e[`${p}.inicio`] = "horário no formato HH:MM";
  if (!HHMM.test(String(v.fim).trim())) e[`${p}.fim`] = "horário no formato HH:MM";
  if (!e[`${p}.inicio`] && !e[`${p}.fim`] && v.inicio.trim() === v.fim.trim()) e[`${p}.fim`] = "início e fim iguais";
  const tz = String(v.fuso).trim();
  if (!tz || tz.length > 64 || !validTimezone(tz)) e[`${p}.fuso`] = "fuso inválido (ex.: America/Sao_Paulo)";
  if (!v.canais.length) e[`${p}.canais`] = "escolha ao menos um canal (telegram ou e-mail)";
  return { ok: Object.keys(e).length === 0, errors: e, body: { silencio_noturno: { ligado: !!v.ligado, inicio: String(v.inicio).trim(), fim: String(v.fim).trim(), fuso: tz, canais: ["telegram", "email"].filter((c) => v.canais.includes(c)) } } };
}

export function validTimezone(tz) {
  try { new Intl.DateTimeFormat("en-US", { timeZone: tz }); return true; } catch (_) { return false; }
}

// ---------------------------------------------------------------- configuração: silêncios (máximo 24 h)

/** Itens existentes mantêm `ate`; novos têm `horas`. */
export const silenciosFromSettings = (s) => (s.itens || []).map((it) => ({ tipo: it.tipo ?? null, rotina_id: it.rotina_id ?? null, ate: it.ate, horas: "" }));
export const emptySilencio = () => ({ tipo: "", rotina_id: null, ate: null, horas: "" });

export function silenceUntil(horas, now = Date.now()) {
  // 24 h exatos estourariam o limite do servidor por causa de relógio e latência: tira 1 minuto.
  const ms = Number(horas) * 3_600_000 - (Number(horas) >= SILENCE_MAX_H ? 60_000 : 0);
  return new Date(now + ms).toISOString().replace(/\.\d{3}Z$/, "Z");
}

export function silenceLeft(item, now = Date.now()) {
  const t = parseTs(item.ate);
  if (t === null) return "sem horário";
  const min = Math.max(0, Math.round((t - now) / 60000));
  return min >= 60 ? `faltam ${Math.floor(min / 60)} h ${min % 60} min` : `faltam ${min} min`;
}

export function validateSilencios(items, { kinds = [], routineIds = [], now = Date.now() } = {}) {
  const e = {};
  const out = [];
  if (items.length > 50) e["silencios.itens"] = "no máximo 50 silêncios";
  items.forEach((it, i) => {
    const key = `silencios.itens.${i}`;
    const byKind = !!it.tipo;
    const byRoutine = it.rotina_id !== null && it.rotina_id !== undefined && it.rotina_id !== "";
    if (byKind === byRoutine) { e[`${key}.alvo`] = "informe tipo OU rotina"; return; }
    if (byKind && kinds.length && !kinds.includes(it.tipo)) { e[`${key}.tipo`] = "tipo de alerta desconhecido"; return; }
    if (byRoutine && !routineIds.includes(Number(it.rotina_id))) { e[`${key}.rotina_id`] = "rotina não existe"; return; }
    let ate = it.ate;
    if (!ate) {
      const hrs = String(it.horas).trim();
      const n = Number(hrs);
      if (!/^\d{1,2}(\.\d)?$/.test(hrs) || !(n > 0) || n > SILENCE_MAX_H) { e[`${key}.ate`] = `duração de até ${SILENCE_MAX_H} h (limite de segurança)`; return; }
      ate = silenceUntil(n, now);
    }
    out.push(byKind ? { tipo: it.tipo, ate } : { rotina_id: Number(it.rotina_id), ate });
  });
  return { ok: Object.keys(e).length === 0, errors: e, body: { silencios: { itens: out } } };
}

// ---------------------------------------------------------------- configuração: cota, tarefas, prazos, resumo

export const windowsFromSettings = (s) => ({ padrao: [...(s.padrao || [])], por_provedor: Object.entries(s.por_provedor || {}).map(([provedor, j]) => ({ provedor, janelas: [...j] })) });
const PROVIDER_RE = /^[a-z0-9][a-z0-9_-]{0,31}$/;

export function validateWindows(v) {
  const e = {};
  const order = WINDOWS.map(([k]) => k);
  const por = {};
  const seen = new Set();
  v.por_provedor.forEach((row, i) => {
    const key = `quota_alert_windows.por_provedor.${i}`;
    const p = String(row.provedor).trim();
    if (!PROVIDER_RE.test(p)) e[key] = "provedor: minúsculas, dígitos, - e _ (até 32)";
    else if (seen.has(p)) e[key] = "provedor repetido";
    else { seen.add(p); por[p] = order.filter((w) => row.janelas.includes(w)); }
  });
  return { ok: Object.keys(e).length === 0, errors: e, body: { quota_alert_windows: { padrao: order.filter((w) => v.padrao.includes(w)), por_provedor: por } } };
}

/** Grupos só de inteiros (limites espelham o servidor). */
export const INT_GROUPS = {
  tarefas: { title: "Tarefa em danger (N dos detectores)", note: "Prazos em dias para uma tarefa virar alerta.", fields: [["alta_sem_responsavel_dias", "Prioridade alta sem responsável (dias)", 1, 365], ["em_andamento_parada_dias", "Em andamento parada (dias)", 1, 365], ["bloqueada_parada_dias", "Bloqueada parada (dias)", 1, 365]] },
  prazos: { title: "Prazos dos detectores", note: "Quando job esperando aprovação, relógio parado e login em série viram alerta.", fields: [["aprovacao_horas", "Job esperando aprovação (horas)", 1, 168], ["relogio_parado_min", "Relógio parado (minutos)", 2, 1440], ["login_falhas", "Falhas de login em série", 3, 10000], ["login_janela_min", "Janela dos logins (minutos)", 1, 1440]] },
};

export const intsFromSettings = (key, s) => Object.fromEntries(INT_GROUPS[key].fields.map(([f]) => [f, String((s || {})[f] ?? "")]));

export function validateInts(key, v) {
  const g = INT_GROUPS[key];
  const e = {};
  const body = {};
  for (const [f, label, min, max] of g.fields) {
    const s = String(v[f] ?? "").trim();
    if (!/^\d{1,6}$/.test(s) || Number(s) < min || Number(s) > max) e[`${key}.${f}`] = `${label}: inteiro de ${min} a ${max}`;
    else body[f] = Number(s);
  }
  return { ok: Object.keys(e).length === 0, errors: e, body: { [key]: body } };
}

export const resumoBody = (canais) => ({ resumo_diario: { canais: ["sininho", "telegram", "email"].filter((c) => canais.includes(c)) } });

// ---------------------------------------------------------------- regras de aviso (notify_rules)

export const ruleFromRule = (r) => ({ name: r ? r.name || "" : "", severity: r ? r.severity || "" : "", kind: r ? r.kind || "" : "", routine_id: r && r.routine_id != null ? String(r.routine_id) : "", agent: r ? r.agent || "" : "",
  project: r ? r.project || "" : "", channels: r && Array.isArray(r.channels) ? [...r.channels] : [], enabled: r ? !!r.enabled : true });

/** Tipos aceitos em `kind`: exato do catálogo ou prefixo `x.*` de algum tipo. */
export function kindOptions(kinds) {
  const exact = Object.keys(kinds || {}).sort();
  const prefixes = [...new Set(exact.filter((k) => k.includes(".")).map((k) => `${k.split(".")[0]}.*`))];
  return { exact, prefixes };
}

export function validateRuleForm(v, { kinds = [], prefixes = [], channelIds = [], routineIds = [], agents = EXEC_AGENTS } = {}) {
  const e = {};
  if (String(v.name).length > 80) e.name = "até 80 caracteres";
  if (v.severity && !SEVERITIES.includes(v.severity)) e.severity = "info, aviso ou crítico";
  if (v.kind && !kinds.includes(v.kind) && !prefixes.includes(v.kind)) e.kind = "tipo fora do catálogo (exato ou prefixo terminado em .*)";
  if (v.routine_id !== "" && !routineIds.includes(Number(v.routine_id))) e.routine_id = "rotina não existe";
  if (v.agent && !agents.includes(v.agent)) e.agent = `agente fora da lista (${agents.join(", ")})`;
  if (v.project && !/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(v.project.trim())) e.project = "slug de projeto inválido";
  if (v.channels.length > 10) e.channels = "no máximo 10 canais";
  else if (v.channels.some((c) => !channelIds.includes(c))) e.channels = "canal não existe";
  return { ok: Object.keys(e).length === 0, errors: e };
}

/** Corpo completo (POST). `null` = "qualquer"; `channels: []` = só histórico (escolha explícita). */
export const ruleBody = (v) => ({ name: String(v.name).trim(), severity: v.severity || null, kind: v.kind || null, routine_id: v.routine_id === "" ? null : Number(v.routine_id), agent: v.agent || null,
  project: v.project.trim() || null, channels: [...v.channels].sort((a, b) => a - b), enabled: !!v.enabled });

/** PATCH só com o que mudou (campo "qualquer" vira null explícito). null = nada a enviar. */
export function rulePatchBody(orig, v) {
  const cur = ruleBody(ruleFromRule(orig));
  const nxt = ruleBody(v);
  const body = {};
  for (const k of Object.keys(nxt)) if (JSON.stringify(nxt[k]) !== JSON.stringify(cur[k])) body[k] = nxt[k];
  return Object.keys(body).length ? body : null;
}

/** "Quando casa" e "para onde vai" de uma regra, em português. */
export function ruleSummary(r, channelNames, routineNames) {
  const when = [r.severity ? `severidade ${severityWord(r.severity)}` : null, r.kind ? `tipo ${r.kind}` : null,
    r.routine_id != null ? `rotina ${(routineNames && routineNames.get(r.routine_id)) || r.routine_id}` : null, r.agent ? `agente ${r.agent}` : null, r.project ? `projeto ${r.project}` : null].filter(Boolean);
  const chans = Array.isArray(r.channels) ? r.channels.map((c) => (channelNames && channelNames.get(c)) || `canal ${c}`) : null;
  return { when: when.length ? when.join(" · ") : "qualquer alerta", to: chans === null ? "canais ilegíveis" : chans.length ? chans.join(", ") : "nenhum (só histórico)", specificity: when.length };
}

// ---------------------------------------------------------------- catálogo

/** Detector por tipo de alerta: Map<kind, detector>. */
export function detectorByKind(detectors) {
  const m = new Map();
  for (const d of detectors || []) for (const k of d.kinds || []) m.set(k, d);
  return m;
}

export const modeWord = (m) => (m === "evento" ? "por evento" : m === "estado" ? "por estado (resolve quando a condição acaba)" : String(m || "?"));
export const whereWord = (w) => (w || []).map((x) => (x === "tick" ? "relógio (tick)" : x === "entrega" ? "passo de entrega" : x)).join(" e ");

export function notImplementedList(catalog) {
  const src = catalog && catalog.not_implemented && typeof catalog.not_implemented === "object" ? catalog.not_implemented : NOT_IMPLEMENTED_FALLBACK;
  return Object.entries(src).map(([name, reason]) => ({ name, reason: String(reason) }));
}

// ---------------------------------------------------------------- chamadas (cliente injetável)

async function call(deps, path, method, body) {
  try { return { ok: true, data: await deps.api(path, { method, ...(body === undefined ? {} : { body }), redirectOn401: false }) }; } catch (err) { return { ok: false, ...mapAlertError(err, deps.known || null) }; }
}
const id = encodeURIComponent;
export const ackAlert = (aid, deps) => call(deps, `alerts/${id(aid)}/ack`, "POST");
export const dismissAlert = (aid, deps) => call(deps, `alerts/${id(aid)}/dismiss`, "POST");
export const taskForAlert = (aid, deps) => call(deps, `alerts/${id(aid)}/task`, "POST");
export const createChannel = (body, deps) => call(deps, "alert-channels", "POST", body);
export const patchChannel = (cid, body, deps) => call(deps, `alert-channels/${id(cid)}`, "PATCH", body);
export const testChannel = (cid, deps) => call(deps, `alert-channels/${id(cid)}/test`, "POST");
export const saveSettings = (body, deps) => call(deps, "alerts/settings", "PUT", body);
export const createRule = (body, deps) => call(deps, "notify-rules", "POST", body);
export const patchRule = (rid, body, deps) => call(deps, `notify-rules/${id(rid)}`, "PATCH", body);
export async function deleteRule(rid, deps) {
  const r = await call(deps, `notify-rules/${id(rid)}`, "DELETE");
  if (!r.ok && r.kind === "general" && /não encontrad/.test(r.text)) return { ok: true, data: null, already: true };
  return r;
}

/** Parâmetro `alerta` do link das mensagens (#/notificacoes?alerta=12). Só inteiro; qualquer outra coisa é ignorada. */
export function alertParam(hash) {
  const q = String(hash || "").split("?")[1] || "";
  const m = /(?:^|&)alerta=(\d{1,9})(?:&|$)/.exec(q);
  return m ? Number(m[1]) : null;
}
