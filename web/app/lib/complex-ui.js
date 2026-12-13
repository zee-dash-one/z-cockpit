// Tarefas complexas: um cartão por tarefa, com o objetivo, o progresso passo a passo, o próximo passo em destaque e a
// sequência das subtarefas. Só desenha; as ações (abrir, executar, atribuir, menu) vêm de quem chama.
import { h } from "./dom.js";

const CLOSED = new Set(["feita", "descartada"]);
const openState = new Map(); // id -> aberto? Sobrevive ao redesenho de 30 s; sem escolha, as encerradas ficam recolhidas.

/** "feito" | "andamento" | "proximo" | "espera" | "fora": o que aquele passo é na sequência. */
export function stepState(step, nextId) {
  if (step.status === "feita") return "feito";
  if (step.status === "descartada") return "fora";
  if (step.status === "em_andamento") return "andamento";
  return step.id === nextId ? "proximo" : "espera";
}

export const STEP_WORD = { feito: "feita", andamento: "em andamento", proximo: "próxima", espera: "na fila", fora: "descartada" };

/** O passo que pede atenção agora: o que está em andamento, senão o próximo da fila. */
export function currentStep(parent, kids) {
  const nextId = parent.progress && parent.progress.next ? parent.progress.next.id : null;
  return kids.find((k) => k.status === "em_andamento") || kids.find((k) => k.id === nextId) || null;
}

/** Primeiro parágrafo de texto da descrição (sem títulos nem marcação), para o cartão dizer do que se trata. */
export function excerpt(body, max = 220) {
  const lines = String(body || "").split("\n").map((l) => l.trim());
  const text = [];
  for (const l of lines) {
    if (!l || l.startsWith("#") || l.startsWith("```")) { if (text.length) break; continue; }
    text.push(l.replace(/^([-*+]|\d+\.)\s+(\[[ xX]\]\s+)?/, ""));
  }
  const out = text.join(" ").replace(/\*\*|`/g, "").replace(/\[([^\]]*)\]\([^)]*\)/g, "$1");
  return out.length > max ? `${out.slice(0, max - 1).trimEnd()}…` : out;
}

/** Ordem da lista: em andamento primeiro, encerradas por último; dentro do grupo, a mais recente antes. */
export function orderParents(parents) {
  const rank = (t) => (CLOSED.has(t.status) ? 2 : t.status === "em_andamento" ? 0 : 1);
  return [...parents].sort((a, b) => rank(a) - rank(b) || String(b.updated_at || "").localeCompare(String(a.updated_at || "")));
}

export const isOpen = (parent) => (openState.has(parent.id) ? openState.get(parent.id) : !CLOSED.has(parent.status));

const chip = (text, tone) => h("span", { class: "app-cx__chip", "data-tone": tone }, text);
const tone = (status) => ({ feita: "ok", em_andamento: "active", proposta: "warn", descartada: "off" }[status] || "idle");

function track(kids, nextId) {
  return h("div", { class: "app-cx__track", "aria-hidden": "true" },
    kids.map((k) => h("span", { class: "app-cx__seg", "data-step": stepState(k, nextId), title: `${k.code} ${k.title}: ${STEP_WORD[stepState(k, nextId)]}` })));
}

function stepRow(step, index, nextId, previous, ui) {
  const state = stepState(step, nextId);
  const open = state === "proximo" || state === "andamento" || state === "espera";
  return h("li", { class: "app-cx__step", "data-step": state, "data-task": String(step.id), "aria-current": state === "proximo" || state === "andamento" ? "step" : null },
    h("span", { class: "app-cx__dot", "aria-hidden": "true" }, state === "feito" ? "✓" : state === "fora" ? "×" : String(index + 1)),
    h("div", { class: "app-cx__step-main" },
      h("button", { type: "button", class: "app-cx__open", onclick: () => ui.onOpen(step), title: "Abrir a tarefa" }, step.title),
      h("div", { class: "app-cx__meta" },
        h("span", { class: "app-mono app-nowrap" }, step.code),
        chip(STEP_WORD[state], state === "proximo" ? "active" : tone(step.status)),
        step.assigned_to ? h("span", null, step.assigned_to) : (open ? h("span", null, "sem responsável") : null),
        state === "espera" && previous ? h("span", null, `depois de ${previous.code}`) : null)),
    h("div", { class: "app-cx__actions" },
      state === "proximo" && ui.canRun(step) ? ui.button("Executar", { kind: "primary", onclick: (e) => ui.onRun(step, e && e.currentTarget) }) : null,
      open ? ui.assign(step) : null,
      ui.menu(step)));
}

function card(parent, kids, ui) {
  const nextId = parent.progress && parent.progress.next ? parent.progress.next.id : null;
  const counted = kids.filter((k) => k.status !== "descartada");
  const done = counted.filter((k) => k.status === "feita").length;
  const now = currentStep(parent, kids);
  const open = isOpen(parent);
  const listId = `cx-${parent.id}`;
  const list = h("div", { class: "app-cx__body", id: listId, hidden: !open || undefined },
    kids.length
      ? h("ol", { class: "app-cx__steps" }, kids.map((s, i) => stepRow(s, i, nextId, kids[i - 1], ui)))
      : h("p", { class: "app-sub" }, "Sem passos ainda. Acrescente o primeiro: eles são feitos em sequência, um por vez."),
    h("div", { class: "app-cx__foot" }, ui.button("+ Novo passo", { onclick: () => ui.onNew(parent) })));
  const label = (isOpenNow) => (isOpenNow ? "Recolher passos" : `Ver ${kids.length === 1 ? "o passo" : `os ${kids.length} passos`}`);
  const toggle = h("button", { type: "button", class: "z-btn z-btn--sm", "aria-expanded": String(open), "aria-controls": listId }, label(open));
  toggle.addEventListener("click", () => {
    const next = !isOpen(parent);
    openState.set(parent.id, next);
    list.hidden = !next;
    toggle.setAttribute("aria-expanded", String(next));
    toggle.textContent = label(next);
  });
  const summary = excerpt(parent.body);
  return h("section", { class: "app-cx", "data-task": String(parent.id), "data-status": parent.status, "aria-label": `Tarefa complexa ${ui.ref(parent)}` },
    h("header", { class: "app-cx__head" },
      h("div", { class: "app-cx__titles" },
        h("div", { class: "app-cx__meta" },
          h("span", { class: "app-mono app-nowrap" }, ui.ref(parent)),
          chip(ui.statusWord(parent.status), tone(parent.status)),
          parent.priority ? chip(`prioridade ${parent.priority}`, parent.priority === "alta" ? "warn" : "idle") : null,
          parent.updated_at ? h("span", null, `mudou ${ui.ago(parent.updated_at)}`) : null),
        h("h3", { class: "app-cx__title" }, parent.title),
        summary ? h("p", { class: "app-cx__excerpt" }, summary) : null),
      h("div", { class: "app-cx__actions" },
        ui.button("Abrir", { onclick: () => ui.onOpen(parent) }),
        ui.menu(parent))),
    h("div", { class: "app-cx__progress" },
      h("div", { class: "app-cx__count" },
        h("strong", null, counted.length ? `${done} de ${counted.length}` : "0"),
        h("span", { class: "app-sub" }, counted.length === 1 ? "passo feito" : "passos feitos")),
      track(kids, nextId),
      kids.length ? toggle : null),
    now && !CLOSED.has(parent.status)
      ? h("div", { class: "app-cx__now" },
        h("span", { class: "app-cx__now-label" }, now.status === "em_andamento" ? "Em andamento" : "Próximo passo"),
        h("span", { class: "app-break" }, `${now.code} · ${now.title}`))
      : null,
    list);
}

/** `ui`: { ref, statusWord, ago, button, canRun, assign, menu, onOpen, onRun, onNew }. */
export function complexCards(parents, kidsOf, ui) {
  return h("div", { class: "app-cx-list" }, orderParents(parents).map((p) => card(p, kidsOf(p), ui)));
}
