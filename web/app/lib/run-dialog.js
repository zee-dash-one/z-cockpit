// Dialog of a task and its agent runs: title and close always in view, content scrolls on its own,
// and the footer has "Fechar" next to "Enviar novo pedido" (a second prompt to the agent, same task).
// API text enters only through h().
import { h } from "./dom.js";
import { button, nextId } from "./ui.js";
import { errorMessage } from "./errors.js";

import { DISPATCH_TIERS, DEFAULT_TIER, normalizeTier } from "./assign-ui.js";

export const INSTRUCTION_MAX = 800;

/** The task can take a new request while it is still open or finished; a discarded task or a proposal cannot. */
export const canSendAgain = (task) => !!task && ["aberta", "em_andamento", "feita"].includes(task.status);

/**
 * `send` (optional): { agents: string[], agent: string (preselected), tier, onSend: async ({ agent, tier, instruction }) => void }.
 * Failure keeps the dialog open and the typed text; success closes it (the toast follows the new run).
 */
export function openRunDialog({ title, subtitle = "", body, send = null, footer = null }) {
  const tid = nextId("run-d");
  const fid = nextId("run-f");
  const problem = h("div", { class: "app-run__problem", role: "alert" });
  const foot = h("div", { class: "app-run__foot" });
  const dlg = h("dialog", { class: "z-dialog app-dialog app-dialog--run", "aria-labelledby": tid },
    h("form", { method: "dialog", class: "z-dialog__form app-run" },
      h("div", { class: "app-run__head" },
        h("div", { class: "z-stack z-gap-1" },
          h("h4", { class: "z-dialog__title", id: tid, title: title || "" }, title || ""),
          subtitle ? h("span", { class: "app-sub" }, subtitle) : null),
        h("button", { type: "submit", class: "z-btn z-btn--sm", "aria-label": "Fechar" }, "Fechar")),
      h("div", { class: "z-dialog__body z-stack z-gap-3 app-run__body" }, body),
      foot));

  const closeBtn = () => h("button", { type: "submit", class: "z-btn", "data-act": "close" }, "Fechar");
  let ask = null;

  function collapsed() {
    foot.replaceChildren(problem,
      h("div", { class: "app-run__actions" },
        send ? button("Enviar novo pedido…", { kind: "primary", small: false, onclick: expand }) : null,
        closeBtn()));
  }

  function expand() {
    const text = h("textarea", { id: fid, class: "z-textarea", rows: "3", maxlength: String(INSTRUCTION_MAX), "aria-describedby": `${fid}-help`,
      placeholder: "Ex.: pode preservar as alterações locais e seguir; refaça o botão; ignore isso e tente de outro jeito…" });
    if (ask) text.value = ask.text;
    const agent = h("select", { class: "z-select", "aria-label": "Agente" }, send.agents.map((a) => h("option", { value: a, selected: a === send.agent }, a)));
    const initTier = send.tier ? (DISPATCH_TIERS.some((t) => t.value === send.tier) ? send.tier : normalizeTier(send.tier)) : DEFAULT_TIER;
    const tier = h("select", { class: "z-select", "aria-label": "Nível" }, DISPATCH_TIERS.map((t) => h("option", { value: t.value, selected: t.value === initTier }, t.label)));
    const count = h("span", { class: "app-sub", id: `${fid}-help` }, `0/${INSTRUCTION_MAX}`);
    const go = button("Enviar pedido", { kind: "primary", small: false, disabled: true });
    go.setAttribute("class", `${go.getAttribute("class") || "z-btn"} app-run__go`);
    const val = () => String(text.value || "");
    const sync = () => { count.textContent = `${val().length}/${INSTRUCTION_MAX}`; go.disabled = !val().trim(); };
    text.addEventListener("input", sync);
    go.addEventListener("click", async () => {
      go.disabled = true; text.disabled = true; problem.textContent = "";
      try {
        await send.onSend({ agent: agent.value, tier: tier.value, instruction: val().trim() });
        dlg.close();
      } catch (err) {
        text.disabled = false; sync();
        problem.textContent = `Não foi enviado: ${errorMessage(err)}`;
      }
    });
    foot.replaceChildren(problem,
      h("label", { class: "app-run__label", for: fid }, "Novo pedido para o agente ", h("span", { class: "app-sub app-run__hint" }, "(a tarefa roda de novo, com o relatório anterior)")),
      text,
      h("div", { class: "app-run__actions" },
        h("div", { class: "app-run__pick" }, agent, tier, count),
        h("div", { class: "app-run__btns" },
          button("Voltar", { small: false, onclick: () => { ask = { text: val() }; problem.textContent = ""; collapsed(); } }),
          go, closeBtn())));
    sync();
    if (typeof text.focus === "function") text.focus();
  }

  if (footer) foot.replaceChildren(footer);
  else collapsed();
  dlg.addEventListener("close", () => dlg.remove());
  document.body.appendChild(dlg);
  if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
  return dlg;
}

