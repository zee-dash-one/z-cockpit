// Dialog "Pedir a um agente": choose the agent, write the request; creates the task, asks the run and (by default) approves it.
// loaded on demand, like the knowledge view: keeps this module importable in the node tests
const api = (...args) => import("/cockpit/lib/cockpit-api.js").then((m) => m.api(...args));
import { formDialog } from "./crud.js";
import { ASK_AGENTS, askTask } from "./agent-ask.js";

export async function askAgentDialog(notify, { project, meta, section, sectionTitle }) {
  const where = section ? `a seção “${sectionTitle || section}”` : "o documento inteiro";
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
      const out = await api(`tasks/${created.id}/dispatch`, { method: "POST", body: { agent: v.agent, tier: "light" } });
      if (v.approve && out.job && out.job.state === "requested") await api(`jobs/${out.job.id}/approve`, { method: "POST" });
      return { agent: v.agent, approved: v.approve, code: created.code };
    },
  });
  if (res) notify("ok", "Pedido enviado", res.approved
    ? `Tarefa ${res.code}: o ${res.agent} começa em até 1 minuto. Acompanhe no Portfólio, painel Próximo passo.`
    : `Tarefa ${res.code} criada; aprove a execução no painel Próximo passo do projeto.`);
  return res;
}
