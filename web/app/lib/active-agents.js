// What the agents are doing right now (pure): which runs count as active, which task each one has and how much of its
// limit is left. Fed by GET jobs and GET agents/overview (quota rows). No DOM here.
import { parseTs, ageSince } from "./format.js";
import { splitProvider } from "./pulse.js";

const NO_CEILING = 999_999; // the collector seeds "no cap" providers with huge limits
export const ACTIVE_STATES = ["running", "approved", "requested"];

/** The agent run jobs that are not finished, each with its group: "running" | "queued" | "waiting" (approval or scheduled). */
export function activeRuns(jobs, now = Date.now()) {
  const out = [];
  for (const j of Array.isArray(jobs) ? jobs : []) {
    if (!j || j.kind !== "run_agent" || !ACTIVE_STATES.includes(j.state)) continue;
    const scheduled = j.state === "approved" && (parseTs(j.not_before) || 0) > now;
    const group = j.state === "running" ? "running" : j.state === "requested" || scheduled ? "waiting" : "queued";
    out.push({ id: j.id, agent: (j.payload && j.payload.agent) || "agente", project: j.project || null, task: taskRef(j), group,
      state: j.state, since: j.started_at || j.requested_at || null, notBefore: scheduled ? j.not_before : null, reason: j.wait_reason || null, job: j });
  }
  const rank = { running: 0, queued: 1, waiting: 2 };
  return out.sort((a, b) => rank[a.group] - rank[b.group] || b.id - a.id);
}

/** Number shown on the button: runs working or about to start (waiting for approval or a date do not count). */
export const activeCount = (runs) => runs.filter((r) => r.group !== "waiting").length;

/** "reserva-em-dia-bots#17" from the job summary ("Tarefa reserva-em-dia-bots#17 → malice"), else the summary itself. */
export function taskRef(job) {
  const s = String((job && job.summary) || "");
  const m = /^Tarefa\s+(\S+#\S+)/.exec(s);
  return m ? m[1] : s || "sem tarefa";
}

/** The fullest real limit of an agent: { pct, label, used, limit } or null (no measured ceiling). `rows` = overview.quota. */
export function limitOf(agent, rows) {
  let best = null;
  for (const q of Array.isArray(rows) ? rows : []) {
    const { agent: who, metric } = splitProvider(q.provider);   // the registry says which rows are the agent's own (the MALICE: its 9router accounts)
    if (who !== agent || !(q.lim > 0) || q.lim >= NO_CEILING || typeof q.used !== "number") continue;
    const pct = Math.min(100, (q.used / q.lim) * 100);
    if (!best || pct > best.pct) best = { pct, metric, window: q.window, used: q.used, limit: q.lim };
  }
  return best;
}

/** What the Hoje card shows: the runs working or about to start, each with its measured limit (or null). */
export function workingList(jobs, quotaRows, now = Date.now()) {
  return activeRuns(jobs, now).filter((r) => r.group !== "waiting").map((r) => ({ ...r, limit: limitOf(r.agent, quotaRows) }));
}

/** "gasto" tone from the user's thresholds when known, else by plain bands. */
export function tone(pct, th) {
  const warn = th && th.enabled !== false && typeof th.warn_pct === "number" ? th.warn_pct : 70;
  const danger = th && th.enabled !== false && typeof th.danger_pct === "number" ? th.danger_pct : 90;
  return pct >= danger ? "fail" : pct >= warn ? "warn" : "ok";
}

export const sinceText = (iso, now = Date.now()) => {
  const s = ageSince(iso, now);
  if (s === null) return "";
  return s < 60 ? `${Math.floor(s)} s` : s < 3600 ? `${Math.floor(s / 60)} min` : `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
};

/** Agent runs that ended in the last 24 h (newest first, up to `max`), to read their report after they leave the active list. */
export function recentRuns(jobs, now = Date.now(), max = 5) {
  const out = [];
  for (const j of Array.isArray(jobs) ? jobs : []) {
    if (!j || j.kind !== "run_agent" || !["done", "failed"].includes(j.state)) continue;
    const end = parseTs(j.ended_at);
    if (end === null || now - end > 24 * 3600 * 1000) continue;
    out.push({ id: j.id, agent: (j.payload && j.payload.agent) || "agente", project: j.project || null, task: taskRef(j), state: j.state, endedAt: j.ended_at, report: j.report || null, job: j });
  }
  return out.sort((a, b) => b.id - a.id).slice(0, max);
}
