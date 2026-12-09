import { h } from "./dom.js";
import { button, withBusy } from "./ui.js";
import { errorMessage } from "./errors.js";
import { agentSlugs, dispatchOffered, runAgentDefault, DEFAULT_TIER } from "./assign-ui.js";

export function approvalPanel({ task, job, api, onChange, run, manual = false }) {
  if (!task || !job || job.state !== "done") return null;
  const panel = h("div", { class: "z-stack z-gap-2" });
  const feedback = h("span", { role: "status", class: "app-sub" });
  const controls = h("div", { class: "app-actions" });
  panel.appendChild(feedback);
  panel.appendChild(controls);

  function action(label, submit) {
    const b = button(label, { kind: "primary", onclick: async () => {
      if (b.disabled) return;
      try { await withBusy(b, submit); }
      catch (err) { feedback.textContent = errorMessage(err); }
    } });
    return b;
  }

  function offerRun(next, approved = false) {
    const description = [next.ref, next.title].filter(Boolean).join(" · ");
    controls.replaceChildren();
    feedback.textContent = (approved ? "Tarefa aprovada · " : "") + description;
    if (next.status === "proposta") {
      controls.appendChild(approveProposal(next));
      return;
    }
    if (next.deps_ready === false || next.kind === "complexa" || next.status !== "aberta") {
      feedback.textContent += next.deps_ready === false ? " · Aguardando dependências" : " · " + next.status;
      return;
    }
    const agents = agentSlugs().filter(dispatchOffered);
    const selected = runAgentDefault(next, agents, job.payload?.agent);
    if (!selected) { feedback.textContent += " · Nenhum agente disponível"; return; }
    const picker = h("select", { class: "z-select", "aria-label": "Agente da próxima execução" },
      agents.map(a => h("option", { value: a, selected: a === selected }, a)));
    controls.appendChild(picker);
    controls.appendChild(action("Rodar", async () => {
      const agent = picker.value || selected;
      const queued = await run(next, { agent, tier: DEFAULT_TIER });
      controls.replaceChildren();
      feedback.textContent = description + " · Execução #" + queued.id +
        (queued.approvalProblem ? " criada. Confira a aprovação no aviso da execução. " + queued.approvalProblem : " solicitada");
    }));
  }

  function approveProposal(proposal) {
    return action("Aprovar tarefa", async () => {
      const approved = await api(`tasks/${proposal.id}/approve`, { method: "POST" });
      offerRun(approved, true);
      if (task.id === approved.id) onChange(approved, panel);
    });
  }

  async function continuation(finished) {
    if (!finished.parent_id) {
      feedback.textContent = "Tarefa concluída.";
      return;
    }
    const parent = await api(`tasks/${finished.parent_id}`);
    const next = parent.progress?.next;
    if (!next) {
      feedback.textContent = "Sequência concluída. Nenhuma próxima subtarefa cadastrada.";
      return;
    }
    offerRun(await api(`tasks/${next.id}`));
  }

  if (task.status === "proposta") offerRun(task);
  else if ((manual || task.completion_job_id === job.id) && ["aberta", "em_andamento"].includes(task.status)) {
    controls.appendChild(action(manual ? "Concluir tarefa" : "Aprovar conclusão", async () => {
      const finished = await api(`tasks/${task.id}/complete-run/${job.id}${manual ? "?manual=true" : ""}`, { method: "POST" });
      controls.replaceChildren();
      feedback.textContent = "Tarefa concluída.";
      onChange(finished, panel);
      try { await continuation(finished); }
      catch {
        feedback.textContent = "Tarefa concluída. Não consegui consultar a sequência.";
        controls.appendChild(action("Consultar próxima etapa", () => continuation(finished)));
      }
    }));
  } else {
    const linked = (task.delegations || []).filter(d => d.status === "proposta" &&
      job.report?.delegations?.some(r => r.task_id === d.id && r.ref === d.ref));
    if (!linked.length) return null;
    return h("div", { class: "z-stack z-gap-2" }, linked.map(proposal =>
      approvalPanel({ task: proposal, job, api, run, onChange: () => {} })));
  }
  return panel;
}
