// Task editor: the document editor (zui z-docedit, same as Conhecimento) for one task. Title and three buttons on the bar
// (ask an agent to improve THIS text, Save, Close); tabs Markdown and Prévia (rendered, editable) with the formatting toolbar;
// status, priority and dependencies in the right column. Saves with PATCH tasks/{id}; the text is never lost on a failure;
// closing with changes asks first.
import { h } from "./dom.js";
import { docWindow } from "./doc-window.js";
import { docEditor } from "./doc-editor.js";
import { taskPatchBody, validateTask, TASK_STATUS, TASK_PRIORITY } from "./forms.js";
import { taskTextContext } from "./agent-ask.js";
import { alertBox, confirmDialog } from "./ui.js";
import { errorMessage } from "./errors.js";

export const STATUS_LABEL = { proposta: "proposta", aberta: "aberta", em_andamento: "em andamento", feita: "feita", descartada: "descartada" };

export const draftOf = (t) => ({ title: t.title || "", body: t.body || "", status: t.status, priority: t.priority || "", depends_on: (t.depends_on || []).join(", ") });
/** What would be sent (PATCH body); empty object = nothing changed. */
export const changesOf = (orig, draft) => taskPatchBody(orig, draft);
export const isDirty = (orig, draft) => Object.keys(changesOf(orig, draft)).length > 0;
export const refOf = (t) => (t.scope === "servidor" ? `servidor#${t.code}` : `${t.project}#${t.code}`);
export const crumbsOf = (t) => [{ label: "Tarefas", href: "#/tarefas" }, { label: t.scope === "servidor" ? "servidor" : t.project || "sem projeto" }, { label: `${t.code} · ${t.title}` }];

/** What helps when writing a task; shown beside the text. */
export const TASK_TIPS = [
  ["Resultado primeiro", "A primeira linha diz o que fica pronto, em uma frase."],
  ["Passos em lista", "Um item por passo, no formato `- [ ] passo`: dá para fazer e conferir um de cada vez."],
  ["Onde olhar", "Cite a tela, o arquivo ou o link. Quem pegar a tarefa não deve precisar adivinhar."],
  ["Sem segredos", "Nunca cole senha, token ou chave no texto."],
];

/** deps = { api, notify, reload, askAgent, confirm } (all injectable for tests). */
export function openTaskEditor(task, deps) {
  const { api, notify = () => {}, reload = () => {}, askAgent, confirm = confirmDialog } = deps;
  let orig = task;
  const draft = draftOf(task);
  let saving = false;
  const problem = h("div", { class: "z-docedit__notice", role: "alert", "data-slot": "problem" });

  const ed = docEditor({ text: draft.body, label: "Texto da tarefa em markdown", placeholder: "Descreva a tarefa", onText: (t) => { draft.body = t; touch(); } });

  const sel = (label, options, value, onChange) => {
    const s = h("select", { "aria-label": label }, options.map(([v, l]) => h("option", { value: v }, l)));
    s.value = value;
    s.addEventListener("change", () => onChange(s.value));
    return h("label", { class: "z-field" }, h("span", { class: "z-field__label" }, label), h("span", { class: "z-input z-select" }, s));
  };
  const deps_ = h("input", { type: "text", "aria-label": "Depende dos códigos", placeholder: "01, 02", autocomplete: "off" });
  deps_.value = draft.depends_on;
  deps_.addEventListener("input", () => { draft.depends_on = deps_.value; touch(); });
  const aside = [
    h("h3", { class: "z-docedit__aside-title" }, "Estado da tarefa"),
    sel("Estado", TASK_STATUS.map((s) => [s, STATUS_LABEL[s] || s]), draft.status, (v) => { draft.status = v; touch(); }),
    sel("Prioridade", [["", "sem prioridade"], ...TASK_PRIORITY.map((p) => [p, p])], draft.priority, (v) => { draft.priority = v; touch(); }),
    h("label", { class: "z-field" }, h("span", { class: "z-field__label" }, "Depende dos códigos"), h("span", { class: "z-input" }, deps_)),
    h("h3", { class: "z-docedit__aside-title" }, "Como escrever uma boa tarefa"),
    TASK_TIPS.map(([t, d]) => h("p", null, h("strong", null, `${t}: `), d)),
  ];

  const win = docWindow({
    title: { value: draft.title, label: "Título da tarefa", onInput: (v) => { draft.title = v; touch(); } },
    crumbs: crumbsOf(task), notice: problem, toolbar: ed.toolbar, tabs: ed.tabs, onTab: ed.onTab, footer: ed.meta, aside,
    ask: { label: "Pedir a um agente", title: "Pede a um agente para melhorar, resumir ou trocar o texto desta tarefa (não executa a tarefa)", onclick: () => askAgent && askAgent(taskTextContext({ task: orig, ref: refOf(orig) }), { notify }) },
    primary: { label: "Salvar", disabled: true, onclick: () => save() },
    isDirty: () => isDirty(orig, draft),
    confirmClose: () => confirm({ title: "Fechar sem salvar?", body: "Há mudanças que ainda não foram salvas nesta tarefa.", confirmLabel: "Fechar sem salvar", danger: true }),
  });
  function touch() { win.setPrimary({ label: "Salvar", disabled: saving || !isDirty(orig, draft) }); }
  win.dlg.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); save(); } });
  ed.focus();

  async function save() {
    if (saving || !isDirty(orig, draft)) return;
    const errors = validateTask(draft, { editing: true });
    if (Object.keys(errors).length) {
      problem.replaceChildren(alertBox("fail", "Corrija antes de salvar", Object.values(errors).join(" ")));
      return;
    }
    saving = true;
    problem.replaceChildren();
    win.setPrimary({ label: "Salvando…", disabled: true });
    try {
      const saved = await api(`tasks/${orig.id}`, { method: "PATCH", body: changesOf(orig, draft) });
      orig = { ...orig, ...saved };
      notify("ok", "Tarefa salva", `${refOf(orig)} ${orig.title}`);
      reload();
      saving = false;
      win.setPrimary({ label: "Salvo", disabled: true });
    } catch (err) {
      saving = false;
      problem.replaceChildren(alertBox("fail", "Não foi possível salvar", `${errorMessage(err)} O que você escreveu continua aqui.`));
      touch();
    }
  }
  return win;
}
