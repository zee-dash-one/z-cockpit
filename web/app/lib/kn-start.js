// "De onde partir agora": a few lines on top of the knowledge list, built from the cockpit tasks of the project.
// A task body may carry "Próximo passo: ...", "Vez de: Hil|agente" and "Doc: <node id>". All text goes through h().
import { h } from "./dom.js";
import { docHash } from "./kn-data.js";
import { taskRefOf, taskLink } from "./refs.js";

const NODE_ID = /^[a-z0-9]+([.-][a-z0-9]+)*$/;
const PRIORITY = { alta: 0, media: 1, baixa: 2 };
const SHOWN = 3;

const field = (body, name) => {
  const m = new RegExp(`^\\s*${name}:\\s*(.+)$`, "mi").exec(String(body || ""));
  return m ? m[1].trim() : null;
};

function item(task) {
  const doc = field(task.body, "Doc");
  return { ref: taskRefOf(task), title: task.title, step: field(task.body, "Próximo passo"), doc: doc && doc.length <= 80 && NODE_ID.test(doc) ? doc : null, priority: task.priority };
}

/** -> { owner, running, next }: waiting for the owner (a proposal, or "Vez de: Hil"), in progress, and open by priority. */
export function startSummary(tasks) {
  const owner = [];
  const running = [];
  const open = [];
  for (const t of tasks || []) {
    if (t.status === "proposta" || (/^(aberta|em_andamento)$/.test(t.status) && /^hil\b/i.test(field(t.body, "Vez de") || ""))) owner.push(item(t));
    else if (t.status === "em_andamento") running.push(item(t));
    else if (t.status === "aberta") open.push(item(t));
  }
  const rank = (x) => (x.priority in PRIORITY ? PRIORITY[x.priority] : 3);
  return { owner, running, next: open.sort((a, b) => rank(a) - rank(b)) };
}

function line(x, project) {
  return h("li", null,
    x.ref ? [taskLink(x.ref), " · "] : null,
    x.doc ? h("a", { class: "app-break", href: docHash({ id: x.doc, project }) }, x.title) : h("span", { class: "app-break" }, x.title),
    x.step ? h("span", { class: "app-sub app-break" }, ` → ${x.step}`) : null);
}

function block(title, list, project, shown = SHOWN) {
  if (!list.length) return null;
  const rest = list.slice(shown);
  return h("div", { class: "app-kn-start__block" },
    h("h4", { class: "app-kn-h" }, title),
    h("ul", { class: "app-items" }, list.slice(0, shown).map((x) => line(x, project))),
    rest.length ? h("a", { class: "app-sub", href: "#/tarefas" }, `⋯ mais ${rest.length}`) : null);
}

/** `tasks` = list from GET /api/tasks?project=, or null when it could not be read. */
export function startPanel(tasks, { project }) {
  const head = h("div", { class: "app-row" }, h("h3", { class: "app-kn-h" }, "De onde partir agora"), h("span", { class: "app-grow" }),
    h("a", { class: "app-sub", href: "#/tarefas" }, "todas as tarefas"));
  const wrap = (...body) => h("section", { class: "app-kn-start", "aria-label": "De onde partir agora" }, head, body);
  if (!tasks) return wrap(h("p", { class: "app-sub" }, "Tarefas indisponíveis agora."));
  const s = startSummary(tasks);
  if (!s.owner.length && !s.running.length && !s.next.length) return wrap(h("p", { class: "app-sub" }, "Nenhuma tarefa aberta neste projeto."));
  return wrap(h("div", { class: "app-kn-start__grid" },
    block(`Espera você (${s.owner.length})`, s.owner, project),
    block(`Em andamento (${s.running.length})`, s.running, project),
    block("Próximo", s.next, project, 1)));
}
