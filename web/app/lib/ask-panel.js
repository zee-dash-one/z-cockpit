// The "Pedir a um agente" window: docked at the bottom right (does not block the screen), with the context of where it
// was opened. On send it hands over to the tracking toast of the same corner.
import { h } from "./dom.js";
import { button, nextId } from "./ui.js";
import { errorMessage } from "./errors.js";
import { localToIso } from "./forms.js";
import { ASK_AGENTS, askTask, placeholderFor, validateAsk } from "./agent-ask.js";
import { DISPATCH_TIERS, DEFAULT_TIER } from "./assign-ui.js";
import { jobToasts } from "./job-toast.js";
import { taskRefOf } from "./refs.js";

const MODES = [["now", "Aprovar e executar agora"], ["register", "Só registrar a tarefa"], ["schedule", "Agendar"]];
const LAST_AGENT = "cockpit.ask.agent";

export function createAskPanel({ container, api, toasts, notify, storage = null, now = () => Date.now() }) {
  let current = null; // { node, context, request, host }
  // `container` may be a function: inside a full screen (modal) window the panel has to live in that window, or it is hidden behind it.
  const hostNow = () => (typeof container === "function" ? container() : container);

  // texto que veio pronto com o contexto não é "o que a pessoa digitou": só a mudança dele segura a janela aberta
  const edited = (w) => String(w.request.value || "").trim() !== String(w.context.request || "").trim();
  const close = () => { if (current) current.host.removeChild(current.node); current = null; };
  /** After sending from inside a window, the toasts are behind it: leave the answer where the person is looking. */
  function confirmInside(host, text) {
    const note = h("section", { class: "z-panel app-ask app-ask--sent", role: "status" });
    note.append(h("p", { class: "app-ask__sent" }, text), h("div", { class: "app-actions app-ask__actions" }, button("Ok", { onclick: () => host.removeChild(note) })));
    host.appendChild(note);
  }
  const remember = (agent) => { try { storage?.setItem(LAST_AGENT, agent); } catch (_) { /* private mode */ } };
  const remembered = () => { try { return storage?.getItem(LAST_AGENT); } catch (_) { return null; } };

  function open(context, { notify: say = notify } = {}) {
    // typed text is never thrown away: the window stays as it was
    if (current && (current.context.subject === context.subject || edited(current))) {
      const host = hostNow();
      if (current.host !== host) { host.appendChild(current.node); current.host = host; }
      current.request.focus?.();
      return;
    }
    close();
    let items = [...context.items];
    const titleId = nextId("ask-t"), agentId = nextId("ask-a"), tierId = nextId("ask-tier"), textId = nextId("ask-r");

    const chips = h("div", { class: "app-ask__chips" });
    const paintChips = () => chips.replaceChildren(...items.map((i) => h("span", { class: "app-ask__chip", title: i.value },
      h("span", { class: "app-sub" }, `${i.label}: `), h("span", { class: "app-break" }, i.value),
      i.key === "projeto" ? null : h("button", { type: "button", class: "app-ask__drop", "aria-label": `Tirar do contexto: ${i.label}`, onclick: () => { items = items.filter((x) => x !== i); paintChips(); } }, "×"))));
    paintChips();

    const agent = h("select", { id: agentId, name: "agent" }, ASK_AGENTS.map((a) => h("option", { value: a.value }, a.label)));
    agent.value = ASK_AGENTS.some((a) => a.value === remembered()) ? remembered() : ASK_AGENTS[0]?.value ?? "";
    const tier = h("select", { id: tierId, name: "tier" }, DISPATCH_TIERS.map((t) => h("option", { value: t.value }, t.label)));
    tier.value = DEFAULT_TIER;
    const request = h("textarea", { id: textId, name: "request", rows: 5, maxlength: 4000, placeholder: placeholderFor(context) });
    request.value = context.request || "";
    const whenId = nextId("ask-w");
    const when = h("input", { id: whenId, type: "datetime-local", name: "when" });
    when.value = "";
    when.disabled = true; // date and time only make sense when "Agendar" is chosen
    const radios = MODES.map(([value, label]) => {
      const radio = h("input", { type: "radio", name: "ask-mode", value });
      radio.checked = value === "now";
      return { radio, value, row: h("label", null, radio, h("span", null, label)) };
    });
    const problem = h("p", { class: "app-ask__error", role: "alert" });
    for (const r of radios) r.radio.addEventListener("change", () => {
      when.disabled = r.value !== "schedule";
      problem.textContent = "";
      if (!when.disabled) when.focus?.();
    });
    const send = button("Enviar", { kind: "primary", onclick: () => submit() });

    async function submit() {
      const mode = (radios.find((r) => r.radio.checked) || radios[0]).value;
      const values = { request: request.value, mode, when: when.value };
      const errors = validateAsk(values, now());
      problem.textContent = Object.values(errors).join(" ");
      if (Object.keys(errors).length) return;
      send.disabled = true;
      const chosen = agent.value;
      let task;
      try {
        task = await api("tasks", { method: "POST", body: askTask({ context, items, agent: chosen, request: request.value }) });
      } catch (err) {
        send.disabled = false;
        problem.textContent = `Não deu certo: ${errorMessage(err)}`;
        return;
      }
      remember(chosen);
      const host = current.host;
      close();
      if (host.tagName === "DIALOG") confirmInside(host, `Pedido enviado: tarefa ${taskRefOf(task)} para ${chosen}. Acompanhe no sino ou em Agentes; quando terminar, reabra para ver o texto novo.`);
      // from here on the task exists: never send it twice, problems go to the toast
      if (mode === "register") { say("ok", "Tarefa registrada", `Tarefa ${taskRefOf(task)} para ${chosen}: para executar depois: página do projeto, Atribuir tarefa, tarefa existente, pedir execução.`); return; }
      await dispatch(task, chosen, tier.value || DEFAULT_TIER, mode === "schedule" ? localToIso(values.when) : null, say);
    }

    async function dispatch(task, chosen, chosenTier, notBefore, say) {
      const watcher = toasts();
      const handle = watcher && watcher.start({ label: `Tarefa ${taskRefOf(task)}: ${task.title || ""}`, agent: chosen, taskId: task.id, docHref: context.docHref });
      let job;
      try {
        ({ job } = await api(`tasks/${task.id}/dispatch`, { method: "POST", body: { agent: chosen, tier: chosenTier, ...(notBefore ? { not_before: notBefore } : {}) } }));
      } catch (err) {
        const why = `A tarefa ${task.code} foi criada, mas a execução não foi pedida. ${errorMessage(err)}`;
        if (handle) handle.failed(why); else say("fail", "Pedido não enviado", why);
        return;
      }
      try {
        if (job.state === "requested") await api(`jobs/${job.id}/approve`, { method: "POST" });
      } catch (err) {
        say("fail", "A aprovação não passou", errorMessage(err)); // the toast keeps offering to approve
      }
      if (handle) handle.sent({ jobId: job.id, taskId: task.id });
    }

    const node = h("section", { class: "z-panel app-ask", role: "dialog", "aria-labelledby": titleId, "aria-live": "off" });
    const body = h("div", { class: "app-ask__body" },
      chips,
      h("label", { class: "z-field__label", for: agentId }, "Agente"), h("span", { class: "z-input z-select" }, agent),
      h("label", { class: "z-field__label", for: tierId }, "Nível"), h("span", { class: "z-input z-select" }, tier),
      h("label", { class: "z-field__label", for: textId }, "O que fazer"), h("div", { class: "z-textarea" }, request),
      h("div", { class: "app-ask__modes", role: "radiogroup", "aria-label": "Quando" }, radios.map((r) => r.row),
        h("label", { class: "z-field__label app-ask__when", for: whenId }, "Data e hora do agendamento"), h("span", { class: "z-input" }, when)),
      problem,
      h("div", { class: "app-actions app-ask__actions" }, button("Cancelar", { onclick: close }), send));
    const fold = h("button", { type: "button", class: "z-btn z-btn--sm", "aria-label": "Minimizar", "aria-expanded": "true", onclick: () => {
      body.hidden = !body.hidden;
      fold.setAttribute("aria-expanded", String(!body.hidden));
    } }, "_");
    node.appendChild(h("div", { class: "app-ask__head" }, h("strong", { id: titleId, class: "app-grow" }, "Pedir a um agente"), fold,
      h("button", { type: "button", class: "z-btn z-btn--sm", "aria-label": "Fechar", onclick: close }, "×")));
    node.appendChild(body);
    node.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); if (!request.value.trim()) close(); } });
    const host = hostNow();
    host.appendChild(node);
    current = { node, context, request, host };
    request.focus?.();
  }

  return { open, close };
}

let shared = null;
/** Opens the window from any screen. `notify` is the screen's toast. */
export function askAgent(context, { notify = () => {} } = {}) {
  if (!shared) {
    const container = () => [...document.querySelectorAll("dialog.z-docedit[open]")].pop() || document.getElementById("toasts");
    const api = (...args) => import("/cockpit/lib/cockpit-api.js").then((m) => m.api(...args));
    shared = createAskPanel({ container, api, toasts: jobToasts, notify, storage: window.localStorage });
  }
  shared.open(context, { notify });
}
