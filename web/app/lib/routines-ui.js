// Tela "Rotinas": componentes de DOM (formulários e painéis). Tudo que vem da API entra por h() (texto, nunca markup).
// A lógica (validação, corpos, erros, chamadas) está em routines-view.js.
import { h } from "./dom.js";
import { panel, alertBox, blockError, empty, button, confirmDialog, withBusy } from "./ui.js";
import { flowState, status } from "./status-ui.js";
import { agoText, dateTimeText } from "./format.js";
import * as R from "./routines-view.js";

let uid = 0;
const nid = (p) => `${p}-${(uid += 1)}`;
const setErr = (el, msg) => { el.textContent = msg || ""; el.hidden = !msg; };
export const apiOf = async (deps) => deps.api || (await import("/cockpit/lib/cockpit-api.js")).api;

export function routineActionButtons({ routine, access, ctx, includePause, deps = {} }) {
  const actions = R.routineActions(routine, { includePause });
  const controls = actions.map((action) => button(action.label, {
    disabled: !access.allowed,
    onclick: async (event) => {
      if (event.currentTarget.disabled) return;
      const active = event.currentTarget;
      for (const control of controls) control.disabled = true;
      active.setAttribute("aria-busy", "true");
      let allowed = true;
      try {
        const result = await action.request({ api: await apiOf(deps) });
        if (result.ok) {
          ctx.notify("ok", action.title(result.data), action.message || routine.name);
          ctx.reload();
          return;
        }
        const notice = R.sessionNoticeFor(result);
        allowed = !notice;
        if (notice) ctx.notify("fail", notice.title, notice.text);
        else ctx.notify("fail", "Não deu certo", result.text);
      } finally {
        active.removeAttribute("aria-busy");
        for (const control of controls) control.disabled = !allowed;
      }
    },
  }));
  return h("div", { class: "app-actions", "data-slot": "routine-actions" }, controls);
}

export function routineScripts(routine) {
  const scripts = routine.scripts || [];
  const gaps = [...(routine.script_gaps || []), ...scripts.flatMap((script) =>
    (script.gaps || []).map((gap) => `${script.name} · ${gap}`))];
  if (!scripts.length && !gaps.length) return null;
  return h("div", { class: "z-stack z-gap-1" },
    scripts.length ? h("div", { class: "app-row" }, h("span", { class: "app-sub" }, "Scripts"),
      scripts.map((script) => h("a", { class: "app-link app-mono", href: `#/scripts?q=${encodeURIComponent(script.path)}` }, script.name))) : null,
    gaps.map((gap) => h("p", { class: "app-sub app-break" }, gap)));
}

/** Campo com rótulo, controle, dica e erro. Devolve { wrap, err }. */
function field(label, control, { hint, name } = {}) {
  const id = nid("rt-e");
  const err = h("span", { class: "z-field__error", id, hidden: true });
  return { wrap: h("div", { class: "z-field", "data-field": name }, h("label", { class: "z-field__label" }, label), control, hint ? h("span", { class: "z-field__hint" }, hint) : null, err), err };
}

function selectOf(options, value, disabled, onChange, label) {
  const sel = h("select", { disabled, "aria-label": label }, options.map((o) => h("option", { value: o.value, disabled: o.enabled === false }, o.label)));
  sel.value = value;
  sel.addEventListener("change", () => onChange(sel.value));
  return h("span", { class: "z-input z-select" }, sel);
}

function textInput(value, disabled, onInput, { label, type = "text", placeholder, mono } = {}) {
  const inp = h("input", { type, disabled, "aria-label": label, placeholder, autocomplete: "off", spellcheck: "false", class: mono ? "app-mono" : undefined });
  inp.value = value;
  inp.addEventListener("input", () => onInput(inp.value));
  return { el: h("span", { class: "z-input" }, inp), inp };
}

// ---------------------------------------------------------------- campos de parâmetros (por JSON Schema)

/**
 * Campos dos parâmetros de uma ação ou regra, gerados do JSON Schema do servidor.
 * -> { el, state, fields, errs: { <prefix+nome|"_">: elemento }, controls, show(map) }
 */
export function paramsFields({ fields, params, disabled, prefix }) {
  const state = R.paramsState(fields, params);
  const errs = {};
  const controls = [];
  const rows = fields.map((f) => {
    const s = state[f.name];
    let input;
    const sync = () => { if (input) input.hidden = f.nullable && s.mode === "free"; };
    if (f.kind === "enum") {
      input = selectOf(f.options.map((o) => ({ value: o, label: R.enumLabel(f.name, o) })), s.value, disabled, (v) => { s.value = v; }, R.paramLabel(f.name));
    } else if (f.kind === "multi") {
      input = h("div", { class: "app-actions", role: "group", "aria-label": R.paramLabel(f.name) }, f.options.map((o) => {
        const cb = h("input", { type: "checkbox", value: o, disabled });
        cb.checked = (s.value || []).includes(o);
        cb.addEventListener("change", () => { s.value = f.options.filter((x) => (x === o ? cb.checked : (s.value || []).includes(x))); });
        controls.push(cb);
        return h("label", { class: "z-check" }, cb, h("span", null, R.DAY_LABEL[o] || o));
      }));
    } else {
      const t = textInput(String(s.value ?? ""), disabled, (v) => { s.value = v; }, { label: R.paramLabel(f.name), type: "text", mono: f.name === "script" });
      if (f.kind === "int" || f.kind === "number") t.inp.setAttribute("inputmode", f.kind === "int" ? "numeric" : "decimal");
      if (f.name === "inicio" || f.name === "fim") t.inp.setAttribute("placeholder", "07:00");
      input = t.el;
      controls.push(t.inp);
    }
    let modeSel = null;
    if (f.nullable) {
      modeSel = selectOf([{ value: "set", label: "Definir" }, { value: "free", label: `Livre: ${R.freeLabel(f.name)}` }], s.mode, disabled, (v) => { s.mode = v; sync(); }, `${R.paramLabel(f.name)}: definir ou livre`);
      controls.push(modeSel.childNodes[0]);
    }
    if (f.kind === "enum") controls.push(input.childNodes[0]);
    sync();
    const fl = field(R.paramLabel(f.name), h("div", { class: "z-stack z-gap-2" }, modeSel, input), { name: `${prefix}${f.name}` });
    errs[`${prefix}${f.name}`] = fl.err;
    return fl.wrap;
  });
  const general = h("span", { class: "z-field__error", hidden: true });
  errs._ = general;
  errs[prefix.replace(/\.$/, "")] = general;
  const el = h("div", { class: "z-stack z-gap-3", "data-slot": "params" }, rows.length ? rows : h("p", { class: "app-sub" }, "Esta escolha não tem parâmetros."), general);
  const show = (map) => { for (const [k, e] of Object.entries(errs)) setErr(e, map && map[k]); };
  return { el, state, fields, errs, controls, show };
}

/** Erros locais de parâmetros ({campo: msg}) -> mapa com o prefixo do servidor. */
export function prefixed(errors, prefix) {
  return Object.fromEntries(Object.entries(errors).map(([k, v]) => [k === "_" ? "_" : `${prefix}${k}`, v]));
}

// ---------------------------------------------------------------- formulário da rotina

const delayHint = "Esperas entre tentativas, em minutos (ex.: 1, 5, 30).";

/**
 * Criar (routine = null) ou editar uma rotina. Na edição o nome, o dono e o tipo de ação ficam fixos (a API não os altera).
 * `onSave(body, showErrors)` só é chamado com a validação local limpa; o corpo da edição leva só o que mudou.
 */
export function routineForm({ routine, catalog, names = [], disabled = false, onSave }) {
  const cat = catalog || R.CATALOG_FALLBACK;
  const editing = !!routine;
  const v = R.formFromRoutine(routine);
  const errEls = {};
  const controls = [];
  const reg = (name, fl) => { errEls[name] = fl.err; return fl.wrap; };
  const add = (c) => { controls.push(c); return c; };

  const nameIn = textInput(v.name, disabled || editing, (x) => { v.name = x; }, { label: "Nome", mono: true, placeholder: "resumo-diario" });
  add(nameIn.inp);
  const descIn = h("textarea", { class: "z-textarea", rows: 2, disabled, "aria-label": "Descrição" });
  descIn.value = v.description;
  descIn.addEventListener("input", () => { v.description = descIn.value; });
  add(descIn);
  const owners = cat.owners || R.OWNERS_FALLBACK;
  const ownerSel = selectOf(owners.map((o) => ({ value: o, label: o })), v.owner, disabled || editing, (x) => { v.owner = x; }, "Dono");
  add(ownerSel.childNodes[0]);

  const actions = Object.entries(cat.actions || {});
  const actSel = selectOf(actions.map(([k, a]) => ({ value: k, label: a.implemented ? k : `${k} (ainda não implementada)`, enabled: a.implemented })), v.actionKind, disabled || editing, (x) => { v.actionKind = x; rebuildParams(); }, "Ação");
  add(actSel.childNodes[0]);
  const actHint = h("span", { class: "z-field__hint", "data-slot": "action-hint" });
  const paramsSlot = h("div", { "data-slot": "action-params" });
  let pf = null;
  const rebuildParams = () => {
    const spec = (cat.actions || {})[v.actionKind] || {};
    actHint.textContent = spec.description || "";
    const fields = R.fieldsFromSchema(spec.params_schema);
    pf = paramsFields({ fields, params: editing || v.actionKind === ((routine && routine.action && routine.action.kind) || "") ? v.params : {}, disabled, prefix: "action.params." });
    paramsSlot.replaceChildren(pf.el);
    for (const c of pf.controls) controls.push(c);
    Object.assign(errEls, pf.errs);
  };

  const trigSel = selectOf(R.TRIGGER_KINDS.map((t) => ({ value: t.value, label: t.label, enabled: t.enabled })), v.triggerKind, disabled, (x) => { v.triggerKind = x; exprHint.textContent = hintFor(); }, "Gatilho");
  add(trigSel.childNodes[0]);
  const hintFor = () => (v.triggerKind === "evento" ? `Um destes: ${Object.keys(R.EVENT_TRIGGERS).join(", ")}.` : v.triggerKind === "intervalo" ? `Minutos entre disparos, de 1 a ${R.INTERVAL_MAX}.` : "Cinco campos: minuto hora dia mês dia-da-semana. Ex.: 0 7 * * * = todo dia às 07:00.");
  const exprIn = textInput(v.expr, disabled, (x) => { v.expr = x; }, { label: "Expressão do gatilho", mono: true });
  add(exprIn.inp);
  const exprHint = h("span", { class: "z-field__hint" }, hintFor());
  const tzIn = textInput(v.timezone, disabled, (x) => { v.timezone = x; }, { label: "Fuso horário", mono: true });
  add(tzIn.inp);

  const modeRow = (label, name, modeKey, valKey, ph, hint, ownLabel) => {
    const inp = textInput(v[valKey], disabled, (x) => { v[valKey] = x; }, { label, placeholder: ph });
    add(inp.inp);
    const sync = () => { inp.el.hidden = v[modeKey] === "default"; };
    const sel = selectOf([{ value: "default", label: "Padrão global" }, { value: "own", label: ownLabel }], v[modeKey], disabled, (x) => { v[modeKey] = x; sync(); }, `${label}: padrão ou próprio`);
    add(sel.childNodes[0]);
    sync();
    return field(label, h("div", { class: "z-stack z-gap-2" }, sel, inp.el), { hint, name });
  };

  const enabledBox = add(h("input", { type: "checkbox", disabled }));
  enabledBox.checked = v.enabled;
  enabledBox.addEventListener("change", () => { v.enabled = !!enabledBox.checked; });

  const general = h("div", { class: "z-stack z-gap-2", role: "alert", "data-slot": "form-error" });
  const submit = add(button(editing ? "Salvar alterações" : "Criar rotina", { kind: "primary", type: "submit", small: false, disabled }));
  const showErrors = (map, text) => {
    for (const [k, el] of Object.entries(errEls)) setErr(el, map && map[k]);
    general.replaceChildren(...(text ? [alertBox("fail", "Não foi possível salvar", text)] : []));
  };

  const form = h("form", { class: "app-form z-stack z-gap-3", novalidate: true, "data-form": "routine", "aria-label": editing ? "Editar rotina" : "Nova rotina" },
    reg("name", field("Nome", nameIn.el, { name: "name", hint: editing ? "O nome não muda depois de criada." : "Letras minúsculas, dígitos, - e _ (2 a 60)." })),
    reg("description", field("Descrição", descIn, { name: "description" })),
    reg("owner", field("Dono", ownerSel, { name: "owner", hint: editing ? "O dono não muda depois de criada." : "servidor, ou o agente que a rotina serve." })),
    reg("action.kind", field("Ação", h("div", { class: "z-stack z-gap-2" }, actSel, actHint), { name: "action.kind", hint: editing ? "A ação não muda; só os parâmetros." : "Vocabulário fechado do servidor. Ações ainda não implementadas ficam desabilitadas." })),
    paramsSlot,
    reg("trigger.kind", field("Gatilho", trigSel, { name: "trigger.kind" })),
    reg("trigger.expr", field("Quando", exprIn.el, { name: "trigger.expr" })), exprHint,
    reg("trigger.timezone", field("Fuso horário", tzIn.el, { name: "trigger.timezone", hint: "Nome IANA. O cron e o limite do dia usam este fuso." })),
    h("div", { class: "z-field" }, h("label", { class: "z-check" }, enabledBox, h("span", null, editing ? "Ligada (desligada não dispara; pausar é outro botão)" : "Já nasce ligada"))),
    reg("max_retries", modeRow("Novas tentativas", "max_retries", "retriesMode", "retries", "0 a 3", "0 = nunca repete. Deploy e reinício de serviço nunca repetem sozinhos.", "Número próprio")),
    reg("retry_delays_min", modeRow("Esperas entre tentativas", "retry_delays_min", "delaysMode", "delays", "1, 5, 30", delayHint, "Esperas próprias")),
    reg("heartbeat_timeout_min", modeRow("Timeout sem batimento", "heartbeat_timeout_min", "timeoutMode", "timeout", "30", "Minutos sem sinal do runner até marcar o disparo como falho.", "Minutos próprios")),
    general, h("div", { class: "app-actions" }, submit));
  rebuildParams();

  form.addEventListener("submit", async (e) => {
    if (e && e.preventDefault) e.preventDefault();
    if (disabled) return;
    const paramErrors = prefixed(R.validateParams(pf.fields, pf.state, v.actionKind), "action.params.");
    const errors = { ...R.validateRoutineForm(v, { catalog: cat, names, editing }), ...paramErrors };
    showErrors(errors, "");
    if (Object.keys(errors).length) return;
    const params = R.paramsBody(pf.fields, pf.state);
    const body = editing ? R.routinePatchBody(routine, v, params) : R.routineCreateBody(v, params);
    if (editing && !Object.keys(body).length) { showErrors({}, "Nada mudou."); return; }
    await withBusy(submit, () => onSave(body, showErrors));
  });
  return { el: form, values: v, submit, controls, showErrors, knownFields: () => R.routineFieldNames(pf.fields) };
}

// ---------------------------------------------------------------- regras de execução

/** Formulário de uma regra (criar ou trocar a do mesmo tipo e escopo). Na edição o tipo fica fixo. */
export function ruleForm({ routineId, catalog, rule, kinds, disabled = false, onSave, onCancel }) {
  const cat = catalog || R.CATALOG_FALLBACK;
  const editing = !!rule;
  let kind = rule ? rule.kind : kinds[0];
  let enabled = rule ? rule.enabled : true;
  const errEls = {};
  const controls = [];
  const kindSel = selectOf(kinds.map((k) => ({ value: k, label: k })), kind, disabled || editing, (x) => { kind = x; rebuild(); }, "Tipo de regra");
  controls.push(kindSel.childNodes[0]);
  const kindHint = h("span", { class: "z-field__hint", "data-slot": "rule-hint" });
  const slot = h("div", { "data-slot": "rule-params" });
  let pf = null;
  const rebuild = () => {
    const spec = (cat.rules || {})[kind] || {};
    kindHint.textContent = spec.description || "";
    const fields = R.fieldsFromSchema(spec.params_schema);
    pf = paramsFields({ fields, params: rule && rule.kind === kind ? rule.params : {}, disabled, prefix: "params." });
    slot.replaceChildren(pf.el);
    for (const c of pf.controls) controls.push(c);
    for (const k of Object.keys(errEls)) if (k.startsWith("params")) delete errEls[k];
    Object.assign(errEls, pf.errs);
  };
  const kf = field("Tipo de regra", h("div", { class: "z-stack z-gap-2" }, kindSel, kindHint), { name: "kind" });
  errEls.kind = kf.err;
  const enBox = h("input", { type: "checkbox", disabled });
  enBox.checked = enabled;
  enBox.addEventListener("change", () => { enabled = !!enBox.checked; });
  controls.push(enBox);
  const general = h("div", { class: "z-stack z-gap-2", role: "alert", "data-slot": "form-error" });
  const submit = button(editing ? "Salvar regra" : "Adicionar regra", { kind: "primary", type: "submit", small: false, disabled });
  controls.push(submit);
  const showErrors = (map, text) => {
    for (const [k, el] of Object.entries(errEls)) setErr(el, map && map[k]);
    general.replaceChildren(...(text ? [alertBox("fail", "Não foi possível salvar a regra", text)] : []));
  };
  const form = h("form", { class: "app-form z-stack z-gap-3", novalidate: true, "data-form": "rule", "aria-label": editing ? `Editar regra ${kind}` : "Nova regra" },
    kf.wrap, slot,
    h("div", { class: "z-field" }, h("label", { class: "z-check" }, enBox, h("span", null, "Regra ligada (desligada não conta; vale a global, se houver)"))),
    general, h("div", { class: "app-actions" }, submit, onCancel ? button("Cancelar", { onclick: onCancel }) : null));
  rebuild();
  form.addEventListener("submit", async (e) => {
    if (e && e.preventDefault) e.preventDefault();
    if (disabled) return;
    const errors = prefixed(R.validateParams(pf.fields, pf.state, kind), "params.");
    showErrors(errors, "");
    if (Object.keys(errors).length) return;
    await withBusy(submit, () => onSave(R.ruleBody(routineId, kind, R.paramsBody(pf.fields, pf.state), enabled), showErrors));
  });
  return { el: form, submit, controls, showErrors, knownFields: () => ["kind", "routine_id", "enabled", "params", ...pf.fields.map((f) => `params.${f.name}`)] };
}

/**
 * Painel de regras de um escopo (`routineId` null = globais). Lista, edita, adiciona e remove.
 * ctx: { notify, reload }. deps: { api, confirm, access, catalog, onBlocked }.
 */
export function rulesPanel({ title, routineId, rules, catalog, access, ctx = {}, deps = {}, note }) {
  const kinds = R.ruleKinds(catalog);
  const notify = ctx.notify || (() => {});
  const reload = ctx.reload || (() => {});
  const confirm = deps.confirm || confirmDialog;
  const noticeSlot = h("div", { class: "z-stack z-gap-2", "data-slot": "rule-access", role: "status" });
  const block = (n) => noticeSlot.replaceChildren(...(n ? [alertBox("warn", n.title, n.text)] : []));
  const formSlot = h("div", { "data-slot": "rule-form" });
  const disabled = !access.allowed;

  const open = (rule) => {
    const f = ruleForm({ routineId, catalog, rule, kinds, disabled, onCancel: () => formSlot.replaceChildren(),
      onSave: async (body, showErrors) => {
        const known = f.knownFields();
        const r = await R.saveRule(body, { api: await apiOf(deps), known });
        if (r.ok) { notify("ok", "Regra salva", `${body.kind}${routineId == null ? " (global)" : ""}`); reload(); return; }
        const n = R.sessionNoticeFor(r);
        if (n) { block(n); for (const c of f.controls) c.setAttribute("disabled", ""); return; }
        showErrors(r.fields, r.text);
      } });
    formSlot.replaceChildren(h("h3", null, rule ? `Editar regra ${rule.kind}` : "Nova regra"), f.el);
  };
  const drop = (rule, btn) => withBusy(btn, async () => {
    const ok = await confirm({ title: `Remover a regra ${rule.kind}`, body: routineId == null ? "É uma regra global: vale para todas as rotinas sem regra própria deste tipo." : "A rotina volta a usar a regra global deste tipo, se houver.", confirmLabel: "Remover", danger: true });
    if (!ok) return;
    const r = await R.removeRule(rule.id, { api: await apiOf(deps) });
    if (r.ok) { notify("ok", r.already ? "A regra já tinha sido removida" : "Regra removida", rule.kind); reload(); return; }
    const n = R.sessionNoticeFor(r);
    if (n) { block(n); return; }
    notify("fail", "Não removeu", r.text);
  });

  const list = (rules || []).length ? h("ul", { class: "app-items", "data-slot": "rules" }, rules.map((x) => h("li", null,
    h("div", { class: "app-row" }, h("strong", { class: "app-mono" }, x.kind), flowState(x.enabled ? "ligada" : "desligada", null),
      h("span", { class: "app-sub app-grow" }, `por ${x.updated_by || x.created_by || "?"} ${agoText(x.updated_at || x.created_at)}`),
      button("Editar", { disabled, onclick: () => open(x) }), button("Remover", { kind: "danger", disabled, onclick: (e) => drop(x, e.currentTarget) })),
    h("span", { class: "app-sub app-break" }, R.ruleSummary(x)),
    x.description ? h("span", { class: "app-sub app-break" }, x.description) : null))) : empty(routineId == null ? "Nenhuma regra global." : "Nenhuma regra própria: o portão usa só as globais (e os padrões do servidor).");
  const notice = R.accessNotice(access.reason);
  block(notice);
  return panel({ title, meta: String((rules || []).length) }, note ? h("p", { class: "app-sub" }, note) : null, noticeSlot, list,
    kinds.length ? h("div", { class: "app-actions" }, button("Adicionar regra", { disabled, onclick: () => open(null) })) : h("p", { class: "app-sub" }, "Catálogo de regras indisponível: não dá para criar regras agora."), formSlot);
}

// ---------------------------------------------------------------- listas de leitura

/** Linha de um disparo: estado, decisão e motivo do portão, tentativa, job ligado, resultado. */
export function runItem(run) {
  const when = run.created_at;
  const parts = [`#${run.id}`, `previsto ${dateTimeText(run.scheduled_for)}`, run.attempt > 1 ? `tentativa ${run.attempt}` : "primeira tentativa"];
  if (run.failure_kind) parts.push(R.FAILURE_WORD[run.failure_kind] || run.failure_kind);
  return h("li", { "data-run": run.id },
    h("div", { class: "app-row" }, flowState(R.runWord(run.state), R.runTone(run.state)), h("span", { class: "app-sub" }, `${dateTimeText(when)} · ${agoText(when)}`),
      run.job_id ? h("a", { class: "app-link app-sub", href: "#/agentes/fila" }, `job #${run.job_id}`) : null, h("span", { class: "app-sub app-grow" }, parts.join(" · "))),
    run.decision ? h("span", { class: "app-sub app-break" }, `${R.DECISION_WORD[run.decision] || run.decision}${run.reason ? `: ${run.reason}` : ""}`) : (run.reason ? h("span", { class: "app-sub app-break" }, run.reason) : null),
    R.resultText(run) ? h("span", { class: "app-sub app-break" }, R.resultText(run)) : null);
}

/** Um evento da pipe: etapa, texto, severidade e quando. `routineName(id)` opcional. */
export function eventItem(e, routineName) {
  const tone = R.severityTone(e.severity);
  return h("li", { "data-event": e.id },
    h("div", { class: "app-row" }, flowState(R.eventWord(e.kind), tone), h("span", { class: "app-sub" }, `${dateTimeText(e.ts)} · ${agoText(e.ts)}`),
      routineName && e.routine_id != null ? h("a", { class: "app-link app-sub", href: `#/rotinas/${e.routine_id}` }, routineName(e.routine_id)) : null,
      e.job_id ? h("a", { class: "app-link app-sub", href: "#/agentes/fila" }, `job #${e.job_id}`) : null, e.agent ? h("span", { class: "app-sub" }, e.agent) : null,
      h("span", { class: "app-sub app-grow" }, `${R.stageOf(e.kind)} · ${R.SEVERITY_WORD[e.severity] || e.severity || ""}`)),
    e.message ? h("span", { class: "app-break" }, e.message) : null);
}

/** Linha do tempo: um bloco por disparo, com os passos em ordem (vencida → portão → job → execução → resultado). */
export function timelinePanel(events, runsById = new Map()) {
  const { groups, general } = R.timelineGroups(events);
  if (!groups.length && !general.length) return panel({ title: "Linha do tempo da pipe" }, empty("Nenhum evento registrado para esta rotina."));
  return panel({ title: "Linha do tempo da pipe", meta: String((events || []).length) },
    h("p", { class: "app-sub" }, `Etapas: ${R.STAGES.join(" → ")}. Os eventos só se acrescentam.`),
    groups.map((g) => {
      const run = runsById.get(g.run_id);
      return h("div", { class: "z-stack z-gap-2", "data-timeline-run": g.run_id },
        h("div", { class: "app-row" }, h("strong", null, `Disparo #${g.run_id}`), run ? flowState(R.runWord(run.state), R.runTone(run.state)) : null),
        h("ul", { class: "app-items" }, g.events.map((e) => eventItem(e))));
    }),
    general.length ? h("div", { class: "z-stack z-gap-2" }, h("strong", null, "Gerais (sem disparo)"), h("ul", { class: "app-items" }, general.map((e) => eventItem(e)))) : null);
}

/** Último disparo da rotina como status (ícone + cor + tempo). */
export function lastRunStatus(run) {
  if (!run) return status({ kind: "unknown", showAge: false, words: "ainda não disparou" });
  const at = run.ended_at || run.started_at || run.created_at;
  return status({ kind: R.runKind(run.state), at, words: R.runWord(run.state) });
}

/** Guia curto, recolhível. Texto estático. */
export function guide() {
  return h("details", { class: "app-kn-group", "data-slot": "guide" },
    h("summary", { class: "app-kn-head" }, h("strong", null, "Como funciona")),
    h("div", { class: "z-stack z-gap-2 app-guide-body" }, R.GUIDE.map((t) => h("p", { class: "app-sub" }, t))));
}

export { blockError };
