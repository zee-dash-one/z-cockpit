// Infra & Quotas: a simple dashboard at #/infra (alerts + big numbers) and one page per tab: #/infra/<rede|quotas|backup|
// bancos|certificados|host|coletores>. Each tab loads only its own data; the tab is route.section (see lib/router.js).
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { REFRESH } from "../lib/config.js";
import { loadAll } from "../lib/errors.js";
import { panel, chip, levelChip, ageBadge, blockError, empty, dataTable, meter, kv, button, alertBox, confirmDialog } from "../lib/ui.js";
import { runForm, doWrite, filterSelect } from "../lib/crud.js";
import { dashboardCards, dashboardVerdict, probeCard, PROBE_GLYPH } from "../lib/infra-dash.js";
import { pulseBadges, INFRA_SECTIONS, groupQuotas, quotaAgents, isUnlimited, splitProvider } from "../lib/pulse.js";
import { validateTarget, targetCreateBody, targetPatchBody, mapNetworkError, NET_MAX_TARGETS } from "../lib/forms.js";
import { agoText, ageText, compactNumber, pctText, sizeText, stateFromThresholds } from "../lib/format.js";
import { errorMessage } from "../lib/errors.js";
import { pickMetric, LIVE_SUB } from "../lib/live.js";
import { networkSummary, networkRows } from "../lib/network-summary.js";
import { readWindow, trafficCard, trafficError, isAnimated, windowOf, DELAY_NOTE } from "../lib/traffic.js";
import { trafficPanel, legend, windowPicker, trafficMini } from "../lib/traffic-ui.js";
import { turboButton } from "../lib/turbo-ui.js";

const store = () => { try { return sessionStorage; } catch (_) { return null; } };

export const refresh = { intervalMs: REFRESH.fastMs };

const COLLECTOR_TONE = { ok: "neutral", stale: "warn", failed: "fail", unknown: "neutral" };
const COLLECTOR_WORD = { ok: "em dia", stale: "desatualizado", failed: "falhou", unknown: "nunca rodou" }; // freshness of the collector, not health
const quotaView = { agent: "", sort: "uso" }; // filters survive refreshes
const WINDOW_WORD = { "1m": "1 minuto", "30m": "30 minutos", daily: "diária", weekly: "semanal", monthly: "mensal" };

const TAB_LABEL = Object.fromEntries(INFRA_SECTIONS.map((t) => [t.id, t.label]));
const tabOf = (route) => (route && route.section) || null;

/** Each tab fetches only what it draws. */
const LOADERS = {
  dashboard: () => ({ summary: () => api("infra/summary"), infra: () => api("infra"), network: () => api("network"), thresholds: () => api("settings/thresholds"), traffic: () => api("infra/traffic?window=15m"), live: () => api("infra/live") }),
  rede: () => ({ network: () => api("network"), traffic: () => api(`infra/traffic?window=${windowOf(readWindow(store())).fetch}`) }),
  quotas: () => ({ infra: () => api("infra"), collect: () => api("collect/status"), thresholds: () => api("settings/thresholds") }),
  backup: () => ({ infra: () => api("infra"), summary: () => api("infra/summary") }),
  bancos: () => ({ infra: () => api("infra"), summary: () => api("infra/summary") }),
  certificados: () => ({ infra: () => api("infra") }),
  host: () => ({ infra: () => api("infra"), live: () => api("infra/live") }),
  coletores: () => ({ infra: () => api("infra"), collect: () => api("collect/status") }),
};

export default {
  title: "Infra & Quotas",
  titleFor: (route) => (tabOf(route) ? `Infra & Quotas · ${TAB_LABEL[tabOf(route)]}` : "Infra & Quotas"),

  load(route) {
    return loadAll(LOADERS[tabOf(route) || "dashboard"]());
  },

  render(r, route, ctx) {
    const tab = tabOf(route);
    const i = r.infra && r.infra.ok ? r.infra.data : null;
    const down = (what) => blockError(`${what} indisponível`, r.infra && r.infra.error);
    let body;
    if (!tab) body = dashboard(r);
    else if (tab === "rede") body = networkSection(r, ctx);
    else if (tab === "quotas") body = quotasSection(r, ctx);
    else if (tab === "backup") body = i ? backupsPanel(i.backups, r.summary) : down("Backups");
    else if (tab === "bancos") body = databasesSummary(i, r);
    else if (tab === "certificados") body = i ? certsPanel(i.certs) : down("Certificados");
    else if (tab === "host") body = i ? [hostPanel(i.host, r.live), h("div", { class: "app-cols" }, servicesPanel(i.services), dockerPanel(i.docker)), deploysPanel(i.deploys)] : down("Host");
    else body = [collectorsPanel(r), i ? unmonitoredPanel(i) : null];
    return h("div", { class: "app-screen" }, tabBar(tab), h("div", { class: "z-stack z-gap-3", "data-tab": tab || "dashboard" }, body));
  },
};

/** Tab bar: every sub-page loads its own page (no scrolling anchors). The active tab has aria-current="page". */
function tabBar(active) {
  const tabs = [{ id: null, label: "Dashboard" }, ...INFRA_SECTIONS];
  return h("nav", { class: "app-tabs", "aria-label": "Abas de Infra & Quotas" },
    tabs.map((t) => h("a", { class: "app-tab", href: t.id ? `#/infra/${t.id}` : "#/infra", "aria-current": (t.id || null) === (active || null) ? "page" : null }, t.label)));
}

// ------------------------------------------------------------------ dashboard

function dashboard(r) {
  const v = dashboardVerdict(r.summary);
  let strip;
  if (v.kind === "unavailable") strip = blockError("Resumo de infraestrutura indisponível", r.summary && r.summary.error);
  else if (v.kind === "alerts") {
    strip = panel({ title: "Em alerta", meta: chip(v.alerts.some((a) => a.tone === "fail") ? "fail" : "warn", `${v.alerts.length} item${v.alerts.length === 1 ? "" : "s"}`) },
      h("ul", { class: "app-items", "data-alerts": true }, v.alerts.map((a) => h("li", null,
        h("div", { class: "app-row" }, h("a", { class: "app-link", href: a.href }, a.label), chip(a.tone, a.word), h("span", { class: "app-sub app-grow" }, a.reason))))));
  } else if (v.kind === "nodata") strip = alertBox("warn", "Sem dado recente", "Nenhuma área tem observação recente: não dá para dizer que está tudo em ordem.");
  else strip = alertBox("ok", "Tudo em ordem", `${v.count} área${v.count === 1 ? "" : "s"} com dado recente, nada em alerta.`);
  const cards = dashboardCards(r);
  return [
    h("div", { class: "app-toolbar tm-strip" }, turboButton(), h("span", { class: "app-sub" }, "Tráfego, CPU e memória ao vivo, um ponto por segundo.")),
    strip,
    probeDetails(r.network),
    r.infra && !r.infra.ok ? blockError("Números do servidor indisponíveis", r.infra.error) : null,
    h("div", { class: "app-stats" }, [...trafficStats(r.traffic), ...cards.map((c) => h("a", { class: "app-stat", href: c.href, "data-tone": c.tone, "data-card": c.id },
      h("span", { class: "app-stat__label" }, c.label), h("strong", { class: "app-stat__value" }, c.value), h("span", { class: "app-stat__sub app-break" }, c.sub || "\u00a0")))]),
  ];
}

/** Two double-width cards, "Tráfego Físico" and "Tráfego Tailscale": mirrored chart (↓ above the zero line, ↑ below) with big numbers and the
 * window peak; each links to the Rede tab. A missing interface or response says "sem dado" in grey, never zero. */
const TRAFFIC_CARDS = [{ kind: "physical", id: "traffic-physical", title: "Tráfego Físico" }, { kind: "tailscale", id: "traffic-tailscale", title: "Tráfego Tailscale" }];
function trafficStats(block) {
  const list = block && block.ok && block.data ? block.data.interfaces || [] : [];
  return TRAFFIC_CARDS.map((def) => {
    const iface = list.find((i) => i.kind === def.kind);
    const body = iface ? trafficMini([iface], block.data) : h("strong", { class: "app-stat__value tr-nodata" }, "sem dado");
    const note = iface ? null : h("span", { class: "app-stat__sub app-break" }, !block || !block.ok ? (block && block.error && block.error.status === 404 ? "Tráfego ainda não disponível no servidor" : "indisponível") : "interface não encontrada");
    return h("a", { class: "app-stat app-stat--traffic", href: "#/infra/rede", "data-tone": "neutral", "data-card": def.id, "aria-label": `${def.title}. Abrir a aba Rede.` },
      h("span", { class: "app-stat__label" }, def.title), body, note);
  });
}

const trafficCache = new Map(); // real response window -> last block: lets a scale change redraw at once with what is in memory
const SHORT_SCALES = ["30s", "5m", "15m"];

/** Rede tab: the traffic section (window picker, legend, one chart per interface). Changing the scale redraws the panels in place:
 * 30 s / 5 min / 15 min are cut from the 15 min points already in memory (no route reload, no fetch); 1 h / 24 h / 7 d show what is cached
 * (or the points at hand, with a "carregando…" mark) and the background fetch swaps the data when it arrives. */
function trafficSection(r, ctx) {
  const win = readWindow(store());
  if (!r.traffic || !r.traffic.ok) {
    const missing = r.traffic && r.traffic.error && r.traffic.error.status === 404;
    return h("section", { class: "z-stack z-gap-3", "data-section": "traffic" }, h("div", { class: "app-toolbar" }, h("h3", null, "Tráfego"), h("span", { class: "app-grow" }), turboButton()),
      missing ? alertBox("warn", trafficError(r.traffic), "O servidor ainda não oferece esta leitura; ela aparece depois que a API for atualizada.")
        : blockError(trafficError(r.traffic), r.traffic && r.traffic.error, "sem dado: a leitura falhou e será tentada de novo."));
  }
  const fresh = r.traffic.data;
  trafficCache.set(fresh.window, fresh);
  const note = h("span", { class: "app-sub", "data-note": "delay" });
  const loading = h("span", { class: "tr-loading", "data-note": "loading" });
  const grid = h("div", { class: "tr-grid2" });
  const noIface = h("div", null);
  const draw = (id) => {
    const need = windowOf(id);
    const cached = trafficCache.get(need.fetch);
    const covers = (bl) => windowOf(bl.window).ms >= need.ms;
    // the cached block of the scale's own fetch window covers it by definition; else whatever is at hand (marked as loading)
    const block = cached && covers(cached) ? cached : fresh;
    const isLoading = !covers(block);
    note.textContent = isAnimated(id) ? DELAY_NOTE : "";
    note.hidden = !isAnimated(id);
    loading.textContent = isLoading ? "carregando…" : "";
    const b = { ...block, window: id };
    const list = b.interfaces || [];
    noIface.replaceChildren(...(!list.length ? [alertBox("warn", "Sem interfaces", "Nenhuma interface de rede para medir.")] : []));
    grid.replaceChildren(...list.map((i) => trafficPanel(i, b, { animate: true })));
    return { block, isLoading };
  };
  const picker = windowPicker(win, (id) => {
    const { isLoading } = draw(id);
    if (isLoading || !SHORT_SCALES.includes(id)) ctx.reload(); // short scales never refetch; the rest refresh in the background
  }, store());
  const head = h("div", { class: "app-toolbar" }, h("h3", null, "Tráfego"), note, loading, h("span", { class: "app-grow" }), turboButton(), picker);
  draw(win);
  return h("section", { class: "z-stack z-gap-3", "data-section": "traffic" }, head, legend(), noIface,
    !fresh.sampler && (fresh.interfaces || []).length ? h("p", { class: "app-sub" }, "O amostrador do servidor não está rodando: sem dado ao vivo; as janelas de 24 h e 7 d usam o histórico gravado.") : null,
    grid);
}

// "Sonda": expandable card, one dot per probe target. Open/closed survives the 5 s redraw (module + sessionStorage).
const PROBE_KEY = "cockpit.infra.sonda.open";
let probeOpen = (() => { try { return sessionStorage.getItem(PROBE_KEY) === "1"; } catch (_) { return false; } })();

function probeDetails(network) {
  const m = probeCard(network);
  const det = h("details", { class: "app-probe", "data-tone": m.tone, "data-card": "sonda", open: probeOpen },
    h("summary", { class: "app-probe__head", id: "probe-summary" }, h("strong", null, "Sonda"), h("span", { class: "app-sub" }, m.summary)),
    m.items.length ? h("ul", { class: "app-probe__list" }, m.items.map((i) => h("li", null,
      h("a", { class: "app-probe__item", href: i.href, title: `${i.name}: ${i.text}` }, h("span", null, i.name),
        h("span", { class: "app-probe__dot", "data-tone": i.tone, role: "img", "aria-label": `${i.name}: ${i.text}`, title: i.text }, PROBE_GLYPH[i.tone]))))) : null);
  det.addEventListener("toggle", () => { probeOpen = det.open; try { sessionStorage.setItem(PROBE_KEY, det.open ? "1" : "0"); } catch (_) { /* private mode */ } });
  return det;
}

// ------------------------------------------------------------------ rede

function stateChips(item) {
  const b = pulseBadges(item);
  return [chip(b.stateTone, b.stateWord), b.levelTone ? chip(b.levelTone, b.levelWord) : null];
}

function networkSection(r, ctx) {
  if (!r.network.ok) return [trafficSection(r, ctx), blockError("Rede indisponível", r.network.error)];
  const n = r.network.data;
  const ts = n.tailscale;
  const targets = n.targets || [];
  const max = n.max_targets || NET_MAX_TARGETS;
  const full = targets.length >= max;
  const tsCard = ts ? panel({ title: "Tailscale", meta: h("span", { class: "app-row" }, stateChips(ts)) },
    h("span", { class: "app-sub" }, ts.reason || ""),
    kv([
      ["Estado do serviço", ts.backend_state || "sem dado"],
      ["Este nó", ts.hostname ? `${ts.hostname} (${ts.self_online ? "online" : "offline"})` : "sem dado"],
      ["Nós online", typeof ts.peers_online === "number" ? `${ts.peers_online} de ${ts.peers_total}` : "sem dado"],
      ["Última leitura", ts.sample && typeof ts.sample.age_s === "number" ? ageBadge({ ageS: ts.sample.age_s, stale: ts.state === "stale" }) : "sem dado"],
    ]),
    h("p", { class: "app-sub" }, "O servidor não informa endereços IP nem nomes de outros nós.")) : null;
  const sum = networkSummary(n);
  const overall = panel({ title: "Rede (geral)", meta: h("span", { class: "app-row" }, stateChips(n), n.observed_at ? ageBadge({ at: n.observed_at, stale: n.state === "stale" }) : chip("neutral", "sem observação")) },
    kv(networkRows(sum)),
    sum.why.length ? h("p", { class: "app-sub" }, `${n.reason || ""}${n.reason ? " · " : ""}A rede só fica verde quando há sonda cadastrada e dado recente; sem alvos o estado é “sem dado”. As faixas de latência e de falhas são suas: `,
      h("a", { class: "app-link", href: "/cockpit/config/" }, "editar em Configuração"), ".") : null);
  return [
    trafficSection(r, ctx),
    h("div", { class: "app-cols" }, overall, tsCard),
    h("div", { class: "app-toolbar" }, h("h3", null, "Alvos de sonda"), h("span", { class: "app-grow" }), h("span", { class: "app-sub" }, `${targets.length} de ${max}`),
      button("Adicionar alvo", { kind: "primary", small: false, disabled: full, title: full ? `Limite de ${max} alvos` : undefined, onclick: () => createTarget(ctx, targets.length) })),
    full ? alertBox("warn", "Limite de alvos", `Já há ${max} alvos: remova um para adicionar outro.`) : null,
    dataTable({
      title: "Alvos de sonda", label: "Alvos de sonda de rede", searchLabel: "Buscar alvo", keep: "net-targets", rows: targets, pageSize: 10,
      emptyText: "Nenhuma sonda cadastrada. Sem alvos, a rede fica em “sem dado”.",
      columns: [
        { label: "Alvo", value: (t) => t.label || "", cell: (t) => h("div", { class: "app-stack-tight" }, h("strong", { class: "app-break" }, t.label), h("span", { class: "app-sub app-mono" }, `${t.kind}  ${t.host}${t.port ? `:${t.port}` : ""}`)) },
        { label: "Estado", value: (t) => t.state, cell: (t) => h("div", { class: "app-stack-tight" }, h("span", { class: "app-actions" }, t.enabled ? stateChips(t) : chip("neutral", "desligado")), h("span", { class: "app-sub" }, t.reason || "")) },
        { label: "Latência", num: true, value: (t) => (t.sample && typeof t.sample.latency_ms === "number" ? t.sample.latency_ms : -1), cell: (t) => (t.sample && typeof t.sample.latency_ms === "number" ? `${t.sample.latency_ms} ms` : "sem dado") },
        { label: "Última amostra", value: (t) => (t.sample ? t.sample.ts || "" : ""), cell: (t) => (t.sample && typeof t.sample.age_s === "number" ? ageBadge({ ageS: t.sample.age_s, stale: t.state === "stale" }) : chip("neutral", "nunca medido")) },
        { label: "Falhas seguidas", num: true, value: (t) => t.consecutive_failures ?? 0, cell: (t) => String(t.consecutive_failures ?? 0) },
        { label: "Ações", sort: false, cell: (t) => h("div", { class: "app-actions" },
          t.check_pending ? chip("info", "aguardando o coletor") : button("Checar agora", { disabled: !t.enabled, onclick: (e) => checkNow(ctx, e.currentTarget, t) }),
          button(t.enabled ? "Desligar" : "Ligar", { onclick: (e) => doWrite(ctx, e.currentTarget, () => api(`network/targets/${t.id}`, { method: "PATCH", body: { enabled: !t.enabled } }), t.enabled ? "Alvo desligado" : "Alvo ligado", t.label) }),
          button("Editar", { onclick: () => editTarget(ctx, t) }),
          button("Remover", { kind: "danger", onclick: () => removeTarget(ctx, t) })) },
      ],
    }),
    h("p", { class: "app-sub" }, "Só o dono (sessão humana) cadastra, edita e remove alvos; quem mede é o coletor, a cada minuto. “Checar agora” só pede a medição: o resultado aparece no próximo ciclo."),
  ];
}

const kindOptions = [{ value: "tcp", label: "tcp (conecta numa porta)" }, { value: "dns", label: "dns (resolve um nome)" }];

function createTarget(ctx, count) {
  return runForm(ctx, {
    title: "Adicionar alvo de sonda", submitLabel: "Adicionar", values: { kind: "tcp", enabled: true }, mapError: mapNetworkError,
    intro: `Até ${NET_MAX_TARGETS} alvos (${count} em uso). A sonda só conecta e mede o tempo; não envia nada.`,
    fields: [
      { name: "kind", label: "Tipo", type: "select", options: kindOptions },
      { name: "label", label: "Nome do alvo", type: "text", maxlength: 80, placeholder: "Cloudflare" },
      { name: "host", label: "Host (nome ou IP público)", type: "text", maxlength: 253, placeholder: "one.one.one.one", hint: "Sem esquema, caminho ou credenciais. localhost, loopback e link-local são recusados." },
      { name: "port", label: "Porta (1 a 65535)", type: "number", placeholder: "443", show: (v) => v.kind === "tcp" },
      { name: "enabled", label: "Ligado", type: "checkbox" },
    ],
    validate: (v) => validateTarget({ ...v, port: v.kind === "tcp" ? v.port : "" }, { count }),
    onSubmit: (v) => api("network/targets", { method: "POST", body: targetCreateBody({ ...v, port: v.kind === "tcp" ? v.port : "" }) }),
  }, "Alvo adicionado", (t) => t.label || `#${t.id}`);
}

function editTarget(ctx, t) {
  return runForm(ctx, {
    title: `Editar ${t.label}`, intro: `Tipo ${t.kind} (não muda). Trocar host ou porta apaga as medições antigas deste alvo.`, submitLabel: "Salvar", mapError: mapNetworkError,
    values: { label: t.label, host: t.host, port: t.port ?? "", enabled: t.enabled },
    fields: [
      { name: "label", label: "Nome do alvo", type: "text", maxlength: 80 },
      { name: "host", label: "Host", type: "text", maxlength: 253 },
      ...(t.kind === "tcp" ? [{ name: "port", label: "Porta (1 a 65535)", type: "number" }] : []),
      { name: "enabled", label: "Ligado", type: "checkbox" },
    ],
    validate: (v) => {
      const e = validateTarget({ ...v, kind: t.kind, port: t.kind === "tcp" ? v.port : "" }, { editing: true });
      if (!Object.keys(e).length && !Object.keys(targetPatchBody(t, { ...v, port: t.kind === "tcp" ? v.port : "" })).length) e.label = "Nada mudou.";
      return e;
    },
    onSubmit: (v) => api(`network/targets/${t.id}`, { method: "PATCH", body: targetPatchBody(t, { ...v, port: t.kind === "tcp" ? v.port : "" }) }),
  }, "Alvo salvo", t.label);
}

async function removeTarget(ctx, t) {
  const ok = await confirmDialog({ title: "Remover o alvo?", body: `"${t.label}" (${t.host}) e as medições dele são apagados.`, confirmLabel: "Remover alvo", danger: true, typed: t.label });
  if (!ok) return;
  try { await api(`network/targets/${t.id}`, { method: "DELETE" }); ctx.notify("ok", "Alvo removido", t.label); ctx.reload(); } catch (err) { ctx.notify("fail", "Não removeu", errorMessage(err)); }
}

function checkNow(ctx, btn, t) {
  return doWrite(ctx, btn, async () => {
    const res = await api(`network/targets/${t.id}/check`, { method: "POST" });
    if (res && res.deduped) ctx.notify("info", "Já havia um pedido", "O coletor mede no próximo ciclo.");
  }, "Check pedido", `${t.label}: aguardando o coletor; o resultado vem no próximo ciclo.`);
}

// ------------------------------------------------------------------ quotas

function quotasSection(r, ctx) {
  if (!r.infra.ok) return blockError("Quotas indisponíveis", r.infra.error);
  const rows = r.infra.data.quotas || [];
  const th = r.thresholds.ok ? (r.thresholds.data.effective || {}).quota : null;
  const collector = r.collect.ok ? (r.collect.data.collectors || []).find((c) => c.name === "quotas") : null;
  const collectorStale = !!collector && collector.state !== "ok";
  const groups = groupQuotas(rows, quotaView);
  const agents = quotaAgents(rows);
  const rule = th ? `Faixas (suas): aviso a partir de ${th.warn_pct}%, perigo acima de ${th.danger_pct}%${th.enabled === false ? " (desligadas)" : ""}.` : "Faixas indisponíveis: os medidores ficam sem cor.";
  return [
    h("div", { class: "app-toolbar" },
      filterSelect({ label: "Provedor", value: quotaView.agent, onChange: (v) => { quotaView.agent = v; ctx.reload(); }, options: [{ value: "", label: "todos" }, ...agents.map((a) => ({ value: a, label: a }))] }),
      filterSelect({ label: "Ordem", value: quotaView.sort, onChange: (v) => { quotaView.sort = v; ctx.reload(); }, options: [{ value: "uso", label: "maior uso primeiro" }, { value: "nome", label: "por nome" }] }),
      h("span", { class: "app-grow" }), h("span", { class: "app-sub" }, rule),
      collectorStale ? chip("warn", `coletor ${collector.state === "failed" ? "falhou" : "desatualizado"}`) : null),
    collectorStale ? alertBox("warn", "Dados de quota desatualizados", "O coletor de quotas não está em dia: os números abaixo podem estar velhos e não contam como verdes.") : null,
    !rows.length ? empty("Sem medição de quota: o coletor ainda não registrou nenhuma janela.") : !groups.length ? empty("Nenhuma quota para esse provedor.") :
      h("div", { class: "app-cols app-cols--wide" }, groups.map((g) => quotaGroup(g, th, collectorStale))),
    h("p", { class: "app-sub" }, "Cotas (diária, semanal, mensal) entram no resumo e no RAG. Limites de taxa (1 e 30 minutos) só informam; ficam de fora do resumo."),
  ];
}

function quotaGroup(g, th, stale) {
  const row = (q) => {
    const unl = isUnlimited(q);
    const pct = unl || typeof q.pct !== "number" ? null : q.pct;
    const { metric } = splitProvider(q.provider);
    const label = `${metric === "tokens" ? "Tokens" : metric === "requests" ? "Requisições" : metric} · ${WINDOW_WORD[q.window] || q.window}`;
    const text = unl ? `${compactNumber(q.used)} · sem limite definido` : `${compactNumber(q.used)} de ${compactNumber(q.limit)} · ${pctText(pct)}`;
    return h("li", null,
      meter({ label, pct, state: stale ? null : stateFromThresholds(pct, th), text, segments: 24 }),
      h("div", { class: "app-row" }, stale ? chip("warn", "desatualizado") : levelChip(q.level), q.ts ? ageBadge({ at: q.ts, stale }) : null, h("span", { class: "app-sub app-grow" }, q.reason || "")));
  };
  return panel({ title: g.agent, meta: g.maxPct >= 0 ? `maior uso ${pctText(g.maxPct)}` : "sem limite definido" },
    g.cotas.length ? [h("h3", { class: "app-sub" }, "Janelas de cota"), h("ul", { class: "app-items" }, g.cotas.map(row))] : null,
    g.limites.length ? [h("h3", { class: "app-sub" }, "Janelas de limite (taxa)"), h("ul", { class: "app-items" }, g.limites.map(row))] : null);
}

// ------------------------------------------------------------------ the other sections

function hostPanel(host, liveBlock) {
  if (!host) return panel({ title: "Host" }, empty("sem dado"));
  const cpu = pickMetric(liveBlock, "cpu", host.cpu_percent), mem = pickMetric(liveBlock, "mem", host.mem_percent);
  const stale = !!host.stale || host.state !== "ok";
  const badge = host.state === "ok" ? ageBadge({ ageS: host.age_s, stale: host.stale }) : chip("warn", host.state || "sem dado");
  // no ruler exists for CPU, memory and disks in /api/settings/thresholds: meters show the value without a colour verdict
  const disks = Object.entries(host.disks || {});
  return panel({ title: "Host", meta: badge },
    stale ? h("p", { class: "app-sub" }, host.state === "ok" ? `Amostra antiga (${ageText(host.age_s)}): os números podem ter mudado.` : `Estado do coletor: ${host.state}.`) : null,
    h("div", { class: "app-meters" },
      meter({ label: "CPU", pct: cpu.pct, text: cpu.pct === null ? undefined : `${pctText(cpu.pct)} · ${cpu.sub}` }), meter({ label: "Memória", pct: mem.pct, text: mem.pct === null ? undefined : `${pctText(mem.pct)} · ${mem.live ? LIVE_SUB : mem.sub}` }),
      disks.map(([name, d]) => meter({ label: `Disco ${name}`, pct: d && d.percent, text: d ? `${pctText(d.percent)} · ${sizeText(d.used)} de ${sizeText(d.total)}` : "sem dado" }))),
    kv([["Uptime", typeof host.uptime_s === "number" ? ageText(host.uptime_s) : "sem dado"], ["Faixas de cor", "o cockpit não define faixa para CPU, memória e disco"]]));
}

function servicesPanel(services) {
  const items = services && services.items ? Object.entries(services.items) : [];
  const down = new Set((services && services.down) || []);
  // two separate badges: HEALTH (what is down) and FRESHNESS (is the collector data recent)
  const health = down.size ? chip("warn", `${down.size} parado${down.size === 1 ? "" : "s"}`) : items.length ? chip("ok", "todos no ar") : chip("neutral", "sem dado");
  const fresh = services && services.state ? (services.state === "ok" ? chip("neutral", "dado em dia") : chip("warn", `dado ${services.state}`)) : null;
  return panel({ title: "Serviços", meta: h("span", { class: "app-row" }, health, fresh) },
    items.length ? h("ul", { class: "app-items" }, items.sort((a, b) => Number(down.has(b[0])) - Number(down.has(a[0])) || a[0].localeCompare(b[0])).map(([name, up]) =>
      h("li", null, h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, name), up ? chip("ok", "no ar") : chip("fail", "parado"))))) : empty("Sem dado de serviços."));
}

function dockerPanel(d) {
  d = d || {};
  const health = d.state !== "ok" ? chip("neutral", "sem dado") : d.down && d.down.length ? chip("warn", `${d.down.length} parado${d.down.length === 1 ? "" : "s"}`) : chip("ok", "todos rodando");
  const fresh = d.state === "ok" || typeof d.age_s === "number" ? ageBadge({ ageS: d.age_s, stale: d.state !== "ok" }) : chip("warn", `dado ${d.state || "sem dado"}`);
  return panel({ title: "Docker", meta: h("span", { class: "app-row" }, health, fresh) },
    d.state === "ok" ? h("p", null, `${d.running} de ${d.total} containers rodando.`) : empty("Sem dado do Docker."),
    d.down && d.down.length ? h("p", { class: "app-sub" }, `Parados: ${d.down.join(", ")}`) : null);
}

function backupsPanel(backups, summary) {
  const list = backups || [];
  const item = summary && summary.ok ? (summary.data.items || []).find((x) => x.id === "backup") : null;
  return panel({ title: "Backups por serviço", meta: item ? h("span", { class: "app-row" }, stateChips(item)) : String(list.length) },
    item ? h("span", { class: "app-sub" }, item.reason || "") : null,
    list.length ? h("ul", { class: "app-items" }, list.map((b) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, b.service), levelChip(b.level), b.value && typeof b.value.age_days === "number" ? chip("neutral", `último há ${b.value.age_days < 1 ? `${Math.round(b.value.age_days * 24)} h` : `${Math.round(b.value.age_days)} d`}`) : null),
      h("span", { class: "app-sub" }, b.reason || "")))) : empty("Nenhum backup registrado."));
}

function databasesSummary(i, r) {
  const item = r.summary.ok ? (r.summary.data.items || []).find((x) => x.id === "bancos") : null;
  const d = i && i.databases;
  return panel({ title: "Bancos", meta: item ? h("span", { class: "app-row" }, stateChips(item)) : null },
    item ? h("span", { class: "app-sub" }, item.reason || "") : null,
    d ? h("div", { class: "app-row" }, chip("neutral", `${d.count} registrados`), chip("ok", `${d.counts.green} ok`), d.counts.yellow ? chip("warn", `${d.counts.yellow} em atenção`) : null,
      d.counts.red ? chip("fail", `${d.counts.red} críticos`) : null, d.counts.unknown ? chip("neutral", `${d.counts.unknown} sem dado`) : null, d.unmonitored ? chip("neutral", `${d.unmonitored} não monitorados`) : null) : null,
    h("p", null, h("a", { class: "app-link", href: "#/bancos" }, "Ver, registrar e remover bancos")));
}

function certsPanel(certs) {
  const list = certs || [];
  return panel({ title: "Certificados", meta: String(list.length) },
    list.length ? h("ul", { class: "app-items" }, list.map((c) => h("li", null, h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, c.host), levelChip(c.level)),
      h("span", { class: "app-sub" }, typeof c.days_left === "number" ? `${Math.floor(c.days_left)} dias restantes` : "sem dado"))))
      : [empty("Nenhum certificado monitorado."),
        h("p", { class: "app-sub" }, "O monitoramento nasce dos links https de produção cadastrados nos projetos. Hoje o cadastro é só pelo servidor (python -m server.linkreg add <projeto> <url>); não há tela nem rota HTTP para isso.")]);
}

function collectorsPanel(r) {
  if (!r.collect.ok) return panel({ title: "Coletores" }, blockError("Coletores indisponíveis", r.collect.error));
  const c = r.collect.data;
  return panel({ title: "Coletores", meta: c.pending_requests ? chip("info", `${c.pending_requests} pedido(s) na fila`) : ageBadge({ at: c.sampled_at, live: true }) },
    h("ul", { class: "app-items" }, (c.collectors || []).map((x) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow" }, x.name), chip(COLLECTOR_TONE[x.state] || "neutral", COLLECTOR_WORD[x.state] || x.state), h("span", { class: "app-sub" }, `há ${ageText(x.age_s)} · a cada ${ageText(x.interval_s)}`)),
      x.error ? h("span", { class: "app-sub" }, x.error) : null))));
}

function deploysPanel(deploys) {
  const list = deploys || [];
  return panel({ title: "Deploys recentes", meta: String(list.length) },
    list.length ? h("ul", { class: "app-items" }, list.map((d) => h("li", null, h("span", { class: "app-break" }, d.project || d.service || d.ref || "deploy"), h("span", { class: "app-sub" }, `${d.status || d.result || ""} ${agoText(d.ts || d.deployed_at)}`)))) : empty("Nenhum deploy registrado."));
}

function unmonitoredPanel(i) {
  const row = (name, b, extra) => h("li", null, h("div", { class: "app-row" }, h("span", { class: "app-grow" }, name), chip("neutral", (b && b.state) || "não monitorado")), extra ? h("span", { class: "app-sub" }, extra) : null);
  return panel({ title: "Não monitorado", meta: "sem coletor" },
    h("ul", { class: "app-items" }, row("Free tiers (Cloudflare, Supabase, Convex, Firebase)", i.free_tiers), row("DNS externo", i.dns), row("Terminal web", i.terminal_web), row("Cofre de segredos", i.cofre, i.cofre && i.cofre.note)),
    h("p", { class: "app-sub" }, "Sem coletor, o cockpit não mostra número: nunca aparece como verde."));
}
