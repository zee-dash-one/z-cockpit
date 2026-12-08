// Dialog "Pedir a um agente": choose the agent, write the request; creates the task, asks the run and (by default) approves it.
// loaded on demand, like the knowledge view: keeps this module importable in the node tests
const api = (...args) => import("/cockpit/lib/cockpit-api.js").then((m) => m.api(...args));
import { formDialog } from "./crud.js";
import { ASK_AGENTS, askTask } from "./agent-ask.js";
import { jobToasts } from "./job-toast.js";
import { errorMessage } from "./errors.js";

export async function askAgentDialog(notify, { project, meta, section, sectionTitle }) {
  const where = section ? `a seção “${sectionTitle || section}”` : "o documento inteiro";
  const docHref = typeof location !== "undefined" ? location.hash : null; // the document to read again when it ends
  const res = await formDialog({
    title: "Pedir a um agente",
    intro: `O agente edita ${where} de ${meta.title || meta.path} e faz o commit. O pedido vira uma tarefa do projeto.`,
    submitLabel: "Enviar pedido",
    values: { agent: "opencode", request: "", approve: true },
    fields: [
      { name: "agent", label: "Agente", type: "select", options: ASK_AGENTS },
      { name: "request", label: "O que fazer", type: "textarea", rows: 5, maxlength: 4000, placeholder: "Ex.: completar os objetivos com metas mensuráveis para o MVP" },
      { name: "approve", label: "Aprovar e executar agora", type: "checkbox", hint: "Desmarcado, o pedido espera sua aprovação no painel Próximo passo do projeto." },
    ],
    validate: (v) => (v.request.trim().length < 5 ? { request: "Escreva o pedido (pelo menos 5 caracteres)." } : {}),
    onSubmit: async (v) => {
      const created = await api("tasks", { method: "POST", body: askTask({ project, meta, section, sectionTitle, request: v.request }) });
      return { agent: v.agent, approve: v.approve, id: created.id, code: created.code, title: created.title };
    },
  });
  if (res) send(notify, res, docHref); // not awaited: the toast tells the rest
  return res;
}

/** Asks the run of the task just created (and approves it), narrated by a toast that stays until closed. */
async function send(notify, res, docHref) {
  const toasts = jobToasts();
  const handle = toasts && toasts.start({ label: `Tarefa ${res.code}: ${res.title || ""}`, agent: res.agent, taskId: res.id, docHref });
  let job;
  try {
    const out = await api(`tasks/${res.id}/dispatch`, { method: "POST", body: { agent: res.agent, tier: "light" } });
    job = out.job;
  } catch (err) {
    const why = `A tarefa ${res.code} foi criada, mas a execução não foi pedida. ${errorMessage(err)}`;
    if (handle) handle.failed(why); else notify("fail", "Pedido não enviado", why);
    return;
  }
  try {
    if (res.approve && job.state === "requested") await api(`jobs/${job.id}/approve`, { method: "POST" });
  } catch (err) {
    notify("fail", "A aprovação não passou", errorMessage(err)); // the toast keeps offering to approve
  }
  if (handle) handle.sent({ jobId: job.id, taskId: res.id });
}
