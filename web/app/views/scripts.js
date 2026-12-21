import { api } from "/cockpit/lib/cockpit-api.js";
import { filterSelect } from "../lib/crud.js";
import { docShell } from "../lib/doc-shell.js";
import { h } from "../lib/dom.js";
import { errorMessage, loadAll } from "../lib/errors.js";
import { filterList, makeViewStore, searchBox } from "../lib/smart-search.js";
import { blockError, button, dataTable } from "../lib/ui.js";

const store = makeViewStore("cockpit.scripts.view", { q: "", project: "", language: "" });
const links = [["Quem chama", "called_by"], ["Chamadas durante a execução", "calls"], ["O que acontece depois", "after"]];
const plainColumn = (label, key) => ({ label, value: (s) => s[key], cell: (s) => s[key] });
const terms = (s) => [s.name, s.description, s.path, s.project_label, ...links.flatMap(([, key]) => s[key])];

async function openEditor(host, script) {
  host.replaceChildren(h("p", { role: "status" }, "Carregando script…"));
  try {
    const endpoint = `scripts/${encodeURIComponent(script.name)}`;
    const source = await api(endpoint, { redirectOn401: false });
    const code = h("textarea", { class: "z-docedit__source app-mono", spellcheck: "false", "aria-label": "Código do script" });
    code.value = source.content;
    const reason = h("input", { type: "text", maxlength: "500", "aria-label": "Motivo da alteração" });
    const status = h("p", { role: "status" });
    const editor = docShell({
      title: script.name, crumbs: [{ label: "Scripts" }, { label: script.project_label }],
      body: code, footer: status,
      notice: h("p", { class: "app-sub" }, script.path),
      aside: h("div", { class: "z-stack z-gap-3" },
        ...links.map(([label, key]) => h("section", null, h("h3", null, label),
          script[key].length ? h("ul", null, script[key].map((value) => h("li", null, value))) : h("p", null, "Sem disparo automático registrado."))),
        h("label", null, "Motivo da alteração", reason)),
      onCloseClick: () => {
        if (code.value === source.content || window.confirm("Descartar a edição deste script?")) host.replaceChildren();
      },
      primary: { label: "Propor edição", onclick: async () => {
        if (code.value === source.content || reason.value.trim().length < 3) {
          status.textContent = "Edite o código e descreva o motivo.";
          return;
        }
        editor.setPrimary({ disabled: true });
        try {
          const result = await api(`${endpoint}/propose`, { method: "POST",
            body: { revision: source.revision, content: code.value, reason: reason.value.trim() } });
          status.replaceChildren(h("a", { href: `#/tarefas?q=${encodeURIComponent(`${script.project}#${result.code}`)}` },
            `Proposta ${result.code} criada para revisão`));
          code.readOnly = true;
          source.content = code.value;
        } catch (err) {
          status.textContent = errorMessage(err);
          editor.setPrimary({ disabled: false });
        }
      } },
    });
    host.replaceChildren(editor.host);
    code.focus();
  } catch (err) {
    host.replaceChildren(blockError("Script indisponível", err));
  }
}

export default {
  title: "Scripts",
  load: () => loadAll({ scripts: () => api("scripts") }),
  render(data) {
    if (!data.scripts.ok) return blockError("Scripts indisponíveis", data.scripts.error);
    const scripts = data.scripts.data.scripts;
    const view = store.load(sessionStorage);
    const editor = h("div");
    const rows = h("div");
    const paint = () => {
      store.save(sessionStorage, view);
      const shown = filterList(scripts, view.q, terms).filter((s) =>
        (!view.project || s.project_label === view.project) && (!view.language || s.language === view.language));
      const table = dataTable({
        title: "Scripts", label: "Scripts do projeto", rows: shown, pageSize: 25, searchLabel: "Filtrar tabela",
        emptyText: "Nenhum script com esses filtros.",
        columns: [
          { label: "Script", value: (s) => s.name, cell: (s) => button(s.name, { onclick: () => {
            if (!editor.querySelector("textarea") || window.confirm("Trocar o script aberto?")) openEditor(editor, s);
          } }) },
          plainColumn("Projeto", "project_label"),
          plainColumn("Linguagem", "language"),
          plainColumn("Função", "description"),
        ],
      });
      table.querySelector(".z-table__search").hidden = true;
      rows.replaceChildren(table);
    };
    const select = (label, key, field) => filterSelect({ label, value: view[key],
      options: [{ value: "", label: "Todos" }, ...[...new Set(scripts.map((s) => s[field]))].sort().map((value) => ({ value, label: value }))],
      onChange: (value) => { view[key] = value; paint(); } });
    const search = searchBox({ value: view.q, placeholder: "Buscar script, chamada ou LLM",
      onInput: (q) => { view.q = q; paint(); } });
    search.setAttribute("aria-label", "Buscar scripts");
    paint();
    return h("div", { class: "app-screen z-stack z-gap-3" },
      h("p", { class: "app-sub" }, "Abra um script para consultar o código, a cadeia de chamadas e propor uma edição."),
      editor, h("div", { class: "z-cluster z-gap-3" }, search, select("Projeto", "project", "project_label"), select("Linguagem", "language", "language")), rows);
  },
};
