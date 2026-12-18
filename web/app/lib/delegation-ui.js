// Delegation in the task screens: the `aguardando` state words/order and the chips that say what a task waits for
// and where it came from. API text enters only through h().
import { h } from "./dom.js";

export const STATUS_WORD = { proposta: "proposta", aberta: "aberta", aguardando: "aguardando", em_andamento: "em andamento", feita: "feita", descartada: "descartada" };
export const STATUS_ORDER = { em_andamento: 0, aberta: 1, aguardando: 2, proposta: 3, feita: 4, descartada: 5 };
export const STATUS_FLOW_TONE = { proposta: "info", em_andamento: "active", aguardando: "warn" };

const MODE_WORD = {
  handoff: "o trabalho aqui já está pronto: fecha sozinha quando a delegada terminar",
  retomar: "volta a rodar sozinha quando a delegada terminar",
};

/** Small line under the title: `aguarda z-cockpit#28 (...)`, `de z-server-01#11`, or the broken-dependency warning. null = nothing to say. */
export function linkChips(task) {
  if (!task) return null;
  const parts = [];
  const blocked = task.blocked_by || [];
  if (task.status === "aguardando" || (blocked.length && task.status === "aberta")) {
    if (blocked.length) parts.push(h("span", { class: "app-chip", "data-link": "blocked" }, `aguarda ${blocked.join(", ")}`));
    if (task.status === "aguardando" && MODE_WORD[task.awaiting_mode]) parts.push(h("span", { class: "app-sub" }, MODE_WORD[task.awaiting_mode]));
  }
  if (task.delegated_from) parts.push(h("span", { class: "app-chip", "data-link": "origin" }, `de ${task.delegated_from}`));
  if (task.blocking_issue) parts.push(h("span", { class: "app-sub app-link__warn", role: "status" }, task.blocking_issue));
  return parts.length ? h("div", { class: "app-links" }, ...parts) : null;
}
