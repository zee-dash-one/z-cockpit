// Tela "Rotinas" (plano 09, fase 3): lógica pura (textos, estados, validação local, corpos de requisição, erros e chamadas).
// Contrato: server/api_routines.py. GET é aberto; POST/PATCH/PUT/DELETE só do `hil` com sessão LOCAL (401/403 caso contrário).
// Regras:
// - vocabulário FECHADO: ações, tipos de regra e parâmetros vêm do catálogo da API (`routines/catalog`, JSON Schema do servidor);
//   sem catálogo vale a cópia mínima abaixo (CATALOG_FALLBACK) e a tela avisa;
// - "sem limite / livre" é escolha explícita e vai como `null`, nunca como omissão;
// - toda validação local espelha o servidor; o servidor valida de novo e o 422 por campo aparece na tela;
// - texto vindo da API é sempre texto (a camada de DOM usa h()).
import { agoText, dateTimeText, parseTs, ageText } from "./format.js";
import { errorMessage } from "./errors.js";
import { writeAccess as grantWriteAccess, PASSWORD_CMD } from "./run-grant-view.js";

export { PASSWORD_CMD };
export const INTERVAL_MAX = 10080;
export const NAME_RE = /^[a-z0-9][a-z0-9_-]{1,59}$/;
export const TZ_DEFAULT = "America/Sao_Paulo";
export const OWNERS_FALLBACK = [];   // the owners come from routines/catalog (the server builds them from the agent registry); none invented here
export const TRIGGER_KINDS = [
  { value: "cron", label: "Horário (cron)", enabled: true },
  { value: "intervalo", label: "A cada N minutos", enabled: true },
  { value: "evento", label: "Quando um evento acontece", enabled: true },
];
export const PAGE_SIZE = 25;
export const EVENT_TRIGGERS = { tarefa_aprovada: "uma tarefa é aprovada", execucao_terminou: "uma execução de agente termina", alerta_aberto: "um alerta abre" };

/** Cópia mínima do vocabulário, só para a tela não ficar muda se o catálogo falhar. A verdade é `routines/catalog`. */
export const CATALOG_FALLBACK = {
  actions: { despachar_tarefas: { implemented: true, description: "pega tarefas prontas e cria jobs de despacho pela permissão de cada agente", params_schema: { properties: { max_jobs: { type: "integer", minimum: 1, maximum: 50, default: 5 } }, type: "object" } } },
  rules: {}, owners: OWNERS_FALLBACK, event_kinds: [],
};

/** Texto do guia curto "como funciona". */
export const GUIDE = [
  "Uma rotina é um agendamento: \"a cada manhã às 07h, faça isto\". Ela nunca executa nada sozinha: quando vence, cria um job pelo mesmo caminho de sempre (permissão do agente, aprovação, runner).",
  "Quem faz a rotina vencer é o relógio (`tick`), um timer de 1 minuto no servidor. Se ele estiver desligado, nenhuma rotina dispara, mesmo ativa.",
  "Cada vez que a rotina vence é um disparo. Antes de criar o job, o portão confere as regras de execução (janela, uma por vez, limite por dia, aprovação...) e decide: liberar, pedir aprovação, pular ou só avisar, sempre com o motivo.",
  "Se o job falhar por motivo passageiro, o servidor tenta de novo (esperas de 1, 5 e 30 min, no máximo 3 novas tentativas). Falha permanente não repete; muitas falhas seguidas pausam a rotina e só o hil retoma.",
  "A linha do tempo da pipe mostra cada passo: vencida, portão, job, execução, resultado. Os eventos só se acrescentam; ninguém edita nem apaga.",
  "Só o hil, com a senha do cockpit ativa, cria, edita, pausa, retoma ou apaga rotinas e regras. A leitura é aberta.",
];

// ---------------------------------------------------------------- vocabulário em português

export const RUN_STATE_WORD = { pendente: "na fila", processando: "processando", aguardando: "esperando o job", concluido: "concluído", falhou: "falhou", cancelado: "cancelado", pulado: "pulado", so_aviso: "só avisou" };
export const DECISION_WORD = { passou: "portão liberou", fila: "pediu aprovação", pulou: "portão pulou", so_avisar: "só avisar" };
export const FAILURE_WORD = { transitoria: "falha passageira", cota: "cota esgotada", permanente: "falha permanente", timeout: "sem batimento (timeout)" };
export const SEVERITY_WORD = { info: "info", aviso: "aviso", critico: "crítico" };
const SEVERITY_TONE = { aviso: "warn", critico: "fail" };
const RUN_TONE = { falhou: "fail", pulado: "warn", pendente: "active", processando: "active", aguardando: "active" };
const RUN_KIND = { concluido: "ok", falhou: "fail", pulado: "warn", so_aviso: "warn", cancelado: "na" };

export const EVENT_WORD = {
  "routine.created": "rotina criada", "routine.updated": "rotina editada", "routine.paused": "rotina pausada", "routine.resumed": "rotina retomada",
  "routine.deleted": "rotina apagada", "routine.due": "vencida", "routine.manual_requested": "disparo manual solicitado", "routine.notice": "aviso da rotina", "rule.set": "regra definida", "rule.deleted": "regra removida",
  "settings.updated": "padrões alterados", "gate.passed": "portão liberou", "gate.queued": "portão: espera aprovação", "gate.skipped": "portão pulou",
  "job.created": "job criado", "run.started": "execução começou", "run.succeeded": "deu certo", "run.failed": "falhou", "run.timeout": "sem batimento",
  "run.retry_scheduled": "nova tentativa marcada", "run.cancelled": "cancelado", "dispatch.agent_paused": "agente pausado no despacho", "tick.slow": "relógio lento",
};
const STAGE_OF = (kind) => (kind === "routine.due" ? "vencida" : kind.startsWith("gate.") ? "portão" : kind === "job.created" ? "job" : kind === "run.started" ? "execução"
  : kind.startsWith("run.") ? "resultado" : kind.startsWith("dispatch.") ? "job" : "geral");
export const STAGES = ["vencida", "portão", "job", "execução", "resultado"];
export const stageOf = STAGE_OF;
export const eventWord = (kind) => EVENT_WORD[kind] || String(kind || "evento");
export const severityTone = (s) => SEVERITY_TONE[s] || null;
export const runWord = (s) => RUN_STATE_WORD[s] || String(s || "sem estado");
export const runTone = (s) => RUN_TONE[s] || null;
export const runKind = (s) => RUN_KIND[s] || "unknown";

// ---------------------------------------------------------------- estado, gatilho, próximo disparo

/** Estado da rotina: { kind: "paused"|"off"|"on", words, tone, detail }. Pausa por falhas pede atenção. */
export function routineState(r) {
  if (!r) return { kind: "off", words: "sem dado", tone: null, detail: "" };
  if (r.paused_at) {
    const byGate = r.paused_by && r.paused_by !== "hil";
    return { kind: r.enabled ? "paused" : "off", words: !r.enabled ? "desligada" : byGate ? "pausada por falhas" : "pausada", tone: byGate ? "warn" : null,
      detail: [!r.enabled ? "Pausa mantida" : "", r.paused_reason, r.paused_by ? `por ${r.paused_by}` : "", r.paused_at ? agoText(r.paused_at) : ""].filter(Boolean).join(" · ") };
  }
  if (!r.enabled) return { kind: "off", words: "desligada", tone: null, detail: "" };
  return { kind: "on", words: "ativa", tone: null, detail: "" };
}

export function triggerText(t) {
  if (!t) return "sem gatilho";
  if (t.kind === "intervalo") { const n = Number(t.expr); return `a cada ${n === 1 ? "1 minuto" : n % 60 === 0 && n >= 60 ? `${n / 60} h` : `${t.expr} min`}`; }
  if (t.kind === "cron") return `cron ${t.expr}${t.timezone ? ` (${t.timezone})` : ""}`;
  return `quando ${EVENT_TRIGGERS[t.expr] || `o evento ${t.expr || ""}`}`.trim();
}

export function actionText(a) { return a ? a.kind + (a.implemented === false ? " (não implementada)" : "") : "sem ação"; }

/** "em 5 min" / "há 3 min" a partir de um horário. */
export function relText(value, now = Date.now()) {
  const t = parseTs(value);
  if (t === null) return "sem dado";
  return t >= now ? `em ${ageText((t - now) / 1000)}` : `há ${ageText((now - t) / 1000)}`;
}

/** Próximo disparo em texto. Pausada ou desligada não dispara. */
export function nextDueText(r, now = Date.now()) {
  const st = routineState(r);
  if (st.kind === "paused") return "não dispara (pausada)";
  if (st.kind === "off") return "não dispara (desligada)";
  if (!r.next_due_at) return "sem próximo horário";
  return `${dateTimeText(r.next_due_at)} (${relText(r.next_due_at, now)})`;
}

/** Disparo mais recente de cada rotina (a API devolve do mais novo para o mais velho). -> Map<routine_id, run> */
export function lastRunByRoutine(runs) {
  const m = new Map();
  for (const r of runs || []) if (!m.has(r.routine_id)) m.set(r.routine_id, r);
  return m;
}

/** Dia local (AAAA-MM-DD) no fuso da rotina, o mesmo critério do servidor (`local_day`). */
export function localDay(now, tz) {
  try { return new Intl.DateTimeFormat("en-CA", { timeZone: tz || TZ_DEFAULT, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(now)); } catch (_) { return new Date(now).toISOString().slice(0, 10); }
}

/** Disparos que contam no limite do dia (portão liberou ou pediu aprovação, hoje no fuso da rotina). */
export function usedToday(runs, routine, now = Date.now()) {
  const day = localDay(now, routine && routine.trigger && routine.trigger.timezone);
  return (runs || []).filter((r) => r.routine_id === routine.id && r.counted && r.local_day === day).length;
}

/** Limite do dia vigente: regra limite_dia da rotina (ligada) ou a global. -> { limit: number|null, source: "rotina"|"global"|null } (null/null = sem regra). */
export function dailyLimit(routine, globalRules) {
  const pick = (rules) => (rules || []).find((x) => x.kind === "limite_dia" && x.enabled && x.params);
  const own = pick(routine && routine.rules);
  if (own) return { limit: own.params.max ?? null, source: "rotina" };
  const g = pick(globalRules);
  return g ? { limit: g.params.max ?? null, source: "global" } : { limit: null, source: null };
}

export function usageText(used, lim) {
  const n = Number.isFinite(used) ? used : 0;
  if (lim && lim.source && lim.limit != null) return `${n} de ${lim.limit} hoje`;
  return `${n} ${n === 1 ? "disparo" : "disparos"} hoje${lim && lim.source ? " (sem limite)" : ""}`;
}

/** Dica sobre o relógio: o servidor não expõe o último tick, então inferimos. -> { kind: "none"|"idle"|"ok"|"late", text } */
export function clockHint(routines, runs, now = Date.now()) {
  const live = (routines || []).filter((r) => routineState(r).kind === "on");
  if (!(routines || []).length) return { kind: "none", text: "Ainda não há rotinas. Sem rotinas, o relógio (`tick`) não tem o que disparar." };
  const late = live.filter((r) => { const t = parseTs(r.next_due_at); return t !== null && now - t > 120_000; });
  if (late.length) return { kind: "late", text: `${late.length === 1 ? "Uma rotina está" : `${late.length} rotinas estão`} com o horário vencido há mais de 2 min sem disparar (${late.slice(0, 3).map((r) => r.name).join(", ")}). O relógio (\`tick\`) parece desligado ou parado.` };
  if (!(runs || []).length) return { kind: "idle", text: "Nenhum disparo registrado ainda. Se uma rotina já deveria ter vencido, o relógio (`tick`) pode estar desligado." };
  return { kind: "ok", text: `Último disparo ${agoText((runs[0] || {}).created_at)}.` };
}

// ---------------------------------------------------------------- acesso de escrita e erros

export const writeAccess = grantWriteAccess;

/** Aviso de bloqueio de escrita; null quando liberado. */
export function accessNotice(reason) {
  if (!reason) return null;
  if (reason === "nao-dono") return { title: "Só o hil altera rotinas", text: "Esta conta não é o dono do cockpit. O que está na tela é só leitura." };
  const why = reason === "stub" ? "O cockpit está em modo stub (sem senha): ele não vale como autenticação para alterar rotinas." : "Você não está com sessão aberta.";
  return { title: "Reative a senha do cockpit para alterar", text: `${why} Rode \`${PASSWORD_CMD}\` no terminal, entre com o usuário hil e volte aqui. Tudo continua visível; só criar, editar, pausar, retomar e apagar ficam desligados.` };
}

/** Erro de escrita -> { kind: "auth"|"forbidden"|"fields"|"general", fields: { "campo.completo": msg }, text }. 422 vem como [{field, message}] em português. */
export function mapRoutineError(err, known = null) {
  const status = err && err.status;
  if (status === 401) return { kind: "auth", fields: {}, text: "Sem sessão." };
  if (status === 403) return { kind: "forbidden", fields: {}, text: typeof (err && err.detail) === "string" ? err.detail : "O servidor recusou a alteração." };
  if ((status === 422 || status === 409) && Array.isArray(err.detail)) {
    const fields = {};
    const general = [];
    for (const d of err.detail) {
      const f = d && d.field ? String(d.field) : "";
      const msg = (d && d.message) || "valor recusado";
      if (f && f !== "(corpo)" && (!known || known.includes(f))) { if (!fields[f]) fields[f] = msg; } else general.push(f ? `${f}: ${msg}` : msg);
    }
    return { kind: Object.keys(fields).length ? "fields" : "general", fields, text: general.join("; ") };
  }
  return { kind: "general", fields: {}, text: errorMessage(err) };
}

/** 401/403 tardios (a sessão mudou depois do carregamento) viram o aviso de sessão. */
export function sessionNoticeFor(mapped) {
  if (mapped.kind === "auth") return accessNotice("sem-sessao");
  if (mapped.kind === "forbidden") return { title: "O servidor recusou a alteração", text: mapped.text };
  return null;
}

// ---------------------------------------------------------------- parâmetros por JSON Schema (ações e regras)

/** Rótulos amigáveis dos parâmetros conhecidos: [rótulo, texto da escolha "livre"]. */
const PARAM_LABEL = {
  max_jobs: ["Máximo de jobs por disparo"], agente: ["Agente"], tier: ["Peso do job"], tarefa_id: ["Tarefa (número)"], script: ["Script da allowlist"], coletor: ["Coletor"],
  inicio: ["Início (HH:MM)"], fim: ["Fim (HH:MM)"], dias: ["Dias da semana", "todos os dias"], fuso: ["Fuso horário"],
  max: ["Máximo por dia", "sem limite"], modo: ["Modo"], carga_max: ["Carga máxima (CPU)", "sem limite de carga"],
  memoria_livre_min_mb: ["Memória livre mínima (MB)", "sem mínimo"], disco_livre_min_pct: ["Disco livre mínimo (%)", "sem mínimo"], falhas: ["Falhas seguidas para pausar", "nunca pausar"],
  severidade: ["Severidade do aviso"],
};
const SEVERIDADE_WORD = { info: "info (só histórico e resumo diário)", aviso: "aviso (sininho)", critico: "crítico (sininho e Telegram)" };
/** Texto de uma opção de lista: a severidade ganha o efeito entre parênteses; `modo` troca _ por espaço; o resto vai como veio. */
export const enumLabel = (name, o) => (name === "severidade" && SEVERIDADE_WORD[o]) || (name === "modo" ? String(o).replace(/_/g, " ") : String(o));
export const DAY_LABEL = { dom: "dom", seg: "seg", ter: "ter", qua: "qua", qui: "qui", sex: "sex", sab: "sáb" };
export const paramLabel = (name) => (PARAM_LABEL[name] || [name])[0];
export const freeLabel = (name) => (PARAM_LABEL[name] || [])[1] || "livre (sem limite)";

/** JSON Schema do pydantic -> campos [{ name, kind, nullable, required, ... }]. Tipos fora disso viram `unsupported` (a tela recusa em vez de adivinhar). */
export function fieldsFromSchema(schema) {
  const props = (schema && schema.properties) || {};
  const required = new Set((schema && schema.required) || []);
  return Object.entries(props).map(([name, raw]) => {
    let node = raw;
    let nullable = false;
    if (Array.isArray(raw.anyOf)) {
      nullable = raw.anyOf.some((x) => x && x.type === "null");
      node = { ...(raw.anyOf.find((x) => x && x.type !== "null") || {}), ...(raw.default !== undefined ? { default: raw.default } : {}) };
    }
    const f = { name, nullable, required: required.has(name), hasDefault: node.default !== undefined, default: node.default, kind: "unsupported" };
    if (Array.isArray(node.enum)) Object.assign(f, { kind: "enum", options: node.enum });
    else if (node.type === "array" && node.items && Array.isArray(node.items.enum)) Object.assign(f, { kind: "multi", options: node.items.enum, minItems: node.minItems || 0, maxItems: node.maxItems || null });
    else if (node.type === "integer") Object.assign(f, { kind: "int", min: node.minimum, max: node.maximum });
    else if (node.type === "number") Object.assign(f, { kind: "number", min: node.minimum, exMin: node.exclusiveMinimum, max: node.maximum });
    else if (node.type === "string") Object.assign(f, { kind: "text", minLength: node.minLength || 0, maxLength: node.maxLength || null });
    return f;
  });
}

const hasUnsupported = (fields) => fields.some((f) => f.kind === "unsupported");
export { hasUnsupported };

/** Estado inicial de um campo: { mode: "set"|"free", value }. Campo anulável nasce em "set" (livre é escolha explícita). */
export function paramsState(fields, params) {
  const p = params || {};
  const st = {};
  for (const f of fields) {
    const given = Object.hasOwn(p, f.name) ? p[f.name] : undefined;
    const isNull = given === null;
    let value;
    if (given !== undefined && given !== null) value = f.kind === "multi" ? [...given] : f.kind === "int" || f.kind === "number" ? String(given) : given;
    else if (f.hasDefault && f.default !== null && f.default !== undefined) value = f.kind === "int" || f.kind === "number" ? String(f.default) : f.default;
    else if (f.kind === "multi") value = [];
    else if (f.kind === "enum") value = f.options[0];
    else if (f.kind === "text") value = f.name === "fuso" ? TZ_DEFAULT : "";
    else value = "";
    st[f.name] = { mode: isNull && f.nullable ? "free" : "set", value };
  }
  return st;
}

const HHMM = /^([01][0-9]|2[0-3]):[0-5][0-9]$/;

/** Validação local dos parâmetros (espelha os modelos do servidor). -> { campo: mensagem } */
export function validateParams(fields, st, kind = "") {
  const e = {};
  for (const f of fields) {
    const s = st[f.name] || { mode: "set", value: "" };
    if (f.kind === "unsupported") { e[f.name] = "Tipo de campo que esta tela não sabe editar."; continue; }
    if (f.nullable && s.mode === "free") continue;
    const free = f.nullable ? `, ou escolha "${freeLabel(f.name)}"` : "";
    const v = s.value;
    if (f.kind === "int" || f.kind === "number") {
      const t = String(v ?? "").trim();
      const num = Number(t.replace(",", "."));
      if (t === "" || !Number.isFinite(num) || (f.kind === "int" ? !/^-?\d+$/.test(t) : !/^-?\d+([.,]\d+)?$/.test(t))) e[f.name] = `Informe um ${f.kind === "int" ? "número inteiro" : "número"}${free}.`;
      else {
        const n = Number(t.replace(",", "."));
        if (f.min !== undefined && n < f.min) e[f.name] = `Mínimo ${f.min}${free}.`;
        else if (f.exMin !== undefined && n <= f.exMin) e[f.name] = `Precisa ser maior que ${f.exMin}${free}.`;
        else if (f.max !== undefined && n > f.max) e[f.name] = `Máximo ${f.max}${free}.`;
      }
    } else if (f.kind === "enum") {
      if (!f.options.includes(v)) e[f.name] = "Escolha um valor da lista.";
    } else if (f.kind === "multi") {
      const sel = (v || []).filter((x) => f.options.includes(x));
      if (sel.length < Math.max(1, f.minItems)) e[f.name] = `Marque ao menos um${free}.`;
    } else if (f.kind === "text") {
      const t = String(v ?? "").trim();
      if (t.length < Math.max(1, f.minLength)) e[f.name] = "Preencha este campo.";
      else if (f.maxLength && t.length > f.maxLength) e[f.name] = `No máximo ${f.maxLength} caracteres.`;
      else if (kind === "janela" && (f.name === "inicio" || f.name === "fim") && !HHMM.test(t)) e[f.name] = "Horário no formato HH:MM (00:00 a 23:59).";
      else if (f.name === "script" && !/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(t)) e[f.name] = "Nome de script inválido (use o nome da allowlist do servidor).";
    }
  }
  if (kind === "janela" && !e.inicio && !e.fim && String((st.inicio || {}).value).trim() === String((st.fim || {}).value).trim()) e.fim = "Início e fim iguais: a janela ficaria vazia.";
  if (kind === "recursos" && fields.length && fields.every((f) => (st[f.name] || {}).mode === "free")) e._ = "Defina pelo menos um limite (carga, memória ou disco).";
  return e;
}

/** Corpo dos parâmetros: SEMPRE todos os campos; livre = null. Assume validação limpa. */
export function paramsBody(fields, st) {
  const out = {};
  for (const f of fields) {
    const s = st[f.name] || { mode: "set", value: "" };
    if (f.nullable && s.mode === "free") { out[f.name] = null; continue; }
    if (f.kind === "int") out[f.name] = Number(String(s.value).trim());
    else if (f.kind === "number") out[f.name] = Number(String(s.value).trim().replace(",", "."));
    else if (f.kind === "multi") out[f.name] = f.options.filter((o) => (s.value || []).includes(o));
    else if (f.kind === "text") out[f.name] = String(s.value ?? "").trim();
    else out[f.name] = s.value;
  }
  return out;
}

// ---------------------------------------------------------------- formulário da rotina

export const retryText = (list) => (list || []).join(", ");

export function parseDelays(text) {
  return String(text || "").split(/[\s,;]+/).map((s) => s.trim()).filter(Boolean);
}

/** Valores iniciais. Sem rotina: cron das 07h no fuso padrão, tentativas e timeout "padrão global". */
export function formFromRoutine(r) {
  const x = r || {};
  const t = x.trigger || { kind: "cron", expr: "0 7 * * *", timezone: TZ_DEFAULT };
  return {
    name: x.name || "", description: x.description || "", owner: x.owner || "servidor",
    triggerKind: ["intervalo", "evento"].includes(t.kind) ? t.kind : "cron", expr: t.expr || "", timezone: t.timezone || TZ_DEFAULT,
    actionKind: (x.action && x.action.kind) || "despachar_tarefas", params: (x.action && x.action.params) || {},
    enabled: r ? !!x.enabled : true,
    retriesMode: x.max_retries == null ? "default" : "own", retries: x.max_retries == null ? "" : String(x.max_retries),
    delaysMode: x.retry_delays_min == null ? "default" : "own", delays: retryText(x.retry_delays_min),
    timeoutMode: x.heartbeat_timeout_min == null ? "default" : "own", timeout: x.heartbeat_timeout_min == null ? "" : String(x.heartbeat_timeout_min),
  };
}

/** Validação local da rotina. `ctx`: { catalog, names (nomes já usados), editing, paramState }. -> { campo: mensagem } (mesmos nomes de campo do servidor). */
export function validateRoutineForm(v, ctx = {}) {
  const e = {};
  const catalog = ctx.catalog || CATALOG_FALLBACK;
  if (!ctx.editing) {
    if (!NAME_RE.test(String(v.name || "").trim())) e.name = "Nome com 2 a 60 caracteres: letras minúsculas, dígitos, - e _.";
    else if ((ctx.names || []).includes(String(v.name).trim())) e.name = "Já existe uma rotina com esse nome.";
    if (!(catalog.owners || OWNERS_FALLBACK).includes(v.owner)) e.owner = "Dono fora da lista.";
    const act = catalog.actions && catalog.actions[v.actionKind];
    if (!act) e["action.kind"] = "Ação fora do vocabulário.";
    else if (!act.implemented) e["action.kind"] = `A ação ${v.actionKind} está modelada, mas ainda não foi implementada.`;
  }
  if (String(v.description || "").length > 1000) e.description = "No máximo 1000 caracteres.";
  if (v.triggerKind === "evento") {
    if (!EVENT_TRIGGERS[String(v.expr || "").trim()]) e["trigger.expr"] = `Use um destes: ${Object.keys(EVENT_TRIGGERS).join(", ")}.`;
  } else if (v.triggerKind === "intervalo") {
    const s = String(v.expr || "").trim();
    if (!/^[0-9]{1,5}$/.test(s) || Number(s) < 1 || Number(s) > INTERVAL_MAX) e["trigger.expr"] = `Minutos, de 1 a ${INTERVAL_MAX} (só dígitos).`;
  } else {
    const s = String(v.expr || "");
    const fields = s.trim().split(/\s+/).filter(Boolean);
    if (s.length > 200) e["trigger.expr"] = "Expressão grande demais.";
    else if (/[^ 0-9*,/\-\t]/.test(s)) e["trigger.expr"] = "Use só dígitos, espaço e * , - /.";
    else if (fields.length !== 5) e["trigger.expr"] = "Precisa de 5 campos: minuto hora dia mês dia-da-semana.";
  }
  if (!String(v.timezone || "").trim() || String(v.timezone).length > 64) e["trigger.timezone"] = "Informe um fuso IANA, ex.: America/Sao_Paulo.";
  if (v.retriesMode === "own") {
    const s = String(v.retries).trim();
    if (!/^\d$/.test(s) || Number(s) > 3) e.max_retries = "Inteiro de 0 a 3 (0 = nunca repete), ou escolha o padrão global.";
  }
  if (v.delaysMode === "own") {
    const list = parseDelays(v.delays);
    if (!list.length || list.length > 3) e.retry_delays_min = "Informe de 1 a 3 esperas em minutos, ou escolha o padrão global.";
    else if (list.some((d) => !/^\d{1,4}$/.test(d) || Number(d) < 1 || Number(d) > 1440)) e.retry_delays_min = "Cada espera entre 1 e 1440 minutos.";
  }
  if (v.timeoutMode === "own") {
    const s = String(v.timeout).trim();
    if (!/^\d{1,4}$/.test(s) || Number(s) < 1 || Number(s) > 1440) e.heartbeat_timeout_min = "Minutos sem batimento, de 1 a 1440, ou escolha o padrão global.";
  }
  return e;
}

const own = (mode, val, conv) => (mode === "own" ? conv(val) : null);

/** Corpo do POST /routines. `params` já validados (paramsBody). */
export function routineCreateBody(v, params) {
  return {
    name: String(v.name).trim(), description: String(v.description || "").trim(), owner: v.owner,
    trigger: { kind: v.triggerKind, expr: String(v.expr).trim().replace(/\s+/g, " "), timezone: String(v.timezone).trim() },
    action: { kind: v.actionKind, params },
    enabled: !!v.enabled,
    max_retries: own(v.retriesMode, v.retries, Number), retry_delays_min: own(v.delaysMode, v.delays, (d) => parseDelays(d).map(Number)),
    heartbeat_timeout_min: own(v.timeoutMode, v.timeout, Number),
  };
}

/** Corpo do PATCH: só o que mudou em relação à rotina original. Sem mudança: {}. */
export function routinePatchBody(orig, v, params) {
  const full = routineCreateBody(v, params);
  const out = {};
  if (full.description !== (orig.description || "")) out.description = full.description;
  const ot = orig.trigger || {};
  if (full.trigger.kind !== ot.kind || full.trigger.expr !== ot.expr || full.trigger.timezone !== ot.timezone) out.trigger = full.trigger;
  if (JSON.stringify(sortKeys(full.action.params)) !== JSON.stringify(sortKeys((orig.action || {}).params))) out.action_params = full.action.params;
  if (full.enabled !== !!orig.enabled) out.enabled = full.enabled;
  if (full.max_retries !== (orig.max_retries ?? null)) out.max_retries = full.max_retries;
  if (JSON.stringify(full.retry_delays_min) !== JSON.stringify(orig.retry_delays_min ?? null)) out.retry_delays_min = full.retry_delays_min;
  if (full.heartbeat_timeout_min !== (orig.heartbeat_timeout_min ?? null)) out.heartbeat_timeout_min = full.heartbeat_timeout_min;
  return out;
}

function sortKeys(o) { return o && typeof o === "object" && !Array.isArray(o) ? Object.fromEntries(Object.keys(o).sort().map((k) => [k, o[k]])) : o; }

/** Nomes de campo que o formulário da rotina sabe mostrar (o resto vai para o aviso geral). */
export function routineFieldNames(paramFields) {
  return ["name", "description", "owner", "trigger.kind", "trigger.expr", "trigger.timezone", "action.kind", "enabled", "max_retries", "retry_delays_min", "heartbeat_timeout_min", "action_params",
    ...paramFields.map((f) => `action.params.${f.name}`), "action.params"];
}

// ---------------------------------------------------------------- regra de execução

export const ruleKinds = (catalog) => Object.keys(((catalog || {}).rules) || {});

/** Corpo do PUT /gate-rules: os 4 campos, sempre; `routine_id: null` = regra global. */
export function ruleBody(routineId, kind, params, enabled) {
  return { routine_id: routineId == null ? null : routineId, kind, params, enabled: !!enabled };
}

/** Texto curto dos parâmetros de uma regra, em português. */
export function ruleSummary(rule) {
  const p = rule && rule.params;
  if (!p || typeof p !== "object") return "parâmetros ilegíveis";
  const k = Object.keys(p);
  if (!k.length) return "sem parâmetros";
  return k.map((n) => {
    const val = p[n];
    const txt = val === null ? freeLabel(n) : Array.isArray(val) ? val.map((d) => DAY_LABEL[d] || d).join(", ") : String(val);
    return `${paramLabel(n)}: ${txt}`;
  }).join(" · ");
}

// ---------------------------------------------------------------- chamadas (cliente injetável)

async function call(deps, path, method, body) {
  try { return { ok: true, data: await deps.api(path, { method, ...(body === undefined ? {} : { body }), redirectOn401: false }) }; } catch (err) { return { ok: false, ...mapRoutineError(err, deps.known || null) }; }
}
export const saveRoutine = (body, deps) => call(deps, "routines", "POST", body);
export const patchRoutine = (id, body, deps) => call(deps, `routines/${encodeURIComponent(id)}`, "PATCH", body);
export const pauseRoutine = (id, deps) => call(deps, `routines/${encodeURIComponent(id)}/pause`, "POST");
export const resumeRoutine = (id, deps) => call(deps, `routines/${encodeURIComponent(id)}/resume`, "POST");
export function routineActions(routine, { includePause = false } = {}) {
  const id = routine.id;
  const enabled = routine.enabled;
  const actions = [{
    label: enabled ? "Desativar" : "Ativar",
    title: () => enabled ? "Rotina desativada" : "Rotina ativada",
    request: (deps) => patchRoutine(id, { enabled: !enabled }, deps),
  }];
  if (!enabled) return actions;
  if (routine.paused_at) {
    actions.push({ label: "Retomar", title: () => "Rotina retomada", request: (deps) => resumeRoutine(id, deps) });
    return actions;
  }
  if (routine.action?.implemented !== false) actions.push({
    label: "Rodar agora", title: (run) => `Disparo #${run.id} solicitado`,
    message: "O portão avalia no próximo tick.",
    request: (deps) => call(deps, `routines/${encodeURIComponent(id)}/run-now`, "POST"),
  });
  if (includePause) actions.push({
    label: "Pausar", title: () => "Rotina pausada", request: (deps) => pauseRoutine(id, deps),
  });
  return actions;
}
export const removeRoutine = (id, deps) => call(deps, `routines/${encodeURIComponent(id)}`, "DELETE");
export const saveRule = (body, deps) => call(deps, "gate-rules", "PUT", body);
export async function removeRule(id, deps) {
  const r = await call(deps, `gate-rules/${encodeURIComponent(id)}`, "DELETE");
  if (!r.ok && r.kind === "general" && /não encontrad/.test(r.text)) return { ok: true, data: null, already: true };
  return r;
}

// ---------------------------------------------------------------- eventos da pipe

/** Projetos da rotina, lidos do catálogo de automação (`GET knowledge/automation`). */
export function routineProjects(automation) {
  const map = new Map();
  for (const row of (automation && automation.routines) || []) map.set(row.id, row.projects || []);
  return map;
}

/** Lista no cliente: nome, id, projeto e status. Projeto vazio usa `__none`. */
export function filterRoutines(routines, filter = {}, projectsById = new Map()) {
  const name = String(filter.name || "").trim().toLocaleLowerCase();
  const id = String(filter.id || "").trim();
  const project = String(filter.project || "");
  const status = String(filter.status || "");
  return (routines || []).filter((rt) => {
    if (name && !String(rt.name || "").toLocaleLowerCase().includes(name)) return false;
    if (id && String(rt.id) !== id) return false;
    if (status && routineState(rt).words !== status) return false;
    if (project) {
      const projects = projectsById.get(rt.id) || [];
      if (project === "__none") return projects.length === 0;
      if (!projects.includes(project)) return false;
    }
    return true;
  });
}

/** Filtros no cliente (a API só filtra por rotina, tipo, agente e job; severidade é daqui). */
export function filterEvents(events, { routine = "", kind = "", severity = "" } = {}) {
  return (events || []).filter((e) => (!routine || String(e.routine_id) === String(routine)) && (!kind || e.kind === kind) && (!severity || e.severity === severity));
}

/** Página `page` (0-based) de `size` itens, com a página corrigida para o intervalo. -> { items, page, pages, total } */
export function paginate(items, page, size = PAGE_SIZE) {
  const total = (items || []).length;
  const pages = Math.max(1, Math.ceil(total / size));
  const p = Math.min(Math.max(0, Number(page) || 0), pages - 1);
  return { items: items.slice(p * size, (p + 1) * size), page: p, pages, total };
}

/** Linha do tempo de uma rotina: agrupa por disparo (do mais novo ao mais velho), eventos de cada disparo em ordem de acontecimento; o resto vai em `geral`. */
export function timelineGroups(events) {
  const byRun = new Map();
  const general = [];
  for (const e of events || []) {
    if (e.run_id == null) { general.push(e); continue; }
    if (!byRun.has(e.run_id)) byRun.set(e.run_id, []);
    byRun.get(e.run_id).push(e);
  }
  const groups = [...byRun.entries()].map(([run_id, list]) => ({ run_id, events: list.sort((a, b) => a.id - b.id) })).sort((a, b) => b.run_id - a.run_id);
  return { groups, general };
}

/** Resumo de uma linha do resultado do disparo (result_json compacto). */
export function resultText(run) {
  const r = run && run.result;
  if (!r || typeof r !== "object") return "";
  const bits = [];
  if (Array.isArray(r.created)) bits.push(`${r.created.length} job(s) criado(s)`);
  if (r.skipped_by_reason && typeof r.skipped_by_reason === "object") {
    const n = Object.values(r.skipped_by_reason).reduce((a, b) => a + (Number(b) || 0), 0);
    if (n) bits.push(`${n} pulado(s)`);
  }
  if (typeof r.summary === "string") bits.push(r.summary);
  return bits.join(" · ");
}
