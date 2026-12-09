// The final report of an agent run: what it did, what it did not do, what it needs from the user, and what git shows.
// Shared by the toast, the agents panel and the task dialog. API text enters only through h().
import { h } from "./dom.js";
import { linkifyRefs } from "./refs.js";
import { deliveryActionsView } from "./delivery-actions-ui.js";

const SECTIONS = [["feito", "Feito"], ["nao_feito", "Não feito"], ["precisa", "Precisa de você"], ["encaminhamento", "Próxima etapa"]];

/** One-line summary for lists: "3 feitos · 1 não feito · 1 precisa de você". */
export function reportLine(report, taskStatus) {
  if (taskStatus === "feita") return "Relatório histórico";
  if (!report) return "";
  if (!report.structured) {
    if (report.timed_out) {
      const m = Number(report.limit_min);
      return Number.isFinite(m) && m > 0 ? `Tempo esgotado (${Math.round(m)} min)` : "Tempo esgotado antes do relatório";
    }
    return "Sem relatório no formato pedido";
  }
  const n = (k) => (report[k] || []).length;
  const del = (report.delegations || []).length;
  return [`${n("feito")} ${n("feito") === 1 ? "feito" : "feitos"}`, del ? `${del} ${del === 1 ? "delegado" : "delegados"}` : "", n("nao_feito") ? `${n("nao_feito")} não feito` : "", n("precisa") ? `${n("precisa")} precisa de você` : ""].filter(Boolean).join(" · ");
}

/** The git facts as short sentences, or [] when unknown. */
export function gitLines(report) {
  const g = report && report.git;
  if (!g) return [];
  const out = [g.commits.length ? `${g.commits.length} ${g.commits.length === 1 ? "commit novo" : "commits novos"}: ${g.commits.slice(0, 3).join("; ")}` : "Nenhum commit novo"];
  if (g.dirty > 0) out.push(`${g.dirty} ${g.dirty === 1 ? "arquivo" : "arquivos"} alterado(s) sem commit`);
  return out;
}

/** DOM of the report. `title` is optional ("Execução #7 · claude"). `jobId`/`api`/`follow` enable the delivery action buttons. */
export function reportView(report, { taskStatus, panel, archived = false, title = "", jobId = null, api = null, follow = null } = {}) {
  if (!report) return h("p", { class: "app-sub" }, "Esta execução não deixou relatório.");
  const historical = archived || taskStatus === "feita";
  const kids = [];
  if (historical && !archived) kids.push(h("strong", null, "Tarefa concluída. Este relatório mostra o que estava pendente na data da execução."));
  if (title) kids.push(h("strong", null, title));
  if (!report.structured) {
    if (report.timed_out) {
      const m = Number(report.limit_min);
      const dur = Number.isFinite(m) && m > 0 ? ` (${Math.round(m)} min)` : "";
      kids.push(h("p", { class: "app-sub" }, `A execução atingiu o limite de tempo${dur} e foi interrompida antes do relatório final. Última saída capturada:`));
      kids.push(h("pre", { class: "app-job-log" }, ...linkifyRefs(report.text || "(nenhuma saída enviada antes do corte de tempo)")));
    } else {
      kids.push(h("p", { class: "app-sub" }, "O agente não usou o formato pedido. Este é o fim da resposta dele:"));
      kids.push(h("pre", { class: "app-job-log" }, ...linkifyRefs(report.text || "(sem texto)")));
    }
  } else {
    for (const [key, label] of SECTIONS) {
      const items = report[key] || [];
      if (!items.length) continue;
      kids.push(h("section", { class: "rr__sec", "data-sec": key }, h("h5", { class: "rr__head" }, historical && key !== "feito" ? ({ nao_feito: "Pendências na época", precisa: "Solicitações na época", encaminhamento: "Próximos passos previstos na época" })[key] : label), h("ul", { class: "rr__list" }, items.map((i) => h("li", null, ...linkifyRefs(i)))), key === "precisa" && !historical ? panel : null));
    }
    const dels = report.delegations || [];
    if (dels.length) {
      const describe = (d) => {
        const st = d.status === "proposta" ? "espera você aprovar" : d.job_id ? "rodando / na fila" : d.status || "";
        return `${d.ref} (${d.mode || "retomar"} — ${st})`;
      };
      kids.push(h("section", { class: "rr__sec", "data-sec": "delegations" }, h("h5", { class: "rr__head" }, "Delegado para outro projeto"),
        h("ul", { class: "rr__list" }, dels.map((d) => h("li", null, ...linkifyRefs(describe(d)))))));
    }
    const derrs = report.delegation_errors || [];
    if (derrs.length) {
      kids.push(h("section", { class: "rr__sec", "data-sec": "delegation_errors" }, h("h5", { class: "rr__head" }, "Delegação recusada"),
        h("ul", { class: "rr__list" }, derrs.map((e) => h("li", null, ...linkifyRefs(String(e)))))));
    }
    if (!kids.length) kids.push(h("p", { class: "app-sub" }, "O relatório veio vazio."));
  }
  if (panel && (historical || !report.structured || !report.precisa?.length)) kids.unshift(panel);
  const actions = !historical && deliveryActionsView(report, { jobId, api, follow });
  if (actions) kids.push(actions);
  const git = gitLines(report);
  if (git.length) kids.push(h("section", { class: "rr__sec", "data-sec": "git" }, h("h5", { class: "rr__head" }, "No git (conferido pelo cockpit)"), h("ul", { class: "rr__list" }, git.map((l) => h("li", null, l)))));
  return h("div", { class: "rr z-stack z-gap-3" }, kids);
}
