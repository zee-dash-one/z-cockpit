// Tela "Notificações": componentes de DOM (alertas, canais, configuração, regras, catálogo, guia). Tudo que vem da API entra por h()
// (texto, nunca markup). A lógica (validação, corpos, erros, chamadas) está em alerts-view.js. Não existe campo de segredo: só referência.
import { h } from "./dom.js";
import { panel, alertBox, empty, button, link, withBusy, confirmDialog } from "./ui.js";
import { flowState } from "./status-ui.js";
import { agoText, dateTimeText } from "./format.js";
import * as A from "./alerts-view.js";

let uid = 0;
const nid = (p) => `${p}-${(uid += 1)}`;
export const apiOf = async (deps) => deps.api || (await import("/cockpit/lib/cockpit-api.js")).api;

// ---------------------------------------------------------------- campos

/** Formulário com registro de erros por campo. `fld` cria o campo e registra o lugar do erro; `show` distribui o erro do servidor. */
function formKit() {
  const errs = new Map();
  const controls = [];
  const general = h("p", { class: "z-field__error", role: "alert", hidden: true });
  const fld = (name, label, control, hint) => {
    const err = h("span", { class: "z-field__error", id: nid("al-e"), hidden: true });
    errs.set(name, err);
    return h("div", { class: "z-field", "data-field": name }, h("label", { class: "z-field__label" }, label), control, hint ? h("span", { class: "z-field__hint" }, hint) : null, err);
  };
  const slot = (name) => { const err = h("span", { class: "z-field__error", id: nid("al-e"), hidden: true }); errs.set(name, err); return err; };
  const set = (el, msg) => { el.textContent = msg || ""; el.hidden = !msg; };
  const clear = () => { for (const e of errs.values()) set(e, ""); set(general, ""); };
  /** fields: { chave: msg }. O que não tem lugar na tela vai para o texto geral. */
  const show = (fields, text) => {
    clear();
    const loose = [];
    for (const [k, m] of Object.entries(fields || {})) { const e = errs.get(k); if (e) set(e, m); else loose.push(`${k}: ${m}`); }
    set(general, [text, ...loose].filter(Boolean).join("; "));
  };
  const reg = (c) => { controls.push(c); return c; };
  return { fld, slot, show, clear, general, controls, reg, errs };
}

function textInput(kit, value, disabled, { label, mono, placeholder } = {}) {
  const inp = h("input", { type: "text", disabled, "aria-label": label, placeholder, autocomplete: "off", spellcheck: "false", class: mono ? "app-mono" : undefined });
  inp.value = value;
  kit.reg(inp);
  return { el: h("span", { class: "z-input" }, inp), inp };
}

function selectOf(kit, options, value, disabled, label) {
  const sel = h("select", { disabled, "aria-label": label }, options.map(([v, t]) => h("option", { value: v }, t)));
  sel.value = value;
  kit.reg(sel);
  return { el: h("span", { class: "z-input z-select" }, sel), sel };
}

function check(kit, label, checked, disabled, onChange) {
  const inp = h("input", { type: "checkbox", disabled });
  inp.checked = !!checked;
  if (onChange) inp.addEventListener("change", () => onChange(inp.checked));
  kit.reg(inp);
  return { el: h("label", { class: "z-check" }, inp, h("span", null, label)), inp };
}

/** Grupo de caixas (uma por opção). value() devolve os marcados. */
function checkGroup(kit, options, selected, disabled) {
  const boxes = options.map(([v, t]) => ({ v, ...check(kit, t, selected.includes(v), disabled) }));
  return { el: h("div", { class: "app-actions", role: "group" }, boxes.map((b) => b.el)), value: () => boxes.filter((b) => b.inp.checked).map((b) => b.v) };
}

const submitRow = (kit, label, onSubmit, disabled) => h("div", { class: "app-actions" }, kit.reg(button(label, { kind: "primary", disabled, type: "button", onclick: (e) => withBusy(e.currentTarget, onSubmit) })));

// ---------------------------------------------------------------- alertas

const sevNode = (s) => flowState(A.severityWord(s), A.severityTone(s));

function deliveriesBlock(list, channels) {
  if (!list || !list.length) return h("p", { class: "app-sub", "data-slot": "deliveries" }, "Sem entregas: este alerta não foi para nenhum canal (só histórico e resumo diário), ou ainda não foi planejado.");
  return h("div", { class: "z-stack z-gap-1", "data-slot": "deliveries" },
    h("span", { class: "app-sub" }, "Entregas por canal. \"Enviada\" quer dizer que o provedor aceitou a mensagem; Telegram e e-mail não dizem se alguém leu."),
    h("ul", { class: "app-items" }, list.map((d) => { const ch = channels.get(d.channel_id); return h("li", { "data-delivery": d.id }, h("div", { class: "app-row" }, flowState(A.deliveryWord(d.state), A.deliveryTone(d.state)), h("span", { class: "app-sub app-break" }, A.deliveryText(d, ch ? ch.name : null)))); })));
}

/** Um alerta: severidade, estado, contagem, ocorrências, origem, ações e entregas. Texto hostil é só texto. */
export function alertItem({ alert: a, deliveries, channels, routineNames, access, onAct, open = false }) {
  const st = A.alertState(a);
  const off = !access.allowed;
  const ack = canActBtn("Ciente", A.canAck(a), off, () => onAct("ack", a), "primary");
  const ask = button("Chamar agente", { disabled: off, title: off ? "Só o hil com sessão local" : "Abre a conversa com o agente sobre este alerta", onclick: (e) => withBusy(e.currentTarget, () => onAct("agent", a)) });
  const dis = canActBtn("Dispensar", A.canDismiss(a), off, () => onAct("dismiss", a));
  return h("li", { "data-alert": a.id, id: `alerta-${a.id}` },
    h("div", { class: "app-row" }, sevNode(a.severity), h("strong", { class: "app-break" }, a.title), flowState(st.words, st.tone), h("span", { class: "app-sub" }, `${a.count || 1}x`), a.oneshot ? h("span", { class: "app-sub" }, "evento único") : null),
    a.summary ? h("span", { class: "app-break" }, a.summary) : null,
    h("div", { class: "app-row" }, h("span", { class: "app-sub" }, `primeira: ${dateTimeText(a.first_at)}`), h("span", { class: "app-sub" }, `última: ${dateTimeText(a.last_at)} (${agoText(a.last_at)})`), h("span", { class: "app-sub" }, A.remindersText(a))),
    h("span", { class: "app-sub app-break" }, A.originText(a, routineNames)),
    a.state === "resolvido" && a.resolved_at ? h("span", { class: "app-sub app-break" }, `resolvido ${agoText(a.resolved_at)}${a.resolved_reason ? `: ${a.resolved_reason}` : ""}`) : null,
    a.acked_at ? h("span", { class: "app-sub" }, `Ciente de ${a.acked_by || "?"} ${agoText(a.acked_at)}`) : null,
    a.dismissed_at ? h("span", { class: "app-sub" }, `dispensado por ${a.dismissed_by || "?"} ${agoText(a.dismissed_at)}; some do sininho e é apagado 90 dias depois`) : null,
    h("div", { class: "app-actions", "data-slot": "actions" }, ack, ask, dis),
    h("details", { class: "app-kn-group", open: open || undefined, "data-slot": "alert-more" }, h("summary", { class: "app-kn-head" }, h("strong", null, `Entregas (${(deliveries || []).length})`)), h("div", { class: "app-guide-body" }, deliveriesBlock(deliveries, channels))));
}

function canActBtn(label, can, off, fn, kind = "") {
  return button(label, { kind, disabled: off || !can, title: off ? "Só o hil com sessão local" : !can ? (label === "Ciente" ? "Só alerta aberto recebe Ciente" : "Já dispensado") : undefined, onclick: (e) => withBusy(e.currentTarget, fn) });
}

/** Estado vazio de verdade: o que é alerta, reaviso, sem escalada e o que falta ligar. */
export function emptyAlerts(clock, hasAny) {
  const n = A.clockNote(clock);
  return panel({ title: hasAny ? "Nenhum alerta com esses filtros" : "Nenhum alerta ainda" },
    h("p", null, "Alerta é um aviso do cockpit sobre algo que pede atenção: uma rotina que falhou, o relógio parado, uma cota perto do fim. Ele abre quando a condição aparece e resolve sozinho quando ela acaba."),
    h("p", { class: "app-sub" }, "Reaviso: enquanto estiver aberto, o cockpit lembra de novo (aviso a cada 24 h, crítico a cada 4 h, configurável). Sem escalada: o lembrete vai pelos mesmos canais de quando o alerta abriu."),
    alertBox(n.kind === "ok" ? "info" : "warn", "Relógio e entrega", `${n.text} A entrega para Telegram e e-mail é um passo separado (\`python -m server.notify --deliver\`) que o Hil ainda precisa ligar.`, { role: "status" }));
}

// ---------------------------------------------------------------- canais

export function channelForm({ channel, kind, names, disabled, onSave, saveLabel }) {
  const kit = formKit();
  const v = A.formFromChannel(channel, kind);
  const isNew = !channel;
  const rows = [];
  const name = textInput(kit, v.name, disabled, { label: "Nome", mono: true, placeholder: "meu-telegram" });
  const ref = textInput(kit, v.secret_ref, disabled, { label: "Referência do segredo", mono: true, placeholder: A.SECRET_REF_EXAMPLE });
  rows.push(kit.fld("name", "Nome", name.el, "2 a 40 caracteres: minúsculas, dígitos, - e _"));
  const cfg = {};
  if (v.kind === "telegram") {
    cfg.chat_id = textInput(kit, v.chat_id, disabled, { label: "chat_id", mono: true, placeholder: "-100123" });
    rows.push(kit.fld("chat_id", "Chat (chat_id)", cfg.chat_id.el, "Número (pode ser negativo) ou @canal."));
  } else {
    for (const [k, label, hint] of [["para", "Para", "Endereço que recebe."], ["de", "De", "Endereço remetente."], ["smtp_host", "Servidor SMTP", ""], ["smtp_porta", "Porta SMTP", "1 a 65535 (465 ssl, 587 starttls)."], ["smtp_usuario", "Usuário SMTP", "A senha NÃO vai aqui: fica no cofre ou no arquivo do servidor."]]) {
      cfg[k] = textInput(kit, v[k], disabled, { label, mono: true });
      rows.push(kit.fld(k, label, cfg[k].el, hint));
    }
    cfg.tls = selectOf(kit, [["ssl", "ssl (direto)"], ["starttls", "starttls"]], v.tls, disabled, "Criptografia");
    rows.push(kit.fld("tls", "Criptografia", cfg.tls.el));
  }
  rows.push(kit.fld("secret_ref", "Referência do segredo", ref.el, "É só o endereço do segredo. O cockpit nunca pede, guarda nem mostra o valor. z-vault://<ns>/<env>/<CHAVE> lê do cofre, que precisa estar aberto na hora do envio. z-file://<ns>/<env>/<CHAVE> lê de um arquivo do servidor que só o cockpit abre."));
  const collect = () => { const o = { ...v, name: name.inp.value, secret_ref: ref.inp.value }; for (const [k, c] of Object.entries(cfg)) o[k] = c.inp ? c.inp.value : c.sel.value; return o; };
  const submit = async () => {
    const cur = collect();
    const res = A.validateChannelForm(cur, { names, selfName: channel ? channel.name : null });
    if (!res.ok) { kit.show(res.errors, "Corrija os campos marcados."); return; }
    kit.clear();
    await onSave(cur, (fields, text) => kit.show(fields, text));
  };
  const el = h("div", { class: "z-stack z-gap-3", "data-slot": "channel-form" }, ...rows, kit.general, submitRow(kit, saveLabel || (isNew ? "Criar canal (nasce desligado)" : "Salvar"), submit, disabled));
  return { el, controls: kit.controls, collect };
}

function channelCard({ ch, deliveries, names, access, ctx, deps, onBlock }) {
  const off = !access.allowed;
  const sin = ch.kind === "sininho";
  const act = (fn, title) => async () => {
    const res = await fn();
    if (res.ok) { ctx.notify("ok", title, ch.name); ctx.reload(); return; }
    const n = A.sessionNoticeFor(res);
    if (n) { onBlock(n); return; }
    ctx.notify("fail", "Não deu certo", res.text);
  };
  const toggle = button(ch.enabled ? "Desligar" : "Ligar", { disabled: off || sin, title: sin ? "O sininho fica sempre ligado" : undefined, onclick: (e) => withBusy(e.currentTarget, act(async () => A.patchChannel(ch.id, { enabled: !ch.enabled }, await deps()), ch.enabled ? "Canal desligado" : "Canal ligado")) });
  const test = button("Testar", { disabled: off, title: "Enfileira uma mensagem de teste (a entrega é do passo de entrega)", onclick: (e) => withBusy(e.currentTarget, act(async () => A.testChannel(ch.id, await deps()), "Teste enfileirado")) });
  const hints = A.enableHints(ch, deliveries);
  const edit = sin ? null : channelForm({ channel: ch, names, disabled: off, onSave: async (cur, showErrors) => {
    const body = A.channelPatchBody(ch, cur);
    if (!body) { ctx.notify("info", "Nada mudou", ch.name); return; }
    const res = await A.patchChannel(ch.id, body, { ...(await deps()), known: A.CHANNEL_KNOWN });
    if (res.ok) { ctx.notify("ok", "Canal salvo", ch.name); ctx.reload(); return; }
    const n = A.sessionNoticeFor(res);
    if (n) { onBlock(n); return; }
    showErrors(res.fields, res.text);
  } });
  return h("li", { "data-channel": ch.id },
    h("div", { class: "app-row" }, h("strong", { class: "app-mono app-break" }, ch.name), h("span", { class: "app-sub" }, A.CHANNEL_KIND_WORD[ch.kind] || ch.kind), flowState(ch.enabled ? "ligado" : "desligado", ch.enabled ? null : "warn")),
    ...A.configLines(ch).map((t) => h("span", { class: "app-sub app-break" }, t)),
    ch.secret_ref ? h("span", { class: "app-sub app-break" }, `segredo (${ch.secret_ref.startsWith("z-file://") ? "arquivo do servidor" : "cofre"}): ${ch.secret_ref}`) : null,
    sin ? h("span", { class: "app-sub" }, "O sininho existe sempre: não se edita, não se desliga e não se apaga.") : null,
    ...hints.map((t) => alertBox("info", "Para ligar", t)),
    h("div", { class: "app-actions", "data-slot": "channel-actions" }, test, toggle),
    edit ? h("details", { class: "app-kn-group" }, h("summary", { class: "app-kn-head" }, h("strong", null, "Editar")), h("div", { class: "app-guide-body" }, edit.el)) : null);
}

export function channelsPanel({ channels, deliveries, access, ctx }) {
  const slot = h("div", { class: "z-stack z-gap-2", "data-slot": "channels-access", role: "status" });
  const onBlock = (n) => slot.replaceChildren(alertBox("warn", n.title, n.text));
  const deps = async () => ({ api: await apiOf({}) });
  const names = channels.map((c) => c.name);
  const newKind = { v: "telegram" };
  const holder = h("div", { "data-slot": "new-channel-form" });
  const draw = () => { const f = channelForm({ channel: null, kind: newKind.v, names, disabled: !access.allowed, onSave: async (cur, showErrors) => {
    const res = await A.createChannel(A.channelCreateBody(cur), { ...(await deps()), known: A.CHANNEL_KNOWN });
    if (res.ok) { ctx.notify("ok", "Canal criado, desligado", cur.name); ctx.reload(); return; }
    const n = A.sessionNoticeFor(res);
    if (n) { onBlock(n); for (const c of f.controls) c.setAttribute("disabled", ""); return; }
    showErrors(res.fields, res.text);
  } }); holder.replaceChildren(f.el); };
  const kit = formKit();
  const kindSel = selectOf(kit, [["telegram", "Telegram"], ["email", "E-mail"]], "telegram", !access.allowed, "Tipo do canal");
  kindSel.sel.addEventListener("change", () => { newKind.v = kindSel.sel.value; draw(); });
  draw();
  const sorted = [...channels].sort((a, b) => (a.kind === "sininho" ? -1 : 0) - (b.kind === "sininho" ? -1 : 0) || a.id - b.id);
  return [
    slot,
    panel({ title: "Canais", meta: String(channels.length) }, channels.length ? h("ul", { class: "app-items", "data-slot": "channels" }, sorted.map((ch) => channelCard({ ch, deliveries: deliveries || [], names, access, ctx, deps, onBlock }))) : empty("Nenhum canal."),
      h("p", { class: "app-sub" }, "Apagar canal ainda não existe na API (não há DELETE em alert-channels): para tirar um canal de uso, desligue. O sininho nunca se apaga.")),
    h("details", { class: "app-kn-group", "data-slot": "new-channel" }, h("summary", { class: "app-kn-head" }, h("strong", null, "Novo canal (Telegram ou e-mail)")),
      h("div", { class: "z-stack z-gap-3 app-guide-body" },
        alertBox("info", "Canal externo nasce desligado", "Depois de criar: guarde o segredo no cofre (token do bot ou senha SMTP) na chave que a referência aponta, clique em Testar, confirme que chegou e então Ligue. A mensagem sai pelo passo de entrega, que o Hil precisa ligar. Esta tela nunca pede nem mostra o segredo."),
        h("div", { class: "z-field" }, h("label", { class: "z-field__label" }, "Tipo"), kindSel.el), holder)),
  ];
}

// ---------------------------------------------------------------- configuração

/** Cartão de uma chave de configuração. `build(kit)` monta os campos e devolve { nodes, validate() -> { ok, errors, body } }. */
function settingsCard({ title, note, access, ctx, build, open = false, slotName }) {
  const kit = formKit();
  const built = build(kit);
  const slot = h("div", { class: "z-stack z-gap-2", role: "status" });
  const save = async () => {
    const res = built.validate();
    if (!res.ok) { kit.show(res.errors, "Corrija os campos marcados."); return; }
    kit.clear();
    const r = await A.saveSettings(res.body, { api: await apiOf({}), known: null });
    if (r.ok) { ctx.notify("ok", "Configuração salva", title); ctx.reload(); return; }
    const n = A.sessionNoticeFor(r);
    if (n) { slot.replaceChildren(alertBox("warn", n.title, n.text)); for (const c of kit.controls) c.setAttribute("disabled", ""); return; }
    kit.show(r.fields, r.text);
  };
  return h("details", { class: "app-kn-group", open: open || undefined, "data-slot": slotName }, h("summary", { class: "app-kn-head" }, h("strong", null, title)),
    h("div", { class: "z-stack z-gap-3 app-guide-body" }, note ? h("p", { class: "app-sub" }, note) : null, ...built.nodes(kit), kit.general, slot, submitRow(kit, "Salvar", save, !access.allowed)));
}

/** Horas ou "nunca" (null explícito). */
function hoursControl(kit, st, disabled, label) {
  const inp = textInput(kit, st.n, disabled, { label, placeholder: "horas" });
  const never = check(kit, "nunca (sem reaviso)", st.never, disabled, (c) => { inp.inp.disabled = c || disabled; });
  inp.inp.disabled = st.never || disabled;
  return { el: h("div", { class: "app-row" }, inp.el, never.el), value: () => ({ never: never.inp.checked, n: inp.inp.value }) };
}

function reavisoCard(eff, defaults, kinds, props) {
  const kindEntries = Object.keys(kinds || {}).sort().map((k) => [k, `${k} (${A.kindLabel(k, kinds)})`]);
  return settingsCard({ ...props, title: "Reaviso", slotName: "settings-reaviso", note: `Horas entre reavisos enquanto o alerta está aberto (1 a 168), ou "nunca". Info nunca reavisa. O tipo vence a severidade. Padrão: aviso ${defaults.aviso} h, crítico ${defaults.critico} h. Sem escalada: o reaviso usa só os canais de quando o alerta abriu.`,
    build: (kit) => {
      const v = A.reavisoFromSettings(eff);
      const dis = !props.access.allowed;
      const sev = { aviso: hoursControl(kit, v.aviso, dis, "Reaviso do aviso (h)"), critico: hoursControl(kit, v.critico, dis, "Reaviso do crítico (h)") };
      const rowsBox = h("div", { class: "z-stack z-gap-2", "data-slot": "por-tipo" });
      const rows = [];
      const addRow = (r) => {
        const idx = rows.length;
        const sel = selectOf(kit, [["", "(escolha o tipo)"], ...kindEntries], r.kind, dis, "Tipo de alerta");
        const hrs = hoursControl(kit, r, dis, "Horas do tipo");
        const entry = { sel, hrs, removed: false };
        const del = kit.reg(button("Tirar", { disabled: dis, onclick: () => { entry.removed = true; box.remove(); } }));
        const box = h("div", { class: "z-stack z-gap-1", "data-por-tipo": idx }, kit.fld(`reaviso.por_tipo.${idx}`, `Tipo ${idx + 1}`, h("div", { class: "app-row" }, sel.el, hrs.el, del)));
        rows.push(entry);
        rowsBox.appendChild(box);
      };
      v.por_tipo.forEach(addRow);
      const add = kit.reg(button("Adicionar tipo", { disabled: dis, onclick: () => addRow({ kind: "", never: false, n: "24" }) }));
      return {
        nodes: () => [kit.fld("reaviso.aviso", "Aviso", sev.aviso.el), kit.fld("reaviso.critico", "Crítico", sev.critico.el), h("span", { class: "app-sub" }, "Por tipo (vence a severidade):"), rowsBox, h("div", { class: "app-actions" }, add)],
        validate: () => {
          const live = rows.filter((r) => !r.removed);
          const res = A.validateReaviso({ aviso: sev.aviso.value(), critico: sev.critico.value(), por_tipo: live.map((r) => ({ kind: r.sel.sel.value, ...r.hrs.value() })) }, Object.keys(kinds || {}));
          // as linhas mantêm o índice original no DOM; remapeia os erros para o índice visível
          const idxOf = rows.map((r, i) => [r, i]).filter(([r]) => !r.removed).map(([, i]) => i);
          const errors = {};
          for (const [k, m] of Object.entries(res.errors)) { const mm = /^reaviso\.por_tipo\.(\d+)$/.exec(k); errors[mm ? `reaviso.por_tipo.${idxOf[Number(mm[1])]}` : k] = m; }
          return { ...res, errors };
        } };
    } });
}

function noturnoCard(eff, props) {
  return settingsCard({ ...props, title: "Silêncio noturno", slotName: "settings-noturno", note: "Nos canais marcados só alerta crítico sai dentro da janela; o resto é adiado para o fim do silêncio. Padrão: Telegram, 22:00 às 06:00, fuso America/Sao_Paulo.",
    build: (kit) => {
      const v = A.noturnoFromSettings(eff);
      const dis = !props.access.allowed;
      const on = check(kit, "Silêncio noturno ligado", v.ligado, dis);
      const ini = textInput(kit, v.inicio, dis, { label: "Início", mono: true, placeholder: "22:00" });
      const fim = textInput(kit, v.fim, dis, { label: "Fim", mono: true, placeholder: "06:00" });
      const fuso = textInput(kit, v.fuso, dis, { label: "Fuso", mono: true });
      const canais = checkGroup(kit, [["telegram", "Telegram"], ["email", "E-mail"]], v.canais, dis);
      return { nodes: () => [on.el, kit.fld("silencio_noturno.inicio", "Início (HH:MM)", ini.el), kit.fld("silencio_noturno.fim", "Fim (HH:MM)", fim.el), kit.fld("silencio_noturno.fuso", "Fuso horário", fuso.el), kit.fld("silencio_noturno.canais", "Canais silenciados", canais.el)],
        validate: () => A.validateNoturno({ ligado: on.inp.checked, inicio: ini.inp.value, fim: fim.inp.value, fuso: fuso.inp.value, canais: canais.value() }) };
    } });
}

function silenciosCard(eff, kinds, routines, props) {
  const now = Date.now();
  const kindEntries = Object.keys(kinds || {}).sort().map((k) => [k, `${k} (${A.kindLabel(k, kinds)})`]);
  return settingsCard({ ...props, title: "Silêncio por tipo ou rotina", slotName: "settings-silencios", note: `Canais externos ficam calados para o tipo ou a rotina até a hora marcada, no MÁXIMO ${A.SILENCE_MAX_H} h a partir de agora (limite de segurança do servidor). O sininho continua. Silêncio vencido some sozinho.`,
    build: (kit) => {
      const dis = !props.access.allowed;
      const box = h("div", { class: "z-stack z-gap-2", "data-slot": "silencios" });
      const rows = [];
      const add = (it) => {
        const idx = rows.length;
        const fixed = !!it.ate;
        const alvo = selectOf(kit, [["tipo", "tipo de alerta"], ["rotina", "rotina"]], it.rotina_id != null ? "rotina" : "tipo", dis || fixed, "Alvo");
        const tipo = selectOf(kit, [["", "(escolha)"], ...kindEntries], it.tipo || "", dis || fixed, "Tipo");
        const rot = selectOf(kit, [["", "(escolha)"], ...routines.map((r) => [String(r.id), r.name])], it.rotina_id != null ? String(it.rotina_id) : "", dis || fixed, "Rotina");
        const horas = textInput(kit, it.horas, dis, { label: `Duração em horas (até ${A.SILENCE_MAX_H})`, placeholder: `horas, até ${A.SILENCE_MAX_H}` });
        const entry = { it, alvo, tipo, rot, horas, removed: false };
        const del = kit.reg(button("Tirar", { disabled: dis, onclick: () => { entry.removed = true; row.remove(); } }));
        const row = h("div", { class: "z-stack z-gap-1", "data-silencio": idx },
          kit.fld(`silencios.itens.${idx}.tipo`, `Silêncio ${idx + 1}`, h("div", { class: "app-row" }, alvo.el, tipo.el, rot.el, fixed ? h("span", { class: "app-sub" }, `até ${dateTimeText(it.ate)} (${A.silenceLeft(it, now)})`) : horas.el, del)),
          kit.slot(`silencios.itens.${idx}.ate`), kit.slot(`silencios.itens.${idx}.rotina_id`), kit.slot(`silencios.itens.${idx}.alvo`));
        rows.push(entry);
        box.appendChild(row);
      };
      A.silenciosFromSettings(eff).forEach(add);
      const addBtn = kit.reg(button("Adicionar silêncio", { disabled: dis, onclick: () => add(A.emptySilencio()) }));
      return { nodes: () => [box, h("div", { class: "app-actions" }, addBtn)],
        validate: () => {
          const live = rows.map((r, i) => ({ r, i })).filter(({ r }) => !r.removed);
          const items = live.map(({ r }) => ({ tipo: r.alvo.sel.value === "tipo" ? r.tipo.sel.value : null, rotina_id: r.alvo.sel.value === "rotina" ? (r.rot.sel.value === "" ? "" : Number(r.rot.sel.value)) : null, ate: r.it.ate, horas: r.horas.inp.value }));
          const res = A.validateSilencios(items, { kinds: Object.keys(kinds || {}), routineIds: routines.map((x) => x.id), now: Date.now() });
          const errors = {};
          for (const [k, m] of Object.entries(res.errors)) { const mm = /^silencios\.itens\.(\d+)\.(.+)$/.exec(k); errors[mm ? `silencios.itens.${live[Number(mm[1])].i}.${mm[2]}` : k] = m; }
          return { ...res, errors };
        } };
    } });
}

function windowsCard(eff, props) {
  return settingsCard({ ...props, title: "Janelas de cota que alertam", slotName: "settings-quota-windows", note: "Quais janelas de cota abrem alerta, por padrão e por provedor (as janelas de 1 min e 30 min nunca alertam). Padrão: semanal e mensal; OpenRouter diária.",
    build: (kit) => {
      const v = A.windowsFromSettings(eff);
      const dis = !props.access.allowed;
      const pad = checkGroup(kit, A.WINDOWS.map(([k, t]) => [k, t]), v.padrao, dis);
      const box = h("div", { class: "z-stack z-gap-2", "data-slot": "por-provedor" });
      const rows = [];
      const add = (r) => {
        const idx = rows.length;
        const prov = textInput(kit, r.provedor, dis, { label: "Provedor", mono: true, placeholder: "openrouter" });
        const jan = checkGroup(kit, A.WINDOWS, r.janelas, dis);
        const entry = { prov, jan, removed: false };
        const del = kit.reg(button("Tirar", { disabled: dis, onclick: () => { entry.removed = true; row.remove(); } }));
        const row = h("div", { "data-provedor": idx }, kit.fld(`quota_alert_windows.por_provedor.${idx}`, `Provedor ${idx + 1}`, h("div", { class: "app-row" }, prov.el, jan.el, del)));
        rows.push(entry);
        box.appendChild(row);
      };
      v.por_provedor.forEach(add);
      const addBtn = kit.reg(button("Adicionar provedor", { disabled: dis, onclick: () => add({ provedor: "", janelas: ["daily"] }) }));
      return { nodes: () => [h("span", { class: "app-sub" }, "Padrão (todo provedor):"), pad.el, h("span", { class: "app-sub" }, "Por provedor (substitui o padrão):"), box, h("div", { class: "app-actions" }, addBtn)],
        validate: () => {
          const live = rows.map((r, i) => ({ r, i })).filter(({ r }) => !r.removed);
          const res = A.validateWindows({ padrao: pad.value(), por_provedor: live.map(({ r }) => ({ provedor: r.prov.inp.value, janelas: r.jan.value() })) });
          const errors = {};
          for (const [k, m] of Object.entries(res.errors)) { const mm = /^quota_alert_windows\.por_provedor\.(\d+)$/.exec(k); errors[mm ? `quota_alert_windows.por_provedor.${live[Number(mm[1])].i}` : k] = m; }
          return { ...res, errors };
        } };
    } });
}

function intsCard(key, eff, defaults, props) {
  const g = A.INT_GROUPS[key];
  if (!g) return null;
  defaults = defaults || {};
  eff = eff || {};
  return settingsCard({ ...props, title: g.title, slotName: `settings-${key}`, note: `${g.note} Padrão: ${g.fields.map(([f, l]) => `${l} ${defaults[f] ?? "?"}`).join("; ")}.`,
    build: (kit) => {
      const v = A.intsFromSettings(key, eff);
      const dis = !props.access.allowed;
      const inputs = Object.fromEntries(g.fields.map(([f, label]) => [f, textInput(kit, v[f], dis, { label, mono: true })]));
      return { nodes: () => g.fields.map(([f, label, min, max]) => kit.fld(`${key}.${f}`, label, inputs[f].el, `${min} a ${max}`)),
        validate: () => A.validateInts(key, Object.fromEntries(g.fields.map(([f]) => [f, inputs[f].inp.value]))) };
    } });
}

function resumoCard(eff, props) {
  return settingsCard({ ...props, title: "Resumo diário", slotName: "settings-resumo", note: "Tipos de canal que recebem o resumo das 7h. Padrão: sininho e e-mail.",
    build: (kit) => {
      const grp = checkGroup(kit, [["sininho", "sininho"], ["telegram", "Telegram"], ["email", "e-mail"]], eff.canais || [], !props.access.allowed);
      return { nodes: () => [kit.fld("resumo_diario.canais", "Canais do resumo", grp.el)], validate: () => ({ ok: true, errors: {}, body: A.resumoBody(grp.value()) }) };
    } });
}

/** Valores que a tela só mostra (a API tem, a edição ficou de fora desta parte). */
function readOnlyCard(eff) {
  const conta = eff.quota_contas && eff.quota_contas.provedores ? Object.keys(eff.quota_contas.provedores) : [];
  const e = eff.entrega || {};
  const lines = [`Contas de cota por provedor: ${conta.length ? conta.join(", ") : "nenhuma cadastrada"}.`,
    `Entrega: até ${e.max_tentativas ?? "?"} tentativa(s), esperas ${(e.esperas_min || []).join(", ")} min, timeout ${e.timeout_s ?? "?"} s, insiste por até ${e.insistir_h ?? "?"} h se a mensagem não saiu, lote ${e.lote ?? "?"}.`,
    `Link das mensagens: ${e.link_base ? e.link_base : "não configurado (mensagens saem sem o link \"abrir no cockpit\")"}.`];
  return panel({ title: "Só leitura", meta: "edição fora desta tela" }, h("ul", { class: "app-items", "data-slot": "settings-readonly" }, lines.map((t) => h("li", null, h("span", { class: "app-sub app-break" }, t)))));
}

/** A faixa de cota não é mais daqui: é a régua única do usuário. */
function quotaBandNote() {
  return h("p", { class: "app-sub", "data-slot": "quota-band-note" }, "A faixa de cota (aviso e crítico) agora é a da régua única, em ", link("/cockpit/config/", "Configuração › Faixas"), ".");
}

export function settingsPanels({ settings, kinds, routines, access, ctx }) {
  const eff = (settings && settings.effective) || {};
  const def = (settings && settings.defaults) || {};
  const props = { access, ctx };
  return [
    quotaBandNote(),
    reavisoCard(eff.reaviso || {}, def.reaviso || {}, kinds, { ...props, open: true }),
    noturnoCard(eff.silencio_noturno || {}, props),
    silenciosCard(eff.silencios || {}, kinds, routines, props),
    windowsCard(eff.quota_alert_windows || {}, props),
    intsCard("tarefas", eff.tarefas, def.tarefas, props),
    intsCard("prazos", eff.prazos, def.prazos, props),
    resumoCard(eff.resumo_diario || {}, props),
    readOnlyCard(eff),
  ].filter(Boolean);
}

// ---------------------------------------------------------------- regras de aviso

function ruleForm({ rule, catalog, channels, routines, disabled, onSave }) {
  const kit = formKit();
  const v = A.ruleFromRule(rule);
  const ko = A.kindOptions(catalog.kinds);
  const name = textInput(kit, v.name, disabled, { label: "Nome" });
  const sev = selectOf(kit, [["", "qualquer severidade"], ...A.SEVERITIES.map((s) => [s, A.severityWord(s)])], v.severity, disabled, "Severidade");
  const kind = selectOf(kit, [["", "qualquer tipo"], ...ko.prefixes.map((p) => [p, `${p} (grupo)`]), ...ko.exact.map((k) => [k, `${k} (${A.kindLabel(k, catalog.kinds)})`])], v.kind, disabled, "Tipo");
  const rot = selectOf(kit, [["", "qualquer rotina"], ...routines.map((r) => [String(r.id), r.name])], v.routine_id, disabled, "Rotina");
  const agent = selectOf(kit, [["", "qualquer agente"], ...A.agentChoices().map((a) => [a, a])], v.agent, disabled, "Agente");
  const proj = textInput(kit, v.project, disabled, { label: "Projeto", mono: true, placeholder: "(qualquer; slug do projeto)" });
  const chan = checkGroup(kit, channels.map((c) => [c.id, `${c.name}${c.enabled ? "" : " (desligado)"}`]), v.channels, disabled);
  const on = check(kit, "Regra ligada", v.enabled, disabled);
  const collect = () => ({ name: name.inp.value, severity: sev.sel.value, kind: kind.sel.value, routine_id: rot.sel.value, agent: agent.sel.value, project: proj.inp.value, channels: chan.value(), enabled: on.inp.checked });
  const submit = async () => {
    const cur = collect();
    const res = A.validateRuleForm(cur, { kinds: ko.exact, prefixes: ko.prefixes, channelIds: channels.map((c) => c.id), routineIds: routines.map((r) => r.id) });
    if (!res.ok) { kit.show(res.errors, "Corrija os campos marcados."); return; }
    kit.clear();
    await onSave(cur, (f, t) => kit.show(f, t));
  };
  const el = h("div", { class: "z-stack z-gap-3", "data-slot": "rule-form" },
    kit.fld("name", "Nome (opcional)", name.el), kit.fld("severity", "Casa com a severidade", sev.el), kit.fld("kind", "Casa com o tipo", kind.el, "Exato do catálogo ou um grupo (cota.*)."),
    kit.fld("routine_id", "Casa com a rotina", rot.el), kit.fld("agent", "Casa com o agente", agent.el), kit.fld("project", "Casa com o projeto", proj.el),
    kit.fld("channels", "Canais de destino", chan.el, "Nenhum canal marcado = só histórico (escolha explícita, nada é enviado)."), on.el, kit.general,
    submitRow(kit, rule ? "Salvar regra" : "Criar regra", submit, disabled));
  return { el, controls: kit.controls };
}

export function rulesPanel({ rules, catalog, channels, routines, access, ctx }) {
  const slot = h("div", { class: "z-stack z-gap-2", "data-slot": "rules-access", role: "status" });
  const onBlock = (n) => slot.replaceChildren(alertBox("warn", n.title, n.text));
  const cn = new Map(channels.map((c) => [c.id, c.name]));
  const rn = new Map(routines.map((r) => [r.id, r.name]));
  const dis = !access.allowed;
  const deps = async () => ({ api: await apiOf({}) });
  const known = ["name", "severity", "kind", "routine_id", "agent", "project", "channels", "enabled"];
  const run = async (fn, title, f, controls) => {
    const res = await fn();
    if (res.ok) { ctx.notify("ok", title, ""); ctx.reload(); return; }
    const n = A.sessionNoticeFor(res);
    if (n) { onBlock(n); if (controls) for (const c of controls) c.setAttribute("disabled", ""); return; }
    if (f) f(res.fields, res.text); else ctx.notify("fail", "Não deu certo", res.text);
  };
  const sorted = [...rules].sort((a, b) => b.specificity - a.specificity || a.id - b.id);
  const item = (r) => {
    const s = A.ruleSummary(r, cn, rn);
    const form = ruleForm({ rule: r, catalog, channels, routines, disabled: dis, onSave: async (cur, show) => {
      const body = A.rulePatchBody(r, cur);
      if (!body) { ctx.notify("info", "Nada mudou", r.name || `regra ${r.id}`); return; }
      await run(async () => A.patchRule(r.id, body, { ...(await deps()), known }), "Regra salva", show, form.controls);
    } });
    const del = button("Apagar", { kind: "danger", disabled: dis, onclick: async (e) => {
      const ok = await confirmDialog({ title: `Apagar a regra ${r.name || r.id}`, body: "Os alertas que ela cobria voltam ao padrão global. Alertas já abertos mantêm os canais de quando abriram.", confirmLabel: "Apagar", danger: true });
      if (ok) await withBusy(e.currentTarget, () => run(async () => A.deleteRule(r.id, await deps()), "Regra apagada"));
    } });
    return h("li", { "data-rule": r.id },
      h("div", { class: "app-row" }, h("strong", { class: "app-break" }, r.name || `regra ${r.id}`), flowState(r.enabled ? "ligada" : "desligada", r.enabled ? null : "warn")),
      h("span", { class: "app-sub app-break" }, `Casa: ${s.when}`), h("span", { class: "app-sub app-break" }, `Vai para: ${s.to}`),
      h("div", { class: "app-actions" }, del),
      h("details", { class: "app-kn-group" }, h("summary", { class: "app-kn-head" }, h("strong", null, "Editar")), h("div", { class: "app-guide-body" }, form.el)));
  };
  const nf = ruleForm({ rule: null, catalog, channels, routines, disabled: dis, onSave: async (cur, show) => {
    await run(async () => A.createRule(A.ruleBody(cur), { ...(await deps()), known }), "Regra criada", show, nf.controls);
  } });
  const withSpec = sorted.map((r) => ({ ...r, specificity: A.ruleSummary(r, cn, rn).specificity }));
  return [
    slot,
    panel({ title: "Regras de aviso", meta: String(rules.length) },
      h("p", { class: "app-sub" }, "Cada regra casa por severidade, tipo, rotina, agente e projeto (vazio = qualquer) e diz para quais canais o alerta vai. Vence a regra mais específica; empate, a de menor número. Sem regra que case, vale o padrão global: info nenhum canal (histórico e resumo), aviso sininho, crítico sininho e Telegram."),
      rules.length ? h("ul", { class: "app-items", "data-slot": "rules" }, withSpec.map(item)) : empty("Nenhuma regra: vale só o padrão global.")),
    h("details", { class: "app-kn-group", "data-slot": "new-rule" }, h("summary", { class: "app-kn-head" }, h("strong", null, "Nova regra")), h("div", { class: "z-stack z-gap-3 app-guide-body" }, nf.el)),
  ];
}

// ---------------------------------------------------------------- catálogo

export function catalogPanels(cat) {
  const byKind = A.detectorByKind(cat.detectors);
  const kinds = Object.entries(cat.kinds || {});
  const ni = A.notImplementedList(cat);
  return [
    panel({ title: "Detectores", meta: String((cat.detectors || []).length) }, (cat.detectors || []).length ? h("ul", { class: "app-items", "data-slot": "detectors" }, cat.detectors.map((d) => h("li", { "data-detector": d.name },
      h("div", { class: "app-row" }, h("strong", { class: "app-break" }, A.detectorLabel(d.name)), h("span", { class: "app-sub app-mono app-break" }, d.name), h("span", { class: "app-sub" }, A.modeWord(d.mode)), h("span", { class: "app-sub" }, `roda no ${A.whereWord(d.where)}`)),
      h("span", { class: "app-sub app-break" }, `O que dispara: ${d.description}`), h("span", { class: "app-sub app-break" }, `Tipos: ${(d.kinds || []).map((k) => A.kindLabel(k, cat.kinds)).join(", ")}`)))) : empty("A API não informou detectores.")),
    panel({ title: "Tipos de alerta", meta: String(kinds.length) }, kinds.length ? h("ul", { class: "app-items", "data-slot": "kinds" }, kinds.map(([k, v]) => h("li", { "data-kind": k },
      h("div", { class: "app-row" }, h("strong", { class: "app-break" }, A.kindLabel(k, cat.kinds)), h("span", { class: "app-sub app-mono app-break" }, k), v && v.oneshot ? h("span", { class: "app-sub" }, "evento único") : null, v && v.resolve_on_ack ? h("span", { class: "app-sub" }, "Ciente resolve") : null),
      h("span", { class: "app-sub app-break" }, (v && v.description) || ""),
      h("span", { class: "app-sub app-break" }, `Canais padrão: ${A.SEVERITIES.map((s) => `${A.severityWord(s)} → ${(v && v.default_channels && v.default_channels[s] || []).join(" + ") || "nenhum"}`).join(" · ")}`),
      byKind.has(k) ? h("span", { class: "app-sub" }, `Detector: ${byKind.get(k).name}`) : null))) : empty("A API não informou os tipos.")),
    panel({ title: "Ainda não implementados", meta: String(ni.length) },
      h("p", { class: "app-sub" }, "Estes alertas estão previstos mas ainda não existem: nenhum detector os dispara."),
      h("ul", { class: "app-items", "data-slot": "not-implemented" }, ni.map((n) => h("li", { "data-name": n.name }, h("div", { class: "app-row" }, h("strong", { class: "app-mono" }, n.name), flowState("ainda não", "warn")), h("span", { class: "app-sub app-break" }, n.reason))))),
  ];
}

export function guide() {
  return h("details", { class: "app-kn-group", "data-slot": "guide" }, h("summary", { class: "app-kn-head" }, h("strong", null, "Como funciona")),
    h("div", { class: "z-stack z-gap-2 app-guide-body" }, A.GUIDE.map((t) => h("p", { class: "app-sub" }, t))));
}
