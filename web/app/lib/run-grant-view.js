// Painel "Permissões" de um agente (tarefa 40, fase 4): permissão de execução automática, em Agentes > <agente>.
// Contrato: server/api_run_grants.py. GET é aberto; PUT/DELETE só do `hil` com sessão LOCAL (stub e sem sessão: 401/403).
// Regras da tela:
// - o corpo do PUT leva TODOS os campos, explícitos; "sem limite / qualquer / até revogar" é `null`, nunca omissão;
// - o padrão para agente sem permissão é auto_run DESLIGADO; liberdade total é permitida, mas avisada;
// - sem permissão de escrita o formulário fica desabilitado e o estado atual continua visível;
// - tudo que vem da API entra pela h() (texto), sem markup.
import { h } from "./dom.js";
import { panel, alertBox, blockError, empty, button, confirmDialog, withBusy } from "./ui.js";
import { flowState } from "./status-ui.js";
import { agoText, dateTimeText } from "./format.js";
import { errorMessage } from "./errors.js";
import { localToIso, SLUG_RE } from "./forms.js";

export const TIERS = [{ value: "junior", label: "júnior" }, { value: "padrao", label: "padrão" }, { value: "senior", label: "sênior" }];
export const MAX_REPOS = 200;
export const MAX_DAILY = 10000;
export const PASSWORD_CMD = "mcmds cockpit-senha";
const TIER_WORD = { junior: "júnior", padrao: "padrão", senior: "sênior", light: "júnior", heavy: "sênior" };
const LEGACY_MAP = { light: "junior", heavy: "senior" };
const FIELD_LABEL = { auto_run: "Rodar sozinho", tiers: "Nível", repos: "Repositórios", daily_limit: "Limite por dia", expires_at: "Validade", allow_sensitive: "Tarefas sensíveis" };

/** Texto do guia curto "como funciona". */
export const GUIDE = [
  "Sem permissão, nenhum job do agente roda sozinho: todo pedido espera a sua aprovação na fila (Agentes › Fila). Esse é o padrão.",
  "Com permissão vigente, o cron aprova antes, em seu nome: o job nasce aprovado e o agente começa a resolver a tarefa atribuída a ele.",
  "Cada limite é opcional. \"Qualquer\", \"sem limite\" e \"até revogar\" são escolhas suas; liberdade total é permitida, mas fica avisada na tela.",
  "Revogar vale na hora: jobs pré-aprovados que ainda não começaram são rejeitados. Trocar a permissão faz o mesmo e guarda o histórico.",
  "O servidor continua montando o prompt e o diretório de cada job; segredos do cofre nunca são abertos por job.",
];

// ---------------------------------------------------------------- acesso de escrita (puro)

/**
 * Pode esta sessão gravar? `session` = bloco loadAll de GET auth/me ({ ok, data: { principal, mode }, error }).
 * -> { allowed, reason: null | "sem-sessao" | "stub" | "nao-dono" }. Falha que não é 401 deixa tentar: quem decide é o servidor.
 */
export function writeAccess(session) {
  if (!session) return { allowed: true, reason: null };
  if (!session.ok) return session.error && session.error.status === 401 ? { allowed: false, reason: "sem-sessao" } : { allowed: true, reason: null };
  const d = session.data || {};
  const p = d.principal;
  if (!p) return { allowed: false, reason: "sem-sessao" };
  if (p.kind !== "human" || !p.is_owner) return { allowed: false, reason: "nao-dono" };
  if (d.mode !== "local" || p.via !== "local") return { allowed: false, reason: "stub" };
  return { allowed: true, reason: null };
}

/** Mensagem de bloqueio (alerta) para o motivo de `writeAccess`; null quando liberado. */
export function accessNotice(reason) {
  if (reason === "nao-dono") return { title: "Só o hil altera permissões", text: "Esta conta não é o dono do cockpit. O estado abaixo é só leitura." };
  if (!reason) return null;
  const why = reason === "stub" ? "O cockpit está em modo stub (sem senha): ele não vale como autenticação para alterar permissões." : "Você não está com sessão aberta.";
  return { title: "Reative a senha do cockpit para alterar", text: `${why} Rode \`${PASSWORD_CMD}\` no terminal, entre com o usuário hil e volte aqui. O estado atual continua visível; só a edição e a revogação ficam desligadas.` };
}

// ---------------------------------------------------------------- estado, resumo e formulário (puro)

const listText = (v) => (v === null || v === undefined ? "qualquer" : v.join(", "));

/** A permissão vigente já passou da validade? (o servidor devolve a linha ativa mesmo vencida) */
export function isExpired(grant, now = Date.now()) {
  if (!grant || !grant.expires_at) return false;
  const t = Date.parse(grant.expires_at);
  return Number.isFinite(t) && t <= now;
}

/** Liberdade total: roda sozinho, sem nenhum limite. */
export const isFreedom = (g) => !!g && !!g.auto_run && g.tiers == null && g.repos == null && g.daily_limit == null && g.expires_at == null;

/** { kind: "none"|"off"|"expired"|"on", words, tone } do estado atual. */
export function grantState(grant, now = Date.now()) {
  if (!grant) return { kind: "none", words: "não roda sozinho", tone: null };
  if (!grant.auto_run) return { kind: "off", words: "permissão sem execução automática", tone: null };
  if (isExpired(grant, now)) return { kind: "expired", words: "permissão vencida: não roda sozinho", tone: "warn" };
  return { kind: "on", words: isFreedom(grant) ? "roda sozinho, sem nenhum limite" : "roda sozinho", tone: "warn" };
}

/** Linhas "campo: valor" de uma permissão, em português. */
export function grantFacts(g) {
  return [
    ["Nível", g.tiers == null ? "qualquer (júnior, padrão e sênior)" : g.tiers.map((t) => TIER_WORD[t] || t).join(", ")],
    ["Repositórios", g.repos == null ? "qualquer" : listText(g.repos)],
    ["Limite por dia", g.daily_limit == null ? "sem limite" : String(g.daily_limit)],
    ["Validade", g.expires_at ? dateTimeText(g.expires_at) : "até revogar"],
    ["Tarefas sensíveis", g.allow_sensitive ? "liberadas (segurança, deploy, cofre)" : "ficam na fila"],
  ];
}

/** Uso de hoje: "3 de 5 hoje" / "3 hoje (sem limite)". */
export function usageText(used, grant) {
  const n = Number.isFinite(used) ? used : 0;
  if (!grant || grant.daily_limit == null) return `${n} ${n === 1 ? "job aprovado" : "jobs aprovados"} hoje${grant && grant.auto_run ? " (sem limite)" : ""}`;
  return `${n} de ${grant.daily_limit} hoje`;
}

const pad = (n) => String(n).padStart(2, "0");
/** ISO UTC -> valor de datetime-local no fuso do navegador. */
export function isoToLocalInput(iso) {
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return "";
  const d = new Date(t);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** Valores iniciais do formulário. Sem permissão: auto_run desligado e tudo "qualquer/sem limite" (escolha explícita). */
export function formFromGrant(grant) {
  const g = grant || {};
  return {
    auto_run: !!g.auto_run,
    tiersMode: g.tiers == null ? "any" : "some",
    tiers: g.tiers ? [...new Set(g.tiers.map((t) => LEGACY_MAP[t] || t))] : [],
    reposMode: g.repos == null ? "any" : "some",
    repos: g.repos ? g.repos.join("\n") : "",
    limitMode: g.daily_limit == null ? "none" : "limit",
    limit: g.daily_limit == null ? "" : String(g.daily_limit),
    expiresMode: g.expires_at ? "date" : "none",
    expires: g.expires_at ? isoToLocalInput(g.expires_at) : "",
    allow_sensitive: !!g.allow_sensitive,
  };
}

/** Repositórios digitados (um por linha, ou separados por vírgula/espaço), sem vazios nem repetidos. */
export function parseRepos(text) {
  return [...new Set(String(text || "").split(/[\s,;]+/).map((s) => s.trim()).filter(Boolean))];
}

/** Validação local, antes de enviar. -> { campo: mensagem }. O servidor valida de novo (existência do projeto, data futura). */
export function validateGrantForm(v, now = Date.now()) {
  const e = {};
  if (v.tiersMode === "some" && !(v.tiers || []).some((t) => TIERS.some((x) => x.value === t))) e.tiers = "Marque ao menos um peso, ou escolha \"qualquer\".";
  if (v.reposMode === "some") {
    const list = parseRepos(v.repos);
    if (!list.length) e.repos = "Informe ao menos um repositório, ou escolha \"qualquer\".";
    else if (list.length > MAX_REPOS) e.repos = `No máximo ${MAX_REPOS} repositórios.`;
    else { const bad = list.find((s) => !SLUG_RE.test(s)); if (bad) e.repos = `Nome de repositório inválido: ${bad.slice(0, 60)}`; }
  }
  if (v.limitMode === "limit") {
    const s = String(v.limit ?? "").trim();
    if (!/^\d+$/.test(s)) e.daily_limit = "Informe um número inteiro, ou escolha \"sem limite\".";
    else if (Number(s) < 1) e.daily_limit = "Mínimo 1. Para bloquear, desligue \"Rodar sozinho\".";
    else if (Number(s) > MAX_DAILY) e.daily_limit = `Máximo ${MAX_DAILY} por dia (ou escolha "sem limite").`;
  }
  if (v.expiresMode === "date") {
    const iso = localToIso(v.expires);
    if (!iso) e.expires_at = "Informe data e hora, ou escolha \"até revogar\".";
    else if (Date.parse(iso) <= now) e.expires_at = "A validade precisa estar no futuro.";
  }
  return e;
}

/** Corpo do PUT: SEMPRE os seis campos, `null` = sem limite. Assume o formulário já validado. */
export function grantBody(v) {
  return {
    auto_run: !!v.auto_run,
    tiers: v.tiersMode === "some" ? TIERS.map((t) => t.value).filter((t) => (v.tiers || []).includes(t)) : null,
    repos: v.reposMode === "some" ? parseRepos(v.repos) : null,
    daily_limit: v.limitMode === "limit" ? Number(String(v.limit).trim()) : null,
    expires_at: v.expiresMode === "date" ? localToIso(v.expires) : null,
    allow_sensitive: !!v.allow_sensitive,
  };
}

/** Avisos visíveis para o que o formulário vai conceder: [{ id, title, text }]. Só quando vai rodar sozinho. */
export function formWarnings(v) {
  const out = [];
  if (!v.auto_run) return out;
  if (v.allow_sensitive) out.push({ id: "sensitive", title: "Tarefas sensíveis liberadas", text: "O agente poderá pegar sozinho tarefas de segurança, deploy e cofre, sem você aprovar cada uma." });
  if (v.tiersMode === "any" && v.reposMode === "any" && v.limitMode === "none" && v.expiresMode === "none") {
    out.push({ id: "freedom", title: "Liberdade total", text: "Qualquer peso, qualquer repositório, sem limite por dia e sem validade. O agente roda tudo que for atribuído a ele até você revogar." });
  }
  return out;
}

// ---------------------------------------------------------------- erros do servidor (puro)

/**
 * Erro de PUT/DELETE -> { kind: "auth"|"forbidden"|"fields"|"general", fields, text }.
 * 401/403 viram aviso de sessão; 422 com [{field, message}] vira mensagem por campo (o servidor já fala português).
 */
export function mapGrantError(err) {
  const status = err && err.status;
  if (status === 401) return { kind: "auth", fields: {}, text: "Sem sessão." };
  if (status === 403) {
    const d = err.detail;
    return { kind: "forbidden", fields: {}, text: typeof d === "string" ? d : "O servidor recusou a alteração." };
  }
  if (status === 422 && Array.isArray(err.detail)) {
    const fields = {};
    const general = [];
    for (const d of err.detail) {
      const f = d && d.field ? String(d.field).split(".")[0] : "";
      const msg = (d && d.message) || "valor recusado";
      if (Object.hasOwn(FIELD_LABEL, f)) { if (!fields[f]) fields[f] = msg; } else general.push(f ? `${f}: ${msg}` : msg);
    }
    return { kind: Object.keys(fields).length ? "fields" : "general", fields, text: general.join("; ") };
  }
  return { kind: "general", fields: {}, text: errorMessage(err) };
}

/** Mensagem de bloqueio de sessão a partir de um erro 401/403 do servidor (quando a sessão mudou depois do carregamento). */
export function sessionNoticeFor(mapped) {
  if (mapped.kind === "auth") return accessNotice("sem-sessao");
  if (mapped.kind === "forbidden") return { title: "O servidor recusou a alteração", text: `${mapped.text}. Se o cockpit estiver em modo stub ou sem sessão, rode \`${PASSWORD_CMD}\` no terminal, entre como hil e tente de novo.` };
  return null;
}

/** Grava: PUT com o corpo completo. -> { ok: true, data } | { ok: false, ...mapGrantError }. `deps.api` é o cliente (sem redirecionar o 401). */
export async function saveGrant(agent, v, deps) {
  try {
    const data = await deps.api(`agents/${encodeURIComponent(agent)}/run-grant`, { method: "PUT", body: grantBody(v), redirectOn401: false });
    return { ok: true, data };
  } catch (err) { return { ok: false, ...mapGrantError(err) }; }
}

/** Revoga: DELETE. Um 404 ("não há permissão vigente") é resposta, não falha: o estado já é o desejado. */
export async function revokeGrant(agent, deps) {
  try {
    const data = await deps.api(`agents/${encodeURIComponent(agent)}/run-grant`, { method: "DELETE", redirectOn401: false });
    return { ok: true, data };
  } catch (err) {
    if (err && err.status === 404) return { ok: true, data: null, already: true };
    return { ok: false, ...mapGrantError(err) };
  }
}

// ---------------------------------------------------------------- tela

let uid = 0;
const nid = (p) => `${p}-${(uid += 1)}`;

function modeField({ label, name, mode, options, onMode, extra, hint, disabled }) {
  const id = nid(`rg-${name}`);
  const sel = h("select", { id, disabled }, options.map((o) => h("option", { value: o.value }, o.label)));
  sel.value = mode;
  const err = h("span", { class: "z-field__error", id: `${id}-e`, hidden: true });
  sel.setAttribute("aria-describedby", `${id}-e`);
  sel.addEventListener("change", () => onMode(sel.value));
  const wrap = h("div", { class: "z-field", "data-field": name },
    h("label", { class: "z-field__label", for: id }, label), h("span", { class: "z-input z-select" }, sel), extra, hint ? h("span", { class: "z-field__hint" }, hint) : null, err);
  return { wrap, sel, err };
}

const setErr = (el, msg) => { el.textContent = msg || ""; el.hidden = !msg; };

/** Formulário de edição. `onSave(v, setFieldErrors)` é chamado só com a validação local limpa. Devolve { el, set(values), read(), showErrors(map), setDisabled(b) }. */
export function grantForm({ grant, disabled = false, onSave }) {
  const v = formFromGrant(grant);
  const warnBox = h("div", { class: "z-stack z-gap-2", "data-slot": "warnings", role: "status" });
  const refresh = () => {
    const warns = formWarnings(v);
    warnBox.replaceChildren(...warns.map((w) => alertBox("warn", w.title, w.text, { role: "status" })));
    for (const [k, sub] of Object.entries(subs)) sub.hidden = !(k === "tiers" ? v.tiersMode === "some" : k === "repos" ? v.reposMode === "some" : k === "limit" ? v.limitMode === "limit" : v.expiresMode === "date");
  };

  const autoId = nid("rg-auto");
  const autoBox = h("input", { id: autoId, type: "checkbox", disabled });
  autoBox.checked = v.auto_run;
  autoBox.addEventListener("change", () => { v.auto_run = !!autoBox.checked; refresh(); });
  const autoErr = h("span", { class: "z-field__error", hidden: true });
  const autoField = h("div", { class: "z-field", "data-field": "auto_run" },
    h("label", { class: "z-check", for: autoId }, autoBox, h("span", null, "Pode rodar sozinho (o cron aprova em meu nome)")),
    h("span", { class: "z-field__hint" }, "Desligado: todo job do agente espera a sua aprovação na fila."), autoErr);

  const tierBoxes = TIERS.map((t) => { const cb = h("input", { type: "checkbox", value: t.value, disabled }); cb.checked = v.tiers.includes(t.value);
    cb.addEventListener("change", () => { v.tiers = tierBoxes.filter((b) => b.checked).map((b) => b.value); }); return cb; });
  const tierSub = h("div", { class: "app-actions", role: "group", "aria-label": "Níveis permitidos" }, TIERS.map((t, i) => h("label", { class: "z-check" }, tierBoxes[i], h("span", null, t.label))));
  const tiers = modeField({ label: "Nível do job", name: "tiers", mode: v.tiersMode, disabled, onMode: (m) => { v.tiersMode = m; refresh(); }, extra: tierSub,
    options: [{ value: "any", label: "Qualquer nível (livre)" }, { value: "some", label: "Só os níveis marcados" }] });

  const reposArea = h("textarea", { class: "z-textarea", rows: 3, "aria-label": "Repositórios permitidos, um por linha", placeholder: "z-cockpit\nz-vault", disabled });
  reposArea.value = v.repos;
  reposArea.addEventListener("input", () => { v.repos = reposArea.value; });
  const repos = modeField({ label: "Repositórios", name: "repos", mode: v.reposMode, disabled, onMode: (m) => { v.reposMode = m; refresh(); }, extra: reposArea,
    options: [{ value: "any", label: "Qualquer repositório (livre)" }, { value: "some", label: "Só os da lista" }], hint: "Um nome de projeto por linha." });

  const limitInput = h("input", { type: "number", min: 1, max: MAX_DAILY, step: 1, inputmode: "numeric", "aria-label": "Limite de jobs por dia", disabled });
  limitInput.value = v.limit;
  limitInput.addEventListener("input", () => { v.limit = limitInput.value; });
  const limit = modeField({ label: "Limite por dia", name: "daily_limit", mode: v.limitMode, disabled, onMode: (m) => { v.limitMode = m; refresh(); }, extra: h("span", { class: "z-input" }, limitInput),
    options: [{ value: "none", label: "Sem limite" }, { value: "limit", label: "Limitar a" }], hint: "Conta jobs aprovados por permissão desde 00:00 UTC." });

  const expInput = h("input", { type: "datetime-local", "aria-label": "Validade (data e hora)", disabled });
  expInput.value = v.expires;
  expInput.addEventListener("input", () => { v.expires = expInput.value; });
  const exp = modeField({ label: "Validade", name: "expires_at", mode: v.expiresMode, disabled, onMode: (m) => { v.expiresMode = m; refresh(); }, extra: h("span", { class: "z-input" }, expInput),
    options: [{ value: "none", label: "Até revogar" }, { value: "date", label: "Até a data" }], hint: "No seu fuso; o servidor guarda em UTC." });

  const sensId = nid("rg-sens");
  const sensBox = h("input", { id: sensId, type: "checkbox", disabled });
  sensBox.checked = v.allow_sensitive;
  sensBox.addEventListener("change", () => { v.allow_sensitive = !!sensBox.checked; refresh(); });
  const sensErr = h("span", { class: "z-field__error", hidden: true });
  const sensField = h("div", { class: "z-field", "data-field": "allow_sensitive" },
    h("label", { class: "z-check", for: sensId }, sensBox, h("span", null, "Liberar tarefas sensíveis (segurança, deploy, cofre)")),
    h("span", { class: "z-field__hint" }, "Desligado (recomendado): essas tarefas continuam esperando a sua aprovação."), sensErr);

  const subs = { tiers: tierSub, repos: reposArea, limit: limitInput.parentNode, expires: expInput.parentNode };
  const errEls = { auto_run: autoErr, tiers: tiers.err, repos: repos.err, daily_limit: limit.err, expires_at: exp.err, allow_sensitive: sensErr };
  const general = h("div", { class: "z-stack z-gap-2", role: "alert", "data-slot": "form-error" });
  const showErrors = (map, text) => {
    for (const [k, el] of Object.entries(errEls)) setErr(el, map && map[k]);
    general.replaceChildren(...(text ? [alertBox("fail", "Não foi possível salvar", text)] : []));
  };
  const submit = button("Salvar permissão", { kind: "primary", type: "submit", small: false, disabled });
  const form = h("form", { class: "app-form z-stack z-gap-3", novalidate: true, "data-form": "run-grant", "aria-label": "Permissão de execução" },
    autoField, tiers.wrap, repos.wrap, limit.wrap, exp.wrap, sensField, warnBox, general, h("div", { class: "app-actions" }, submit));
  form.addEventListener("submit", async (e) => {
    if (e && e.preventDefault) e.preventDefault();
    if (disabled) return;
    const errors = validateGrantForm(v);
    showErrors(errors, "");
    if (Object.keys(errors).length) return;
    await withBusy(submit, () => onSave({ ...v }, showErrors));
  });
  refresh();
  const controls = [autoBox, ...tierBoxes, tiers.sel, reposArea, repos.sel, limitInput, limit.sel, expInput, exp.sel, sensBox, submit];
  return { el: form, values: v, showErrors, submit, controls };
}

function historyList(history) {
  const rows = (history || []).slice(0, 10);
  if (!rows.length) return empty("Nenhuma permissão registrada para este agente.");
  return h("ul", { class: "app-items", "data-slot": "history" }, rows.map((g) => h("li", null,
    h("div", { class: "app-row" },
      flowState(g.revoked_at ? "revogada" : g.auto_run ? "vigente" : "vigente, sem execução automática", g.revoked_at ? null : g.auto_run ? "warn" : null),
      h("span", { class: "app-sub app-grow" }, `#${g.id} · dada por ${g.granted_by || "?"} ${agoText(g.granted_at)}${g.revoked_at ? ` · revogada por ${g.revoked_by || "?"} ${agoText(g.revoked_at)}` : ""}`)),
    h("span", { class: "app-sub app-break" }, g.auto_run ? grantFacts(g).map(([k, val]) => `${k}: ${val}`).join(" · ") : "sem execução automática"))));
}

function currentState(state, now) {
  const g = state.grant;
  const st = grantState(g, now);
  const head = h("div", { class: "app-row" }, flowState(st.words, st.tone), h("span", { class: "app-sub app-grow" }, g ? `dada por ${g.granted_by || "?"} ${agoText(g.granted_at)}` : state.default || ""));
  const facts = g && g.auto_run ? h("dl", { class: "app-facts", "data-slot": "facts" }, grantFacts(g).map(([k, val]) => h("div", { class: "app-row" }, h("dt", { class: "app-sub" }, k), h("dd", null, val)))) : null;
  return [head, facts, g && g.auto_run && g.allow_sensitive ? alertBox("warn", "Tarefas sensíveis liberadas", "Este agente pode pegar sozinho tarefas de segurança, deploy e cofre.", { role: "status" }) : null,
    h("p", { class: "app-sub", "data-slot": "usage" }, usageText(state.used_today, g))];
}

/**
 * Painel "Permissões". `res` = bloco loadAll de GET agents/{agent}/run-grant; `session` = bloco de GET auth/me.
 * ctx: { notify, reload }. deps: { api, confirm, now } (injetáveis nos testes).
 */
export function runGrantPanel(res, agent, session, ctx = {}, deps = {}) {
  const title = "Permissões";
  if (!res || !res.ok) return panel({ title }, blockError("Permissão indisponível", res && res.error), guide());
  const state = res.data || {};
  const now = deps.now ? deps.now() : Date.now();
  const access = writeAccess(session);
  const notify = ctx.notify || (() => {});
  const reload = ctx.reload || (() => {});
  const confirm = deps.confirm || confirmDialog;
  const apiOf = async () => deps.api || (await import("/cockpit/lib/cockpit-api.js")).api;
  const noticeSlot = h("div", { class: "z-stack z-gap-2", "data-slot": "access", role: "status" });
  const showNotice = (n) => noticeSlot.replaceChildren(...(n ? [alertBox("warn", n.title, n.text)] : []));
  showNotice(accessNotice(access.reason));

  const onSave = async (v, showErrors) => {
    const r = await saveGrant(agent, v, { api: await apiOf() });
    if (r.ok) { notify("ok", "Permissão salva", `${agent}: ${v.auto_run ? "roda sozinho" : "sem execução automática"}.${r.data && r.data.jobs_rejected ? ` ${r.data.jobs_rejected} job(s) pré-aprovado(s) rejeitado(s).` : ""}`); reload(); return; }
    const n = sessionNoticeFor(r);
    if (n) { showNotice(n); form.setDisabled(); return; }
    showErrors(r.fields, r.text);
  };
  const form = (() => {
    const f = grantForm({ grant: state.grant, disabled: !access.allowed, onSave });
    f.setDisabled = () => { for (const c of f.controls) c.setAttribute("disabled", ""); };
    return f;
  })();

  const revoke = button("Revogar agora", { kind: "danger", disabled: !access.allowed || !state.grant, title: state.grant ? undefined : "Não há permissão vigente", onclick: async (e) => {
    const btn = e.currentTarget;
    const ok = await confirm({ title: `Revogar a permissão de ${agent}`, body: "Vale na hora: os jobs pré-aprovados que ainda não começaram são rejeitados e o agente volta a depender da sua aprovação.", confirmLabel: "Revogar", danger: true });
    if (!ok) return;
    await withBusy(btn, async () => {
      const r = await revokeGrant(agent, { api: await apiOf() });
      if (r.ok) { notify("ok", r.already ? "Já estava sem permissão" : "Permissão revogada", `${agent} não roda sozinho.${r.data && r.data.jobs_rejected ? ` ${r.data.jobs_rejected} job(s) rejeitado(s).` : ""}`); reload(); return; }
      const n = sessionNoticeFor(r);
      if (n) { showNotice(n); revoke.disabled = true; form.setDisabled(); return; }
      notify("fail", "Não revogou", r.text);
    });
  } });

  return [
    panel({ title, meta: agent },
      h("div", { class: "z-stack z-gap-2", "data-slot": "current" }, currentState(state, now)),
      noticeSlot,
      h("h3", null, state.grant ? "Trocar a permissão" : "Dar permissão"),
      form.el,
      h("div", { class: "app-actions" }, revoke)),
    panel({ title: "Histórico de permissões", meta: String((state.history || []).length) }, historyList(state.history)),
    guide(),
  ];
}

/** Guia curto, recolhível. Texto estático. */
export function guide() {
  return h("details", { class: "app-kn-group", "data-slot": "guide" },
    h("summary", { class: "app-kn-head" }, h("strong", null, "Como funciona")),
    h("div", { class: "z-stack z-gap-2 app-guide-body" }, GUIDE.map((t) => h("p", { class: "app-sub" }, t))));
}
