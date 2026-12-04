// Pure form logic for the CRUD screens: validators that mirror the API models (server/api_*.py, all extra="forbid"),
// builders of request bodies (only fields of the model, only what changed on PATCH) and the mapping of API errors to fields.
// Validators return { field: message } (empty object = valid). No DOM here.

export const SLUG_RE = /^[a-z0-9][a-z0-9._-]{0,63}$/;
export const ACTOR_RE = /^[a-z0-9][a-z0-9-]{0,39}$/;
export const RESERVED_AGENT_SLUGS = ["hil", "runs", "overview"];
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u001f\u007f]/;
const text = (v) => (typeof v === "string" ? v : v === null || v === undefined ? "" : String(v));
const trim = (v) => text(v).trim();
const len = (v) => Array.from(text(v)).length; // code points, like Python's len()

function range(errors, field, value, min, max, label) {
  const n = len(value);
  if (n < min) errors[field] = min <= 1 ? `${label} é obrigatório.` : `${label}: no mínimo ${min} caracteres.`;
  else if (n > max) errors[field] = `${label}: no máximo ${max} caracteres.`;
}

// ------------------------------------------------------------------ tasks

export const TASK_STATUS = ["proposta", "aberta", "em_andamento", "feita", "descartada"];
export const TASK_PRIORITY = ["alta", "media", "baixa"];

export function parseCodes(value) {
  return text(value).split(/[,\s]+/).map((s) => s.trim()).filter(Boolean);
}

/** values: { scope, project, title, body, status, priority, depends_on } */
export function validateTask(v, { editing = false } = {}) {
  const e = {};
  range(e, "title", trim(v.title), 3, 200, "Título");
  if (!editing) {
    if (!["servidor", "projeto"].includes(v.scope)) e.scope = "Escolha o escopo.";
    else if (v.scope === "projeto" && !trim(v.project)) e.project = "Tarefa de projeto exige um projeto.";
    else if (v.scope === "servidor" && trim(v.project)) e.project = "Tarefa de servidor não tem projeto.";
    if (!["aberta", "proposta"].includes(v.status)) e.status = "Na criação, use aberta ou proposta.";
  } else if (!TASK_STATUS.includes(v.status)) e.status = "Estado fora da lista.";
  if (v.priority && !TASK_PRIORITY.includes(v.priority)) e.priority = "Prioridade fora da lista.";
  return e;
}

export function taskCreateBody(v) {
  const body = { scope: v.scope, title: trim(v.title), status: v.status || "aberta" };
  if (v.scope === "projeto") body.project = trim(v.project);
  if (text(v.body).trim()) body.body = text(v.body);
  if (v.priority) body.priority = v.priority;
  const deps = parseCodes(v.depends_on);
  if (deps.length) body.depends_on = deps;
  if (v.assigned_to) body.assigned_to = trim(v.assigned_to);
  return body;
}

/** Only what changed, so that PATCH never sends a field the user did not touch. Empty object = nothing to save. */
export function taskPatchBody(orig, v) {
  const out = {};
  if (trim(v.title) !== text(orig.title)) out.title = trim(v.title);
  if (text(v.body) !== text(orig.body)) out.body = text(v.body);
  if (v.status !== orig.status) out.status = v.status;
  if ((v.priority || null) !== (orig.priority || null)) out.priority = v.priority || null;
  const before = JSON.stringify(orig.depends_on || []);
  const deps = parseCodes(v.depends_on);
  if (JSON.stringify(deps) !== before) out.depends_on = deps;
  if ("assigned_to" in v && (trim(v.assigned_to) || null) !== (orig.assigned_to || null)) out.assigned_to = trim(v.assigned_to) || null;
  return out;
}

// ------------------------------------------------------------------ memory (changes)

export const CHANGE_ENV = ["repo", "homol", "prod"];
export const CHANGE_KIND = ["merge", "push", "deploy", "outro"];

/** "2026-12-03T14:30" (datetime-local, browser time) -> "2026-12-03T17:30:00Z"; null when empty or invalid. */
export function localToIso(value) {
  const s = trim(value);
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$/.test(s)) return null;
  const t = new Date(s);
  return Number.isNaN(t.getTime()) ? null : t.toISOString().slice(0, 19) + "Z";
}

export function validateChange(v) {
  const e = {};
  if (!CHANGE_ENV.includes(v.env)) e.env = "Escolha o ambiente.";
  if (!CHANGE_KIND.includes(v.kind)) e.kind = "Escolha o tipo.";
  range(e, "what_changed", trim(v.what_changed), 3, 4000, "O que mudou");
  if (len(v.ref) > 200) e.ref = "Referência: no máximo 200 caracteres.";
  for (const f of ["why", "verification", "pending"]) if (len(v[f]) > 4000) e[f] = "No máximo 4000 caracteres.";
  if (trim(v.occurred_at) && localToIso(v.occurred_at) === null) e.occurred_at = "Data e hora inválidas.";
  return e;
}

export function changeBody(v) {
  const body = { env: v.env, kind: v.kind, what_changed: trim(v.what_changed) };
  for (const f of ["ref", "why", "verification", "pending"]) if (trim(v[f])) body[f] = trim(v[f]);
  const files = text(v.files).split(/[,\n]/).map((s) => s.trim()).filter(Boolean);
  if (files.length) body.files = files;
  const at = localToIso(v.occurred_at);
  if (at) body.occurred_at = at;
  return body;
}

export function validateSummary(v) {
  const e = {};
  range(e, "body", trim(v.body), 10, 20000, "Resumo");
  return e;
}
export const summaryBody = (v) => ({ body: trim(v.body) });

// ------------------------------------------------------------------ docs (PRD / spec)

export const DOC_KIND = ["prd", "spec"];
export const DOC_STATUS_CREATE = ["rascunho", "vigente"];

export function validateDoc(v) {
  const e = {};
  if (!DOC_KIND.includes(v.kind)) e.kind = "Escolha PRD ou especificação.";
  range(e, "title", trim(v.title), 3, 200, "Título");
  range(e, "body", trim(v.body), 10, 500_000, "Conteúdo");
  if (!DOC_STATUS_CREATE.includes(v.status)) e.status = "Na criação, use rascunho ou vigente.";
  return e;
}
export const docBody = (v) => ({ kind: v.kind, title: trim(v.title), body: text(v.body), status: v.status });

// ------------------------------------------------------------------ databases

export const DB_ENGINE = ["sqlite", "d1", "convex", "supabase", "postgres", "outro"];
export const DB_SCOPE = ["production", "staging", "local", "dev", "test"];
export const DB_ROLE = ["app", "queue", "cache", "analytics", "auth"];
export const DB_MONITOR = ["full", "metadata"];

export function validateDatabase(v) {
  const e = {};
  const engine = v.engine || "sqlite";
  if (!DB_ENGINE.includes(engine)) e.engine = "Motor fora da lista.";
  const path = text(v.path);
  const label = trim(v.label);
  if (engine === "sqlite") {
    if (!path.trim()) e.path = "Informe o caminho do arquivo.";
    else if (len(path) > 1024) e.path = "Caminho: no máximo 1024 caracteres.";
    else if (CONTROL.test(path)) e.path = "Caminho com caracteres de controle.";
    else if (!path.startsWith("/")) e.path = "O caminho precisa ser absoluto (começar com /).";
    else if (path.split("/").includes("..")) e.path = "O caminho não pode ter '..'.";
  } else {
    if (path.trim()) e.path = "Só banco SQLite tem caminho; os outros motores aparecem como não monitorados.";
    if (!label) e.label = "Informe um nome para este motor.";
  }
  if (label && (len(label) > 80 || CONTROL.test(label))) e.label = "Nome: no máximo 80 caracteres, sem controle.";
  if (trim(v.project) && !SLUG_RE.test(trim(v.project))) e.project = "Projeto inválido.";
  if (!DB_SCOPE.includes(v.scope || "local")) e.scope = "Escopo fora da lista.";
  if (v.role && !DB_ROLE.includes(v.role)) e.role = "Papel fora da lista.";
  if (!DB_MONITOR.includes(v.monitor || "full")) e.monitor = "Modo fora da lista.";
  if (trim(v.budget_mb) !== "") {
    const n = Number(trim(v.budget_mb));
    if (!Number.isInteger(n) || n < 1 || n > 10_000_000) e.budget_mb = "Orçamento: inteiro de 1 a 10000000 (MB).";
  }
  return e;
}

export function databaseBody(v) {
  const engine = v.engine || "sqlite";
  const body = { engine, scope: v.scope || "local", critical: !!v.critical, monitor: v.monitor || "full" };
  if (engine === "sqlite" && text(v.path).trim()) body.path = text(v.path).trim();
  if (trim(v.label)) body.label = trim(v.label);
  if (trim(v.project)) body.project = trim(v.project);
  if (v.role) body.role = v.role;
  if (trim(v.budget_mb) !== "") body.budget_mb = Number(trim(v.budget_mb));
  return body;
}

// ------------------------------------------------------------------ agents and grants

export const GRANT_ACTIONS = ["criar", "concluir", "editar"];

export function validateAgent(v, { editing = false } = {}) {
  const e = {};
  if (!editing) {
    const slug = trim(v.slug).toLowerCase();
    if (!ACTOR_RE.test(slug) || RESERVED_AGENT_SLUGS.includes(slug)) e.slug = "Nome interno inválido: letras minúsculas, números e hífen (até 40); 'hil', 'runs' e 'overview' são reservados.";
    if (!["all", "none"].includes(v.default_grants)) e.default_grants = "Escolha as concessões iniciais.";
  }
  range(e, "name", trim(v.name), 2, 80, "Nome");
  if (len(v.ssh_key_ref) > 120) e.ssh_key_ref = "Nome da chave: no máximo 120 caracteres.";
  return e;
}

export function agentCreateBody(v) {
  const body = { slug: trim(v.slug).toLowerCase(), name: trim(v.name), default_grants: v.default_grants || "none" };
  if (trim(v.ssh_key_ref)) body.ssh_key_ref = trim(v.ssh_key_ref);
  return body;
}

export function agentPatchBody(orig, v) {
  const out = {};
  if (trim(v.name) !== text(orig.name)) out.name = trim(v.name);
  if (trim(v.ssh_key_ref) !== text(orig.ssh_key_ref)) out.ssh_key_ref = trim(v.ssh_key_ref);
  return out;
}

export function validateGrant(v, { editing = false } = {}) {
  const e = {};
  const actions = Array.isArray(v.actions) ? v.actions : [];
  if (actions.some((a) => !GRANT_ACTIONS.includes(a))) e.actions = "Ação fora da lista.";
  if (!editing) {
    if (!trim(v.agent)) e.agent = "Escolha o agente.";
    if (!["projetos", "servidor"].includes(v.scope)) e.scope = "Escolha o escopo.";
    else if (v.scope === "servidor" && trim(v.project)) e.project = "Concessão de servidor não tem projeto.";
    if (trim(v.project) && !SLUG_RE.test(trim(v.project))) e.project = "Projeto inválido.";
  }
  return e;
}

export function grantCreateBody(v) {
  const body = { agent: trim(v.agent), scope: v.scope, actions: GRANT_ACTIONS.filter((a) => (v.actions || []).includes(a)) };
  if (v.scope === "projetos" && trim(v.project)) body.project = trim(v.project);
  return body;
}
export const grantPatchBody = (v) => ({ actions: GRANT_ACTIONS.filter((a) => (v.actions || []).includes(a)) });

// ------------------------------------------------------------------ events

export const EVENT_KIND = ["incident", "decision", "note", "alert"];
export const EVENT_SEVERITY = ["info", "warning", "critical"];

export function validateEvent(v) {
  const e = {};
  if (!EVENT_KIND.includes(v.kind)) e.kind = "Escolha o tipo.";
  if (!EVENT_SEVERITY.includes(v.severity || "info")) e.severity = "Gravidade fora da lista.";
  range(e, "body", trim(v.body), 1, 4000, "Texto");
  if (trim(v.project) && !SLUG_RE.test(trim(v.project))) e.project = "Projeto inválido.";
  return e;
}
export function eventBody(v) {
  const body = { kind: v.kind, severity: v.severity || "info", body: trim(v.body) };
  if (trim(v.project)) body.project = trim(v.project);
  return body;
}

// ------------------------------------------------------------------ API errors -> fields

/**
 * Maps an ApiError to { fields, general }. Understands the shapes the server uses: a string detail, a list of
 * { field, message } (thresholds), and FastAPI/Pydantic lists of { loc: ["body", field], msg }.
 * `known` limits which field names may receive a message; anything else goes to `general`.
 */
export function mapApiErrors(err, known = null) {
  const fields = {};
  const general = [];
  const detail = err && err.detail !== undefined ? err.detail : err && err.message;
  const put = (field, message) => {
    if (field && (!known || known.includes(field)) && !fields[field]) fields[field] = message;
    else general.push(field ? `${field}: ${message}` : message);
  };
  if (Array.isArray(detail)) {
    for (const d of detail) {
      if (d && typeof d === "object") {
        const field = d.field || (Array.isArray(d.loc) ? String(d.loc[d.loc.length - 1]) : "");
        put(field && field !== "body" ? field : "", d.message || d.msg || "valor recusado");
      } else general.push(String(d));
    }
  } else if (detail && typeof detail === "object") {
    general.push(JSON.stringify(detail));
  } else if (detail) {
    general.push(String(detail));
  }
  return { fields, general: general.join("; ") };
}

// ------------------------------------------------------------------ network probe targets (mirrors server/netreg.py)

export const NET_MAX_TARGETS = 20;
export const NET_KIND = ["tcp", "dns"];
// eslint-disable-next-line no-control-regex
const NET_CTRL = new RegExp("[\\u0000-\\u001f\\u007f-\\u009f\\u2028\\u2029]");
const NET_LABEL_RE = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$/;
const NUMERIC_TLD = /^(?:0[xX][0-9a-fA-F]*|[0-9]+)$/;

function ipv4Bad(h) {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(h);
  if (!m) return null;
  const o = m.slice(1).map(Number);
  if (o.some((n) => n > 255)) return "invalid";
  if (o[0] === 0 || o[0] === 127 || (o[0] === 169 && o[1] === 254) || o[0] >= 224) return "reserved";
  return "ok";
}

/** Error message for a probe host, or "" when it looks acceptable (syntax only, like the server; the server decides the rest). */
export function hostError(host, kind) {
  const h = text(host).trim();
  if (!h) return "Informe o host.";
  if (h.length > 253) return "Host longo demais.";
  if (/\s/.test(text(host).trim()) || NET_CTRL.test(h) || /[^\x00-\x7f]/.test(h)) return "Host com espaço, controle ou caractere fora de ASCII (use punycode).";
  if (/[/@?#\\%]/.test(h) || h.includes("://")) return "Só o nome ou o IP: sem esquema, credenciais, caminho ou escopo.";
  const isV6 = h.includes(":");
  const v4 = ipv4Bad(h);
  if (isV6 || v4 !== null) {
    if (kind === "dns") return "Alvo DNS precisa de um nome, não de um IP.";
    if (v4 === "invalid") return "IP inválido.";
    if (v4 === "reserved") return "IP de loopback, link-local, reservado ou não especificado não é aceito.";
    if (isV6) {
      const low = h.toLowerCase();
      if (low === "::1" || low === "::" || /^fe[89ab]/.test(low) || low.startsWith("ff")) return "IP de loopback, link-local, reservado ou não especificado não é aceito.";
      if (!/^[0-9a-f:.]+$/i.test(h)) return "IP inválido.";
    }
    return "";
  }
  const name = h.replace(/\.$/, "");
  if (!name) return "Informe o host.";
  const labels = name.split(".");
  if (!labels.every((l) => NET_LABEL_RE.test(l))) return "Nome de host inválido (rótulos de letras, números e hífen, de 1 a 63 caracteres).";
  const low = name.toLowerCase();
  if (low === "localhost" || low.endsWith(".localhost")) return "localhost não é aceito.";
  if (NUMERIC_TLD.test(labels[labels.length - 1])) return "Nome terminado em número não é aceito (pode ser lido como IPv4).";
  return "";
}

/** values: { kind, label, host, port, enabled }; ctx: { count, editing } */
export function validateTarget(v, { count = 0, editing = false } = {}) {
  const e = {};
  const kind = v.kind;
  if (!editing) {
    if (!NET_KIND.includes(kind)) e.kind = "Escolha tcp ou dns.";
    if (count >= NET_MAX_TARGETS) e.kind = `Limite de ${NET_MAX_TARGETS} alvos atingido: remova um antes de adicionar.`;
  }
  const label = trim(v.label);
  if (!label) e.label = "Informe o nome do alvo.";
  else if (len(label) > 80 || CONTROL.test(label)) e.label = "Nome: no máximo 80 caracteres, sem caracteres de controle.";
  const he = hostError(v.host, kind);
  if (he) e.host = he;
  const port = trim(v.port);
  if (kind === "tcp") {
    const n = Number(port);
    if (port === "" || !/^\d+$/.test(port) || !Number.isInteger(n) || n < 1 || n > 65535) e.port = "TCP exige porta inteira de 1 a 65535.";
  } else if (kind === "dns" && port !== "") e.port = "Alvo DNS não tem porta.";
  return e;
}

export function targetCreateBody(v) {
  const body = { label: trim(v.label), kind: v.kind, host: trim(v.host), enabled: v.enabled !== false };
  if (v.kind === "tcp") body.port = Number(trim(v.port));
  return body;
}

/** Only the changed fields (the kind never changes). Empty object = nothing to save. */
export function targetPatchBody(orig, v) {
  const out = {};
  if (trim(v.label) !== text(orig.label)) out.label = trim(v.label);
  if (trim(v.host) !== text(orig.host)) out.host = trim(v.host);
  if (orig.kind === "tcp" && Number(trim(v.port)) !== orig.port) out.port = Number(trim(v.port));
  if (!!v.enabled !== !!orig.enabled) out.enabled = !!v.enabled;
  return out;
}

/** The network API answers 422 with a plain message: pick the field from the words so the form can mark it. */
export function mapNetworkError(err) {
  const msg = text(err && err.detail !== undefined ? (typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail)) : err && err.message);
  const status = err && err.status;
  if (status === 422 && typeof (err && err.detail) === "string") {
    if (/porta|tcp exige|dns não tem porta/i.test(msg)) return { fields: { port: msg }, general: "" };
    if (/label/i.test(msg)) return { fields: { label: msg }, general: "" };
    if (/host|nome|\bip\b|localhost|loopback|dns precisa/i.test(msg)) return { fields: { host: msg }, general: "" };
  }
  return mapApiErrors(err);
}
