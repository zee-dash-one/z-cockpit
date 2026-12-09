// The text part of the document editor: the toolbar and the two tabs, Markdown (plain text) and Prévia (rendered, editable),
// over one Markdown string. Used by the task editor and the Conhecimento editor, so both edit text the same way.
//   const ed = docEditor({ text, onText, split });  docShell({ tabs: ed.tabs, onTab: ed.onTab, toolbar: ed.toolbar, footer: ed.meta, ... })
// `split(text) -> { head, body }` keeps a header (the front matter) out of the rendered view, byte for byte.
import { h } from "./dom.js";
import { createRichEditor } from "./rich-editor.js";
import { linePrefix, wrapSelection } from "./md-edit-ops.js";
import { splitHead } from "./rich-md.js";

const TOOLS = [
  { id: "h1", label: "H1", title: "Título (H1)" }, { id: "h2", label: "H2", title: "Subtítulo (H2)" }, { id: "h3", label: "H3", title: "Seção (H3)" },
  { id: "p", label: "Texto", title: "Texto comum" }, "|",
  { id: "ul", label: "• Lista", title: "Lista com marcadores" }, { id: "ol", label: "1. Lista", title: "Lista numerada" }, { id: "quote", label: "Citação", title: "Citação" }, "|",
  { id: "bold", label: "N", title: "Negrito (Ctrl+B)", strong: true }, { id: "italic", label: "I", title: "Itálico (Ctrl+I)", em: true }, { id: "code", label: "</>", title: "Código no meio do texto" },
];
const MARK = { bold: "**", italic: "*", code: "`" };

/** docEditor({ text, onText(text), split, label, placeholder }) -> { tabs, onTab, toolbar, meta, textarea, rich, getText, setText, focus, active } */
export function docEditor({ text = "", onText = () => {}, split = splitHead, label = "Texto em Markdown", placeholder = "Escreva aqui" } = {}) {
  let value = String(text);
  let head = "";
  let tab = "md";
  let readonly = false;

  const ta = h("textarea", { class: "z-docedit__source", spellcheck: "false", autocomplete: "off", "aria-label": label });
  ta.value = value;
  ta.addEventListener("input", () => { value = ta.value; onText(value); });

  const rich = createRichEditor({ label: "Texto renderizado (editável)", placeholder, onChange: (body) => { value = head + body; ta.value = value; onText(value); } });
  const headBox = h("details", { class: "z-docedit__head" });
  const bigNote = h("p", { class: "z-docedit__notice", role: "note" });
  const richPanel = h("div", { class: "z-docedit__panel" }, headBox, bigNote, rich.node);

  function paintRich() {
    const parts = split(value);
    head = parts.head;
    const r = rich.load(parts.body);
    headBox.hidden = !head;
    headBox.replaceChildren(...(head ? [h("summary", null, "Cabeçalho do documento (somente na aba Markdown)"), h("pre", null, head)] : []));
    bigNote.hidden = r.ok;
    bigNote.textContent = r.ok ? "" : "Este texto é grande demais para a prévia editável. Edite na aba Markdown.";
    rich.node.hidden = !r.ok;
    paintTools();
  }

  // ---- toolbar: the same buttons act on whichever tab is open
  const buttons = new Map();
  function run(id) {
    if (tab === "rich") { rich.command(id); return; }
    const s = ta.selectionStart;
    const e = ta.selectionEnd;
    const r = MARK[id] ? wrapSelection(ta.value, s, e, MARK[id]) : linePrefix(ta.value, s, e, id);
    ta.value = r.text;
    ta.setSelectionRange(r.start, r.end);
    ta.focus();
    value = ta.value;
    onText(value);
  }
  const toolbar = h("div", { class: "z-docedit__toolbar", role: "toolbar", "aria-label": "Formatação do texto" },
    TOOLS.map((t) => {
      if (t === "|") return h("span", { class: "z-docedit__sep", "aria-hidden": "true" });
      const b = h("button", { type: "button", class: "z-docedit__tool", title: t.title, "aria-label": t.title, "data-tool": t.id },
        t.strong ? h("strong", null, t.label) : t.em ? h("em", null, t.label) : t.label);
      b.addEventListener("mousedown", (e) => e.preventDefault()); // keeps the selection in the text
      b.addEventListener("click", () => run(t.id));
      buttons.set(t.id, b);
      return b;
    }));
  function paintTools() { const off = readonly || (tab === "rich" && !rich.ok); for (const b of buttons.values()) b.disabled = off; }

  const counter = h("span", null, "");
  const meta = h("div", { class: "z-docedit__meta" }, counter, h("span", null, "Ctrl+S salva"));
  const paintCounter = () => { counter.textContent = `${Array.from(value).length} caracteres · ${value ? value.split("\n").length : 0} linhas`; };
  ta.addEventListener("input", paintCounter);
  rich.node.addEventListener("input", paintCounter);
  paintCounter();

  return {
    tabs: [{ id: "md", label: "Markdown", panel: ta }, { id: "rich", label: "Prévia", panel: richPanel }],
    toolbar, meta, textarea: ta, rich,
    onTab(id) {
      tab = id;
      if (id === "rich") { paintRich(); rich.focus(); } else { ta.value = value; paintTools(); if (ta.focus) ta.focus(); }
    },
    /** Freezes or releases the whole editor (a proposal in flight, no permission). */
    setReadonly(on) {
      readonly = !!on;
      if (on) ta.setAttribute("disabled", ""); else ta.removeAttribute("disabled");
      rich.node.setAttribute("contenteditable", on ? "false" : "true");
      for (const b of buttons.values()) b.disabled = readonly || (tab === "rich" && !rich.ok);
    },
    getText: () => value,
    /** Replaces the whole text from outside (e.g. a template regenerated from fields). */
    setText(t) { value = String(t); ta.value = value; paintCounter(); if (tab === "rich") paintRich(); },
    focus() { const el = tab === "rich" ? rich.node : ta; if (el.focus) el.focus(); },
    active: () => tab,
  };
}
