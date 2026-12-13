// Sincronia com o GitHub: um botão que salva o que mudou no servidor, traz e envia; em conflito mostra o PR e o pedido
// a um agente. Quem roda o git é o servidor (git_sync); a tela pede, acompanha e mostra o resultado por repositório.
import { h } from "./dom.js";
import { button, alertBox, confirmDialog } from "./ui.js";
import { syncConflictContext } from "./agent-ask.js";
import { errorMessage } from "./errors.js";

const run = { busy: null, error: "" }; // sobrevive ao redesenho periódico: null, "*" (todos) ou o nome do repositório

// Repositório que a sincronia não toca (outro dono, branch sem origem) não pede atenção: só aparece na lista própria.
export const needsAttention = (r) => !r.blocked && !!(r.dirty || r.ahead || r.behind
  || (r.last && (r.last.status !== "ok" || r.last.committed || r.last.sent || r.last.received)));

export function facts(r) {
  return [r.dirty ? `${r.dirty} arquivo${r.dirty > 1 ? "s" : ""} não salvo${r.dirty > 1 ? "s" : ""}` : "",
    r.ahead ? `${r.ahead} a enviar` : "", r.behind ? `${r.behind} a trazer` : ""].filter(Boolean).join(" · ") || "em dia";
}

export function headline(rows) {
  const open = rows.filter((r) => !r.blocked);
  const dirty = open.filter((r) => r.dirty).length;
  const pending = open.filter((r) => !r.dirty && (r.ahead || r.behind)).length;
  const conflict = open.filter((r) => r.last && r.last.status === "conflict").length;
  return [conflict ? `${conflict} em conflito` : "", dirty ? `${dirty} com arquivos não salvos` : "",
    pending ? `${pending} fora de dia` : ""].filter(Boolean).join(" · ") || "Tudo em dia com o GitHub";
}

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

export async function requestSync(api, body, { tries = 900, every = 1000 } = {}) {
  const { id } = await api("git/sync", { method: "POST", body });
  for (let i = 0; i < tries; i += 1) {
    const r = await api(`git/sync/${id}`);
    if (r.state === "done") return r.results || [];
    if (r.state === "failed") throw new Error(r.message);
    await wait(every);
  }
  throw new Error("O serviço de sincronia não respondeu. O pedido fica guardado.");
}

const failure = (err) => (err && err.status === 403 ? "Só a sua sessão (hil) pode sincronizar." : (err && err.status ? errorMessage(err) : String((err && err.message) || err)));

/** O que o clique vai commitar (e o que publica), para a pessoa ver antes. null = nada a confirmar. */
export function preview(rows) {
  const dirty = rows.filter((r) => r.dirty && !r.blocked);
  const deploys = rows.filter((r) => r.deploys && r.branch === "main" && !r.blocked && (r.dirty || r.ahead));
  return dirty.length || deploys.length ? { dirty, deploys } : null;
}

const previewNode = ({ dirty, deploys }) => h("span", { class: "app-git__preview" },
  dirty.length ? h("span", null, "Estes arquivos serão salvos num commit e enviados:") : h("span", null, "Há commits para enviar."),
  dirty.map((r) => h("span", { class: "app-git__files" }, h("strong", null, `${r.repo} (${r.branch})`), ` ${r.files.slice(0, 8).join(", ")}${r.dirty > 8 ? ` e mais ${r.dirty - 8}` : ""}`)),
  deploys.length ? h("span", { class: "app-git__deploy" }, `Atenção: enviar publica o site de ${deploys.map((r) => r.repo).join(", ")}.`) : null);

/** `only`: nome de um repositório (página do projeto). `projects`: slugs que o cockpit conhece. */
export function gitPanel(data, { api, notify = () => {}, reload = () => {}, askAgent, only = null, projects = [], confirm = confirmDialog } = {}) {
  let rows = (data.repos || []).filter((r) => !only || r.repo === only);
  if (!rows.length) return null;
  const node = h("section", { class: "z-panel app-git", "aria-label": "GitHub" });

  async function sync(repo) {
    if (run.busy) return;
    run.busy = repo || "*";
    run.error = "";
    draw();
    try {
      await requestSync(api, { check: true }); // relê agora: a confirmação mostra o que existe neste instante
      const fresh = (await api("git")).repos.filter((r) => !repo || r.repo === repo);
      const seen = preview(fresh);
      if (seen && !(await confirm({ title: repo ? `Sincronizar ${repo}?` : "Sincronizar tudo?", body: previewNode(seen), confirmLabel: "Salvar e enviar" }))) return;
      const results = await requestSync(api, repo ? { repo } : {});
      const conflicts = results.filter((r) => r.status === "conflict");
      const skipped = results.filter((r) => r.status === "skipped");
      notify(conflicts.length ? "warn" : "ok", conflicts.length ? `Conflito em ${conflicts.map((r) => r.repo).join(", ")}` : "Sincronia concluída",
        skipped.length ? `${skipped.length} repositório(s) não foram mexidos; o motivo está na lista.` : "");
      const all = (await api("git")).repos;
      rows = all.filter((r) => !only || r.repo === only);
      reload();
    } catch (err) {
      run.error = failure(err);
    } finally {
      run.busy = null;
      draw();
    }
  }

  function line(r) {
    const c = r.last && r.last.status === "conflict" ? r.last.conflict : null;
    const state = r.blocked ? "ok" : c ? "conflict" : r.last && r.last.status === "skipped" ? "skipped" : r.dirty || r.ahead || r.behind ? "pending" : "ok";
    return h("li", { class: "app-git__row", "data-repo": r.repo, "data-state": state },
      h("div", { class: "app-git__main" },
        h("strong", null, r.repo), r.branch && r.branch !== "main" ? h("span", { class: "app-git__branch", title: "Sincroniza a própria branch; a main não é tocada" }, r.branch) : null,
        h("span", { class: "app-sub" }, r.blocked || facts(r)),
        r.last && !r.blocked ? h("span", { class: "app-git__last" }, r.last.message) : null),
      h("div", { class: "app-git__actions" },
        c && c.url ? h("a", { class: "z-btn z-btn--sm z-btn--primary", href: c.url, target: "_blank", rel: "noopener noreferrer" }, c.opened ? "Ver PR" : "Abrir PR") : null,
        c ? button("Pedir a um agente", { title: "Um agente explica o conflito e resolve na branch do PR (não use a MALICE: ela não enxerga os repositórios)",
          onclick: () => askAgent(syncConflictContext({ repo: r.repo, project: projects.includes(r.repo) ? r.repo : "z-server-01", conflict: c }), { notify }) }) : null,
        r.blocked ? null : button(run.busy === r.repo ? "Sincronizando…" : "Sincronizar", { disabled: !!run.busy, onclick: () => sync(r.repo) })));
  }

  function draw() {
    const shown = only ? rows : rows.filter(needsAttention);
    const rest = only ? [] : rows.filter((r) => !r.blocked && !needsAttention(r));
    const off = only ? [] : rows.filter((r) => r.blocked);
    node.replaceChildren(
      h("div", { class: "z-panel__head app-git__head" },
        h("h2", { class: "z-panel__title app-grow" }, "GitHub"),
        h("span", { class: "app-sub", role: "status" }, run.busy ? "Sincronizando… pode levar alguns segundos" : headline(rows)),
        only ? null : button(run.busy === "*" ? "Sincronizando…" : "Sincronizar tudo", { kind: "primary", small: false, disabled: !!run.busy, onclick: () => sync(null) })),
      h("div", { class: "app-git__body" },
        run.error ? alertBox("fail", "Não foi possível sincronizar", run.error) : null,
        shown.length ? h("ul", { class: "app-git__list" }, shown.map(line)) : null,
        rest.length ? h("details", { class: "app-git__rest" }, h("summary", null, `${rest.length} em dia`), h("ul", { class: "app-git__list" }, rest.map(line))) : null,
        off.length ? h("details", { class: "app-git__rest" }, h("summary", null, `${off.length} não sincronizado${off.length > 1 ? "s" : ""}`), h("ul", { class: "app-git__list" }, off.map(line))) : null));
  }
  draw();
  return node;
}
