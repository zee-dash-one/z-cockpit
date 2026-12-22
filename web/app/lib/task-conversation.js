import { h } from "./dom.js";
import { button } from "./ui.js";
import { errorMessage } from "./errors.js";
import { openRunDialog, canSendAgain, INSTRUCTION_MAX } from "./run-dialog.js";
import { approvalPanel } from "./report-approval.js";
import { reportView } from "./run-report-ui.js";
import { taskStatusWord, jobState } from "./job-progress.js";
import { taskLink, taskRefOf, linkifyRefs } from "./refs.js";
import { agentSlugs, dispatchOffered, DISPATCH_TIERS, normalizeTier } from "./assign-ui.js";

const active = job => ["requested", "approved", "running"].includes(job.state);

export async function taskConversation({ task, job, agent, api, follow, runTask, sync }) {
  const path = `tasks/${task.id}`;
  const thread = h("div", { class: "task-chat" });
  const status = h("span", null);
  const notice = h("span", { role: "status", class: "app-sub" });
  const actions = h("div", { class: "task-chat__actions" });
  const editor = h("textarea", { class: "z-textarea", rows: 2, maxlength: INSTRUCTION_MAX,
    "aria-label": "Resposta ao agente", placeholder: "Descreva o que precisa mudar nesta tarefa…" });
  const picker = h("select", { class: "z-select", "aria-label": "Agente" });
  const level = h("select", { class: "z-select", "aria-label": "Nível" },
    DISPATCH_TIERS.map(t => h("option", { value: t.value }, t.label)));
  const submit = button("Enviar", { kind: "primary", onclick: send });
  const counter = h("span", { class: "app-sub" });
  const composer = h("div", { class: "task-chat__compose" }, editor,
    h("div", { class: "task-chat__tools" }, picker, level, counter, submit));
  const footer = h("div", { class: "task-chat__footer" }, actions, notice, composer);
  const turns = new Map();
  let current = task, busy = false, closed = false, timer;
  let history;
  try { history = (await api(path + "/reports?conversation=true"))?.reports; }
  catch { notice.textContent = "Histórico indisponível. Exibindo o relatório selecionado."; }
  for (const r of history || []) turns.set(r.job_id, { ...r, id: r.job_id });
  if (job && !turns.has(job.id)) turns.set(job.id, { ...job, agent });
  let latest = turns.size ? turns.get(Math.max(...turns.keys())) : null;
  const agents = agentSlugs().filter(dispatchOffered);
  const preferred = (latest && latest.agent) || agent || current.assigned_to;
  if (!agents.length && preferred) agents.push(preferred);
  picker.replaceChildren(...agents.map(a => h("option", { value: a }, a)));
  picker.value = agents.includes(preferred) ? preferred : agents[0] || "";
  level.value = normalizeTier((latest && latest.tier) || job?.payload?.tier || "padrao");

  function update() {
    status.textContent = taskStatusWord(current.status) || current.status;
    composer.hidden = !canSendAgain(current) || current.kind === "complexa";
    const draft = String(editor.value || "");
    counter.textContent = draft.length + "/" + INSTRUCTION_MAX;
    submit.textContent = current.status === "feita" ? "Reabrir e enviar" : "Enviar";
    submit.disabled = busy || (latest && active(latest)) || !draft.trim() || !picker.value || current.deps_ready === false;
    editor.disabled = busy;
    actions.hidden = busy || !!draft.trim() || !!(latest && active(latest));
  }

  function draw(continuation = null) {
    const message = (who, text) => h("div", { class: "task-chat__request" },
      h("strong", null, who), h("div", null, ...linkifyRefs(text)));
    const nodes = [];
    if (current.body) nodes.push(h("details", { class: "task-chat__brief" },
      h("summary", null, "Pedido da tarefa"), h("div", null, ...linkifyRefs(current.body))));
    const onChange = (updated, controls) => {
      notice.textContent = "";
      current = updated;
      if (latest) sync(latest.id, current.status);
      draw(controls);
    };
    const options = { task: current, job: latest, api, onChange, run: async (next, opts) => {
      const queued = await runTask(api, next.id, { ...opts, followPending: true });
      follow(queued, { taskId: next.id, agent: opts.agent });
      return queued;
    } };
    const panel = latest ? (continuation || approvalPanel(options)) : null;
    const manual = !!latest && !continuation && current.completion_job_id !== latest.id && latest.report &&
      latest.state === "done" && current.kind === "tarefa" && current.deps_ready !== false &&
      ["aberta", "em_andamento"].includes(current.status);
    actions.replaceChildren(...(manual ? [approvalPanel({ ...options, manual: true })] : []));
    for (const turn of [...turns.values()].sort((a,b) => a.id - b.id)) {
      if (turn.instruction) nodes.push(message("Você", turn.instruction));
      const last = !!latest && turn.id === latest.id;
      const at = Date.parse(turn.ended_at || turn.requested_at);
      const when = Number.isFinite(at) ? new Date(at).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "";
      const label = [turn.agent || "Agente", "#" + turn.id, when].filter(Boolean).join(" · ");
      const response = turn.report ? reportView(turn.report, {
        taskStatus: current.status, archived: !last, jobId: turn.id, api, follow, panel: last ? panel : null,
      }) : h("p", { role: "status" }, jobState(turn).label, turn.error ? " · " + turn.error : "");
      nodes.push(last ? h("article", { class: "task-chat__reply" }, h("strong", null, label), response)
        : h("details", { class: "task-chat__reply", "data-run": turn.id, open: true },
          h("summary", null, label + " · " + jobState(turn).label), response));
    }
    if (latest && latest.state === "requested") {
      const approve = button("Aprovar execução", { kind: "primary", onclick: async () => {
        approve.disabled = true;
        try {
          await api("jobs/" + latest.id + "/approve", { method: "POST" });
          notice.textContent = "Execução aprovada";
        } catch (err) { notice.textContent = errorMessage(err); approve.disabled = false; }
      } });
      nodes.push(approve);
    }
    thread.replaceChildren(...nodes);
    update();
  }

  function schedule() {
    if (!closed && latest && active(latest)) timer = setTimeout(refresh, 3000);
  }
  async function refresh() {
    if (!latest) return;
    try {
      const [next, fresh] = await Promise.all([api("jobs/" + latest.id), api(path)]);
      if (closed) return;
      current = fresh;
      const changed = next.state !== latest.state || !active(next);
      Object.assign(latest, next);
      if (changed || notice.textContent.startsWith("Conexão interrompida")) {
        draw();
        notice.textContent = active(latest) ? jobState(latest).label : "Execução encerrada · " + jobState(latest).label;
        thread.lastElementChild?.scrollIntoView({ block: "start" });
      }
    } catch { notice.textContent = "Conexão interrompida. Tentando novamente…"; }
    schedule();
  }
  async function send() {
    if (busy || submit.disabled || composer.hidden) return;
    const instruction = editor.value.trim();
    const chosen = picker.value;
    busy = true;
    update();
    try {
      const next = await runTask(api, current.id, { agent: chosen, tier: level.value, instruction, followPending: true });
      follow(next, { taskId: current.id, agent: chosen });
      latest = { ...next, agent: chosen, instruction };
      turns.set(next.id, latest);
      current = { ...current, status: next.task_status || "em_andamento", completion_job_id: null };
      editor.value = "";
      draw();
      notice.textContent = next.approvalProblem || jobState(latest).label;
      thread.lastElementChild?.scrollIntoView({ block: "end" });
      schedule();
    } catch (err) { notice.textContent = "Não foi enviado. " + errorMessage(err); }
    finally { busy = false; update(); }
  }
  editor.addEventListener("input", update);
  editor.addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); send(); }
  });
  draw();
  const dialog = openRunDialog({ title: current.title, subtitle: [taskLink(taskRefOf(current)), " · ", status], body: thread, footer });
  dialog.addEventListener("close", () => { closed = true; clearTimeout(timer); });
  const selected = job ? thread.querySelector?.(`[data-run="${job.id}"]`) : null;
  (selected || thread.lastElementChild)?.scrollIntoView({ block: "start" });
  schedule();
  return dialog;
}
