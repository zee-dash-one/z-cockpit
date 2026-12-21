import { api } from "/cockpit/lib/cockpit-api.js";
import { filterSelect } from "../lib/crud.js";
import { docShell } from "../lib/doc-shell.js";
import { h } from "../lib/dom.js";
import { errorMessage, loadAll } from "../lib/errors.js";
import { filterList, makeViewStore, searchBox } from "../lib/smart-search.js";
import { scriptEndpoints } from "../lib/script-paths.js";
import { blockError, button, dataTable, panel } from "../lib/ui.js";

const store = makeViewStore("cockpit.scripts.view", { q: "", project: "", language: "" });
const links = [["Quem chama", "called_by"], ["Chamadas durante a execução", "calls"], ["O que acontece depois", "after"]];
const plainColumn = (label, key) => ({ label, value: (s) => s[key], cell: (s) => s[key] });
const terms = (s) => [s.name, s.description, s.path, s.project, s.project_label, ...(s.targets || []), ...links.flatMap(([, key]) => s[key])];

function metadata(script) {
  return h("div", { class: "z-stack z-gap-2" },
    h("p", { class: "app-sub app-break" }, script.path),
    script.description ? h("p", null, script.description) : null,
    ...links.filter(([, key]) => script[key].length).map(([label, key]) => {
      const items = script[key].map((value) => h("li", null, value));
      return h("section", null, h("h3", null, label), h("ul", null, items));
    }),
    (script.gaps || []).map((gap) => h("p", { class: "app-sub app-break" }, gap)));
}

async function openEditor(host, script) {
  host.replaceChildren(h("p", { role: "status" }, "Carregando script…"));
  try {
    const endpoints = scriptEndpoints(script);
    const source = await api(endpoints.source, { redirectOn401: false });
    const code = h("textarea", { class: "z-docedit__source app-mono", spellcheck: "false", "aria-label": "Código do script" });
    code.value = source.content;
    const reason = h("input", { type: "text", maxlength: "500", "aria-label": "Motivo da alteração" });
    const status = h("p", { role: "status" });
    const editor = docShell({
      title: script.name, crumbs: [{ label: "Scripts" }, { label: script.project_label }],
      body: code, footer: status,
      aside: h("div", { class: "z-stack z-gap-3" },
        metadata(script),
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
          const result = await api(endpoints.proposal, { method: "POST",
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
  render(data, route) {
    if (!data.scripts.ok) return blockError("Scripts indisponíveis", data.scripts.error);
    const scripts = data.scripts.data.scripts;
    const query = route?.params?.q;
    const view = query ? { q: query, project: "", language: "" } : store.load(sessionStorage);
    const editor = h("div");
    const rows = h("div");
    const paint = () => {
      store.save(sessionStorage, view);
      const exact = query && view.q === query && scripts.find((s) => s.path === query);
      const shown = (exact ? [exact] : filterList(scripts, view.q, terms)).filter((s) =>
        (!view.project || s.project_label === view.project) && (!view.language || s.language === view.language));
      const table = dataTable({
        title: "Scripts", label: "Scripts do projeto", rows: shown, pageSize: 25, searchLabel: "Filtrar tabela",
        emptyText: "Nenhum script com esses filtros.",
        columns: [
          { label: "Script", value: (s) => s.name, cell: (s) => button(s.name, { onclick: () => {
            if (editor.querySelector("textarea") && !window.confirm("Trocar o script aberto?")) return;
            if (s.editable !== false) openEditor(editor, s);
            else editor.replaceChildren(panel({ title: s.name }, metadata(s)));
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
      options: [{ value: "", label: "Todos" }, ...[...new Set(scripts.map((s) => s[field]).filter(Boolean))].sort().map((value) => ({ value, label: value }))],
      onChange: (value) => { view[key] = value; paint(); } });
    const search = searchBox({ value: view.q, placeholder: "Buscar script, chamada ou LLM",
      onInput: (q) => { view.q = q; paint(); } });
    search.setAttribute("aria-label", "Buscar scripts");
    paint();
    const linked = scripts.find((s) => s.path === query);
    if (linked) editor.replaceChildren(panel({ title: linked.name }, metadata(linked)));
    return h("div", { class: "app-screen z-stack z-gap-3" },
      h("p", { class: "app-sub" }, "Selecione um script para consultar as chamadas. Os scripts editáveis aceitam propostas de alteração."),
      editor, h("div", { class: "z-cluster z-gap-3" }, search, select("Projeto", "project", "project_label"), select("Linguagem", "language", "language")), rows);
  },
};
