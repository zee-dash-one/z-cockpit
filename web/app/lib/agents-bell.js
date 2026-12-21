// Header "agents working" button, next to the alert bell: how many agent runs are active across every project, a short list
// on click and a full-screen view with one bar of the used limit per agent. Reads only (GET jobs, agents/overview, thresholds);
// it does not depend on what this browser started, so it survives a reload. API text enters the page through h() only.
import { compactAccountQuotas } from "./quota-ui.js";
import { h, icon } from "./dom.js";
import { activeRuns, activeCount, limitOf, tone, sinceText, recentRuns } from "./active-agents.js";
import { jobState } from "./job-progress.js";
import { reportLine } from "./run-report-ui.js";
import { reportDialog, jobToasts } from "./job-toast.js";
import { pctText, dateTimeText } from "./format.js";
import { linkifyRefs, refNode } from "./refs.js";

const ICON_BOT = "M8 4h8a3 3 0 0 1 3 3v7a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3zM12 4V2M9.5 10v1M14.5 10v1M9 20h6M3 9v3M21 9v3";
const GROUP_WORD = { running: "Trabalhando", queued: "Na fila", waiting: "Esperando você" };
const WHY = { requested: "aguardando aprovação", approved: "na fila" };

export function createAgentsBell({ api, now = () => Date.now(), intervalMs = 5000, doc = globalThis.document } = {}) {
  const st = { runs: [], recent: [], quota: [], accountRows: [], quotaStale: true, th: null, failed: false, open: false, timer: null, inflight: null };
  const countEl = h("span", { class: "bell__count", hidden: true }, "");
  const btn = h("button", { type: "button", class: "bell__btn", "aria-expanded": "false", "aria-controls": "agents-panel", onclick: () => (st.open ? close(true) : open()) }, icon(ICON_BOT), countEl);
  const panel = h("div", { class: "bell__panel agbell__panel", id: "agents-panel", role: "region", "aria-label": "Agentes em execução", tabindex: "-1", hidden: true });
  const el = h("span", { class: "bell" }, btn, panel);

  function bar(run) {
    const account = compactAccountQuotas(run.agent, st.accountRows, st.th, st.quotaStale);
    if (account) return account;
    const lim = limitOf(run.agent, st.quota);
    if (!lim) return h("p", { class: "bell__meta" }, "Limite: sem medição para este agente");
    const t = tone(lim.pct, st.th);
    return h("div", { class: "agbell__limit", "data-tone": t },
      h("div", { class: "agbell__bar", role: "meter", "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": Math.round(lim.pct), "aria-label": `Limite usado de ${run.agent}`, style: { "--z-value": lim.pct } }, h("div", { class: "agbell__fill" })),
      h("span", { class: "bell__meta" }, `${pctText(lim.pct)} usado · ${lim.metric === "tokens" ? "tokens" : lim.metric === "plan" ? "plano" : "requisições"}, ${{ daily: "diário", weekly: "semanal", monthly: "mensal" }[lim.window] || lim.window}${lim.pct >= 100 ? " · limite atingido" : ""}`));
  }

  function row(run, full) {
    const when = run.notBefore ? `agendada para ${dateTimeText(run.notBefore)}` : run.group === "running" ? `há ${sinceText(run.since, now())}` : WHY[run.state] || "";
    const reason = run.group !== "running" && run.reason ? h("span", { class: "bell__meta agbell__reason", "data-reason": "" }, ...linkifyRefs(run.reason)) : null;
    return h("li", { class: "agbell__item", "data-group": run.group },
      h("div", { class: "bell__row" }, h("strong", null, run.agent), h("span", { class: "bell__meta" }, GROUP_WORD[run.group])),
      h("span", { class: "bell__title" }, "Tarefa ", refNode(run.task, () => { close(false); dlg && dlg.close(); }), " · ", h("a", { class: "app-link", href: "#/agentes/fila", onclick: () => { close(false); dlg && dlg.close(); } }, "ver na fila")),
      h("span", { class: "bell__meta" }, [full && run.project ? `Projeto ${run.project} · ` : "", when].join("")),
      reason,
      bar(run));
  }

  function recentList() {
    if (!st.recent.length) return "";
    return h("section", { class: "agbell__recent" }, h("h5", { class: "rr__head" }, "Terminaram há pouco"),
      h("ul", { class: "bell__list agbell__list" }, st.recent.map((r) => {
        const { label } = jobState(r.job);
        return h("li", { class: "agbell__item", "data-group": "ended", "data-state": r.state },
          h("div", { class: "bell__row" }, h("strong", null, r.agent), h("span", { class: "bell__meta" }, label)),
          h("span", { class: "bell__title" }, "Tarefa ", refNode(r.task, () => { close(false); dlg && dlg.close(); })),
          h("span", { class: "bell__meta" }, `${sinceText(r.endedAt, now())} atrás${r.report ? ` · ${reportLine(r.report, r.job.task_status)}` : ""}`),
          r.report ? h("button", { type: "button", class: "z-btn z-btn--sm", onclick: () => { close(false); dlg && dlg.close(); reportDialog(r.job, { agent: r.agent }); } }, "Ver relatório") : null);
      })));
  }

  function list(full) {
    if (!st.runs.length) return st.failed ? h("p", { class: "bell__note", role: "status" }, "Não consegui ler as execuções agora.") : "";
    return h("ul", { class: "bell__list agbell__list" }, st.runs.map((r) => row(r, full)));
  }

  let dlg = null;
  function openFull() {
    close(false);
    dlg = h("dialog", { class: "z-dialog agbell__full", "aria-labelledby": "agbell-title" },
      h("div", { class: "z-dialog__form" },
        h("h4", { class: "z-dialog__title", id: "agbell-title" }, "Agentes em execução"),
        h("div", { class: "z-dialog__body z-stack z-gap-3", id: "agbell-body" }),
        h("div", { class: "z-dialog__actions" }, h("a", { href: "#/agentes/fila", class: "z-btn", onclick: () => dlg.close() }, "Fila de execuções"), h("button", { type: "button", class: "z-btn", onclick: () => dlg.close() }, "Fechar"))));
    dlg.addEventListener("close", () => { dlg.remove(); dlg = null; });
    doc.body.appendChild(dlg);
    paint();
    dlg.showModal();
  }

  function paint() {
    const n = activeCount(st.runs);
    const label = st.failed && !st.runs.length ? "Agentes: não consegui ler as execuções" : n === 0 ? "Agentes: nenhum trabalhando agora" : `Agentes: ${n} ${n === 1 ? "trabalhando" : "trabalhando"} agora`;
    btn.setAttribute("aria-label", label);
    btn.setAttribute("title", label);
    btn.setAttribute("data-tone", n > 0 ? "ok" : "neutral");
    btn.setAttribute("data-busy", n > 0 ? "true" : "false");
    if (n > 0) { countEl.removeAttribute("hidden"); countEl.textContent = String(n); } else { countEl.setAttribute("hidden", ""); countEl.textContent = ""; }
    const waiting = st.runs.filter((r) => r.group === "waiting").length;
    panel.replaceChildren(
      h("div", { class: "bell__head" }, h("strong", null, "Agentes"), h("button", { type: "button", class: "z-btn", onclick: openFull }, "Tela cheia")),
      h("p", { class: "bell__sum" }, n ? `${n} ${n === 1 ? "em execução ou na fila" : "em execução ou na fila"}${waiting ? ` · ${waiting} esperando você` : ""}` : waiting ? `${waiting} esperando você` : "Nenhum trabalhando agora"),
      st.failed ? h("p", { class: "bell__note", role: "status" }, "Desatualizado: não deu para atualizar agora.") : "",
      list(false), recentList());
    const body = dlg && dlg.querySelector("#agbell-body");
    if (body) body.replaceChildren(h("p", { class: "bell__sum" }, `${n} em execução ou na fila, em todos os projetos.`), list(true), recentList());
  }

  function refresh() {
    if (st.inflight) return st.inflight;
    st.inflight = (async () => {
      try {
        const [jobs, ov, th, infra, collect] = await Promise.all([
          api("jobs?limit=100"), api("agents/overview").catch(() => null),
          api("settings/thresholds").catch(() => null),
          api("infra").catch(() => null), api("collect/status").catch(() => null),
        ]);
        jobToasts()?.syncTasks(jobs?.jobs || []);
        st.runs = activeRuns(jobs && jobs.jobs, now());
        st.recent = recentRuns(jobs && jobs.jobs, now());
        if (ov && Array.isArray(ov.quota)) st.quota = ov.quota;
        st.accountRows = infra?.quotas || [];
        st.quotaStale = collect?.collectors?.find((c) => c.name === "quotas")?.state !== "ok";
        if (th && th.effective) st.th = th.effective.quota || null;
        st.failed = false;
      } catch (_) { st.failed = true; } finally { st.inflight = null; }
      paint();
    })();
    return st.inflight;
  }

  function open() { st.open = true; panel.removeAttribute("hidden"); btn.setAttribute("aria-expanded", "true"); panel.focus(); return refresh(); }
  function close(focusBack) { if (!st.open) return; st.open = false; panel.setAttribute("hidden", ""); btn.setAttribute("aria-expanded", "false"); if (focusBack) btn.focus(); }
  const inside = (n) => { for (let x = n; x; x = x.parentNode) if (x === el) return true; return false; };
  doc.addEventListener("keydown", (e) => { if (st.open && e.key === "Escape") close(true); });
  doc.addEventListener("click", (e) => { if (st.open && !inside(e.target)) close(false); });
  doc.addEventListener("visibilitychange", () => { if (doc.visibilityState !== "hidden") refresh(); });
  st.timer = setInterval(() => { if (doc.visibilityState !== "hidden") refresh(); }, intervalMs);
  setInterval(() => { if (st.runs.length && doc.visibilityState !== "hidden") paint(); }, 1000); // elapsed time moves without asking again
  paint();
  return { el, refresh, open, close, state: st };
}
