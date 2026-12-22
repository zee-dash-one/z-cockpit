// The Quotas board (DOM). Each agent is a card: up to 3 native meters (<meter class="z-progress">, coloured by the user's thresholds),
// the other rows as compact numbers, and a <details> with every row as a z-meter bar. Filters re-render the list in place from the
// saved view (sessionStorage), so they never depend on a new fetch and survive the 5 s refresh and tab switches.
import { h, icon } from "./dom.js";
import { GLYPH, whenBadge } from "./status-ui.js";
import { meter, empty } from "./ui.js";
import { ageSince, ageText, pctText, compactNumber, parseTs } from "./format.js";
import { AGENT_PROVIDER, highlightParts } from "./quota-search.js";
import { accountQuotas, boardModel, loadView, saveView, topMeters, restRows, rowLabel, compactLine, sharedTs, latestTs, classify, groupState, noCeiling, allRows, isFreeHits, isPercentMetric, METRIC_WORD, STATE_WORD, officialUsageLine, renewalLine } from "./quota-view.js";
import { quotaAgents, groupQuotas } from "./pulse.js";
import { nextId } from "./ui.js";


/** Text with the query hits wrapped in <mark> (text nodes only, never markup). */
export function marked(text, query) {
  const parts = highlightParts(text, query);
  return parts.length ? parts.map((p) => (p.hit ? h("mark", { class: "qa-hit" }, p.text) : p.text)) : [String(text ?? "")];
}

export { whenBadge };

function valueText(q, state) {
  const c = compactLine(q);
  if (isPercentMetric(q)) return c.pct;
  return noCeiling(q) ? `sem limite · ${c.amount}` : `${pctText(q.pct)} · ${c.amount}`;
}

function nativeMeter(q, th, state, label) {
  const known = typeof q.pct === "number" && !noCeiling(q);
  const pct = known ? Math.max(0, Math.min(100, q.pct)) : 0;
  const usable = th && th.enabled !== false && typeof th.warn_pct === "number" && typeof th.danger_pct === "number" && state;
  // no threshold configured (or stale): a neutral <progress>, never a colour verdict
  if (!usable) return h("progress", { class: "z-progress", max: 100, value: pct, "aria-label": label }, pctText(q.pct));
  return h("meter", { class: "z-progress", min: 0, max: 100, low: th.warn_pct - 0.0001, high: th.danger_pct, optimum: 0, value: pct, "aria-label": label }, pctText(q.pct));
}

function meterBlock(q, th, stale, query, whenNode, label = rowLabel(q)) {
  const state = classify(q, th, stale);
  return h("div", { class: "qa-meter", "data-state": state || undefined },
    h("div", { class: "qa-meter__head" },
      h("span", { class: "qa-meter__label" }, marked(label, query)),
      h("span", { class: "qa-meter__value" }, state ? h("span", { class: "qa-glyph", title: STATE_WORD[state], "aria-label": STATE_WORD[state] }, GLYPH[state]) : null, valueText(q, state), whenNode)),
    nativeMeter(q, th, state, `${label}: ${valueText(q, state)}${state ? ` (${STATE_WORD[state]})` : ""}`));
}

function officialMeter(slot, th, stale, query, now) {
  const { row, label } = slot;
  if (!row) {
    return h("div", { class: "qa-meter", "aria-disabled": "true" },
      h("div", { class: "qa-meter__head" },
        h("span", { class: "qa-meter__label" }, marked(label, query)),
        h("span", { class: "app-sub" }, "Sem medição")),
      h("div", { class: "qa-meter__track", "aria-hidden": "true" }));
  }
  const unavailable = row.available === false;
  const state = classify(row, th, stale || unavailable);
  const usage = officialUsageLine(row);
  return h("div", { class: "qa-meter", "data-state": state || undefined, "data-official": "claude" },
    h("div", { class: "qa-meter__head" },
      h("span", { class: "qa-meter__label" }, marked(label, query)),
      h("span", { class: "qa-meter__value" }, state ? h("span", { class: "qa-glyph", title: STATE_WORD[state], "aria-label": STATE_WORD[state] }, GLYPH[state]) : null, usage)),
    nativeMeter(row, th, state, `${label}: ${usage}${state ? ` (${STATE_WORD[state]})` : ""}`),
    h("p", { class: "app-sub qa-renew" }, renewalLine(row.reset_at, now)),
    unavailable ? h("p", { class: "app-sub" }, "Leitura oficial indisponível; última coleta válida preservada.") : null);
}

function officialStamp(rows) {
  const stamps = rows.filter(Boolean).map((q) => q.ts).filter(Boolean);
  if (!stamps.length) return null;
  return stamps.reduce((best, ts) => (parseTs(ts) > parseTs(best) ? ts : best));
}

function numberRow(q, th, stale, query, whenNode) {
  const state = classify(q, th, stale);
  const glyph = state ? h("span", { class: "qa-glyph", title: STATE_WORD[state], "aria-label": STATE_WORD[state] }, GLYPH[state]) : null;
  // OpenCode: no published ceiling, so "sem limite · N pedidos" in the numbers; the free-limit counter is "N vez(es) hoje", no meter
  if (isFreeHits(q)) {
    const label = rowLabel(q);
    return h("li", { class: "qa-num", "data-state": state || undefined },
      h("span", { class: "qa-num__label" }, marked(label, query)),
      h("span", { class: "qa-num__pct" }, glyph),
      h("span", { class: "qa-num__amount" }, `${q.used} ${q.used === 1 ? "vez" : "vezes"} hoje`),
      whenNode || null);
  }
  const c = compactLine(q);
  const label = `${rowMetric(q)} ${c.window}`;
  const opencodeReqs = q.agent === "opencode" && q.metric === "requests" && noCeiling(q);
  return h("li", { class: "qa-num", "data-state": state || undefined },
    h("span", { class: "qa-num__label" }, marked(label, query)),
    h("span", { class: "qa-num__pct" }, glyph, c.pct),
    h("span", { class: "qa-num__amount" }, opencodeReqs ? `${compactNumber(q.used)} pedidos (free)` : isPercentMetric(q) ? "" : c.amount),
    whenNode || null);
}
const rowMetric = (q) => (q.metric === "tokens" ? "tokens" : q.metric === "requests" ? "req." : METRIC_WORD[q.metric] || q.metric);

function detailRow(q, th, stale, query, whenNode) {
  const state = classify(q, th, stale);
  const label = rowLabel(q);
  const el = meter({ label, pct: noCeiling(q) ? null : q.pct, state, text: valueText(q, state), segments: 24 });
  // the visible label gets the search highlight; the aria-label stays plain
  const head = el.firstChild;
  if (head && head.firstChild) head.firstChild.replaceChildren(...marked(label, query));
  return h("li", null, el, whenNode ? h("div", { class: "qa-detail-when" }, whenNode) : null);
}

function accountMeter({ row, label }, th, stale, query, per) {
  if (row) return meterBlock(row, th, stale, query, per(row), label);
  return h("div", { class: "qa-meter", "aria-disabled": "true" },
    h("div", { class: "qa-meter__head" },
      h("span", { class: "qa-meter__label" }, marked(label, query)),
      h("span", { class: "app-sub" }, label === "Fable" ? "Indisponível" : "Sem medição")),
    h("div", { class: "qa-meter__track", "aria-hidden": "true" }));
}

export function compactAccountQuotas(agent, rows, th, stale = false) {
  const account = accountQuotas(agent, rows);
  if (!account) return null;
  return h("div", { class: "qa-compact" },
    account.main.map((slot) => {
      const { row, label } = slot;
      const name = slot.short || label.replace(/^Gemini /, "");
      const pct = row ? Math.max(0, Math.min(100, row.pct)) : null;
      return h("div", { class: "agbell__limit qa-compact__row", "data-tone": row ? classify(row, th, stale) || "neutral" : "neutral" },
        h("span", { class: "bell__meta" }, name),
        h("div", { class: "agbell__bar", role: row ? "meter" : "img", "aria-label": row ? label : `${label}: sem medição`,
          "aria-valuemin": row ? 0 : undefined, "aria-valuemax": row ? 100 : undefined, "aria-valuenow": pct ?? undefined },
        row ? h("div", { class: "agbell__fill", style: { "--z-value": pct } }) : null));
    }),
    account.others ? h("span", { class: "bell__meta" }, account.others) : null);
}

function card(g, ctx) {
  const { th, stale, query, rows, now } = ctx;
  const account = accountQuotas(g.agent, rows);
  const top = account ? account.main.map(({ row }) => row).filter(Boolean) : topMeters(g, th, { stale });
  const rest = g.agent === "agy" ? [] : restRows(g, top).filter((q) => !account || !["plan", "fable"].includes(q.metric));
  const shared = sharedTs(g);
  const per = (q) => (shared ? null : q.ts ? whenBadge(q.ts, stale) : null);
  const gs = account ? groupState({ agent: g.agent, cotas: top, limites: [] }, th, stale) : groupState(g, th, stale);
  const prov = AGENT_PROVIDER[g.agent];
  const official = g.agent === "claude";
  const officialRows = official ? account.main.map(({ row }) => row) : [];
  const officialTs = official ? officialStamp(officialRows) : null;
  const officialMissing = official && officialRows.every((row) => !row);
  const officialUnavailable = official && officialRows.some((row) => row && row.available === false);
  return h("section", { class: "z-panel qa-card", "data-state": gs || undefined, "aria-label": `Agente ${g.agent}` },
    h("header", { class: "qa-card__head" },
      h("div", { class: "qa-card__id" }, h("h2", { class: "qa-card__title" }, h("a", { class: "qa-card__link", href: `#/infra/quotas/${encodeURIComponent(g.agent)}`, "aria-label": `Abrir detalhes de ${g.agent}` }, marked(g.agent, query))), prov ? h("span", { class: "qa-card__prov" }, marked(prov, query)) : null),
      h("div", { class: "qa-card__meta" }, gs ? h("span", { class: "qa-state", "data-state": gs }, h("span", { class: "qa-glyph", "aria-hidden": "true" }, GLYPH[gs]), STATE_WORD[gs]) : null,
        official ? (officialTs ? whenBadge(officialTs, stale || officialUnavailable) : null) : shared ? whenBadge(shared, stale) : null)),
    official ? h("p", { class: "app-sub qa-official" }, officialMissing ? "Cota oficial · indisponível" : officialUnavailable ? "Cota oficial · leitura desatualizada" : "Cota oficial") : null,
    official ? h("div", { class: "qa-meters" }, account.main.map((slot) => officialMeter(slot, th, stale, query, now))) :
    account ? h("div", { class: "qa-meters" }, account.main.map((slot) => accountMeter(slot, th, stale, query, per))) :
    top.length ? h("div", { class: "qa-meters" }, top.map((q) => meterBlock(q, th, stale, query, per(q)))) : h("p", { class: "app-sub" }, "Nenhuma janela com limite definido."),
    account?.others ? h("p", { class: "app-sub" }, marked(account.others, query)) : null,
    official && rest.length ? h("p", { class: "app-sub qa-local" }, "Métricas locais") : null,
    rest.length ? h("ul", { class: "qa-nums", "aria-label": official ? "Métricas locais" : "Outras janelas" }, rest.map((q) => numberRow(q, th, stale, query, per(q)))) : null,
    h("a", { class: "qa-more app-link", href: `#/infra/quotas/${encodeURIComponent(g.agent)}` }, `Ver todos os ${allRows(g).length} itens`));
}

let shortcutInstalled = false;
function installShortcut() {
  if (shortcutInstalled || typeof document === "undefined") return;
  shortcutInstalled = true;
  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName || "")) return;
    const box = document.getElementById("quota-search");
    if (box) { e.preventDefault(); box.focus(); box.select(); }
  });
}

/**
 * The whole tab body: toolbar (search, agent, order, counter) and the card list.
 * opts: { rows, th, stale, store } where store is a Storage-like object (sessionStorage) or null.
 */
export function quotaBoard({ rows, th, stale, store, now = Date.now() }) {
  installShortcut();
  let view = loadView(store || { getItem: () => null, setItem: () => {} });
  const persist = () => { if (store) saveView(store, view); };
  const agents = quotaAgents(rows);
  if (view.agent && !agents.includes(view.agent)) view = { ...view, agent: "" };

  const searchId = "quota-search";
  const input = h("input", { id: searchId, type: "search", value: view.q, placeholder: "agy, claude, semanal, perigo...", autocomplete: "off", spellcheck: "false", "aria-describedby": "quota-count", "aria-keyshortcuts": "/" });
  input.value = view.q;
  const agentSel = h("select", { id: nextId("qa") }, [{ value: "", label: "todos" }, ...agents.map((a) => ({ value: a, label: a }))].map((o) => h("option", { value: o.value }, o.label)));
  agentSel.value = view.agent;
  const sortSel = h("select", { id: nextId("qa") }, [h("option", { value: "gravidade" }, "gravidade"), h("option", { value: "nome" }, "nome")]);
  sortSel.value = view.sort;
  const count = h("span", { id: "quota-count", class: "qa-count", role: "status", "aria-live": "polite" });
  const list = h("div", { class: "qa-grid" });
  const clearBtn = h("button", { type: "button", class: "z-btn z-btn--sm", onclick: () => { set({ q: "", agent: "" }); input.value = ""; agentSel.value = ""; input.focus(); } }, "Limpar filtros");

  const ctxFor = () => ({ th, stale, query: view.q, rows, now });

  function paint() {
    const m = boardModel(rows, view, th, stale);
    count.textContent = m.filtering ? `${m.agentsShown} de ${m.agentsTotal} agentes · ${m.itemsShown} de ${m.itemsTotal} itens` : `${m.agentsTotal} agentes · ${m.itemsTotal} itens`;
    clearBtn.hidden = !m.filtering;
    const ctx = ctxFor();
    if (!m.groups.length) {
      const what = view.q.trim() ? `Nada casa com "${view.q.trim()}".` : "Nenhuma quota para esse filtro.";
      list.replaceChildren(h("div", { class: "qa-empty" }, empty(what), h("button", { type: "button", class: "z-btn", onclick: clearBtn.onclick }, "Limpar filtros")));
    } else list.replaceChildren(...m.groups.map((g) => card(g, ctx)));
  }
  function set(patch) { view = { ...view, ...patch }; persist(); paint(); }

  input.addEventListener("input", () => set({ q: input.value }));
  input.addEventListener("keydown", (e) => { if (e.key === "Escape" && input.value) { e.preventDefault(); e.stopPropagation(); input.value = ""; set({ q: "" }); } });
  agentSel.addEventListener("change", () => set({ agent: agentSel.value }));
  sortSel.addEventListener("change", () => set({ sort: sortSel.value }));
  paint();

  const field = (label, control, grow) => h("div", { class: `z-field${grow ? " qa-grow" : ""}` }, h("label", { class: "z-field__label", for: control.id }, label), h("span", { class: control.tagName === "SELECT" ? "z-input z-select" : "z-input" }, control));
  const bar = h("div", { class: "app-toolbar qa-bar" }, field("Buscar", input, true), field("Agente", agentSel), field("Ordem", sortSel), h("div", { class: "qa-countwrap" }, count, clearBtn));
  return h("div", { class: "qa-board" }, bar, list);
}

/** Detail page of one agent (#/infra/quotas/<agent>): every row as a z-meter bar, no summaries. The top bar is a link back to the list. */
export function quotaDetail({ rows, th, stale, agent, now = Date.now() }) {
  const g = groupQuotas(rows, { agent, sort: "nome" })[0];
  const back = h("a", { class: "z-btn qa-back", id: "quota-back", href: "#/infra/quotas" }, icon("M15 5l-7 7 7 7"), "Voltar para todos os agentes");
  const bar = h("div", { class: "app-toolbar qa-bar" }, back);
  if (!g) return h("div", { class: "qa-board" }, bar, empty(`Sem dados do agente ${agent}.`));
  const shared = sharedTs(g);
  const prov = AGENT_PROVIDER[g.agent];
  const account = accountQuotas(agent, allRows(g));
  const placed = new Set(account?.detail.map(({ row }) => row).filter(Boolean));
  const per = (q) => shared || !q.ts ? null : whenBadge(q.ts, stale);
  const item = (q) => {
    const state = classify(q, th, stale);
    const label = rowLabel(q);
    const c = compactLine(q);
    const el = meter({ label, pct: noCeiling(q) ? null : q.pct, state, text: valueText(q, state), segments: 30 });
    const facts = isPercentMetric(q) ? c.pct : noCeiling(q) ? `${c.amount} usados · sem limite` : `${c.amount.replace("/", " de ")} · ${pctText(q.pct)}`;
    return h("li", { class: "qa-item" }, el, h("div", { class: "qa-item__foot app-sub" }, h("span", null, `${WINDOW_NAME[q.window] || q.window} · ${facts}`), shared || !q.ts ? null : whenBadge(q.ts, stale)));
  };
  const section = (title, list) => (list.length ? h("section", { class: "qa-section" }, h("h3", { class: "qa-section__title" }, title), h("ul", { class: "qa-detail-list" }, list.map(item))) : null);
  const official = agent === "claude";
  const officialRows = official ? account.main.map(({ row }) => row) : [];
  const officialTs = official ? officialStamp(officialRows) : null;
  const officialMissing = official && officialRows.every((row) => !row);
  const officialUnavailable = official && officialRows.some((row) => row && row.available === false);
  const localCotas = g.cotas.filter((q) => !placed.has(q) && !(official && ["plan", "fable"].includes(q.metric)));
  return h("div", { class: "qa-board" }, bar,
    h("div", { class: "qa-detailhead" },
      h("div", null, h("span", { class: "qa-card__prov" }, prov || "Agente"), h("p", { class: "app-sub" }, official ? (officialMissing ? "Cota oficial · indisponível" : officialUnavailable ? "Cota oficial · leitura desatualizada" : "Cota oficial") : "Janelas de cota entram no resumo e no RAG; limites de taxa (1 e 30 minutos) só informam. A API não informa quando cada janela renova.")),
      official ? (officialTs ? whenBadge(officialTs, stale || officialUnavailable) : null) : shared ? whenBadge(shared, stale) : null),
    official ? h("div", { class: "qa-meters" }, account.main.map((slot) => officialMeter(slot, th, stale, "", now))) :
    account ? h("div", { class: `qa-account-grid qa-account-grid--${account.columns}` },
      account.detail.map((slot) => accountMeter(slot, th, stale, "", per))) : null,
    section(official ? "Métricas locais" : account ? "Outros dados" : "Janelas de cota", localCotas),
    section("Janelas de limite (taxa)", g.limites));
}
const WINDOW_NAME = { "1m": "janela de 1 minuto", "30m": "janela de 30 minutos", "5h": "janela de 5 horas", daily: "janela diária", weekly: "janela semanal", monthly: "janela mensal" };
