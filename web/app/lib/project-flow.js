// Project flow logic (pure, no DOM): folder name from a name, the next step of a project and the rule-of-3 swap.
import { ACTIVE_LIMIT } from "./portfolio-view.js";
import { ASK_AGENTS } from "./agent-ask.js";

/** "Bots do Discord!" -> "bots-do-discord" (lowercase, no accents, words joined by "-"). */
export function projectSlug(name) {
  return String(name || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64);
}

const byCode = (a, b) => String(a.code).localeCompare(String(b.code), undefined, { numeric: true });
const OPEN = new Set(["aberta", "em_andamento"]);

const ACTIVE = new Set(["running", "approved", "requested"]);

/**
 * { task, proposals }: among the open tasks whose dependencies are done, the one being run (or whose last run failed)
 * comes first, then code order. `proposals` wait for the Hil.
 */
export function nextStep(tasks, jobs = []) {
  const list = [...(tasks || [])].sort(byCode);
  const done = new Set(list.filter((t) => t.status === "feita" || t.status === "descartada").map((t) => String(t.code)));
  const ready = list.filter((t) => OPEN.has(t.status) && (t.deps_ready !== undefined ? t.deps_ready !== false : (t.depends_on || []).every((d) => done.has(String(d)))));
  const last = ready.map((t) => ({ t, job: jobOfTask(jobs, t.id) })).filter((x) => x.job).sort((a, b) => b.job.id - a.job.id);
  const pick = last.find((x) => ACTIVE.has(x.job.state)) || last.find((x) => x.job.state === "failed");
  return { task: pick ? pick.t : ready[0] || null, proposals: list.filter((t) => t.status === "proposta") };
}

/** Newest job created for a task (jobs come newest first from the API; we sort anyway). */
export function jobOfTask(jobs, taskId) {
  const mine = (jobs || []).filter((j) => j && j.payload && j.payload.task_id === taskId).sort((a, b) => b.id - a.id);
  return mine[0] || null;
}

/** True when one more active project would break the rule of 3 (then the screen asks which one leaves). */
export const needsSwap = (projects) => (projects || []).filter((p) => p.is_active).length >= ACTIVE_LIMIT;

/** Who "Executar" asks: the agent of the last run, else who the task is assigned to, else the first of the list. */
export function runAgentFor(task, job) {
  const slug = (job && job.payload && job.payload.agent) || (task && task.assigned_to);
  return ASK_AGENTS.find((a) => a.value === slug) || ASK_AGENTS[0] || { value: "", label: "agente indisponível" };   // none on (or registry unreadable): the server explains
}
