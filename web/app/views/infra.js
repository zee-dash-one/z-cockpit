// Infra & Quotas: a simple dashboard at #/infra (alerts + big numbers) and one page per tab: #/infra/<rede|quotas|backup|
// bancos|certificados|host|coletores>. Each tab loads only its own data; the tab is route.section (see lib/router.js).
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { REFRESH } from "../lib/config.js";
import { loadAll } from "../lib/errors.js";
import { panel, blockError, empty, dataTable, meter, kv, button, alertBox, confirmDialog } from "../lib/ui.js";
import { status, statusOf, statusOfLevel, countBadge } from "../lib/status-ui.js";
import { runForm, doWrite, filterSelect } from "../lib/crud.js";
import { dashboardCards, dashboardVerdict, probeCard, PROBE_GLYPH, alertLine, deployMeta } from "../lib/infra-dash.js";
import { INFRA_SECTIONS, groupQuotas, quotaAgents, isUnlimited, splitProvider } from "../lib/pulse.js";
import { validateTarget, targetCreateBody, targetPatchBody, mapNetworkError, NET_MAX_TARGETS } from "../lib/forms.js";
import { agoText, ageText, compactNumber, pctText, sizeText, stateFromThresholds } from "../lib/format.js";
import { errorMessage } from "../lib/errors.js";
import { pickMetric, LIVE_SUB } from "../lib/live.js";
import { networkSummary, networkRows } from "../lib/network-summary.js";
import { readWindow, trafficCard, trafficError, isAnimated, windowOf, DELAY_NOTE } from "../lib/traffic.js";
import { trafficPanel, legend, windowPicker, trafficMini } from "../lib/traffic-ui.js";
import { quotaBoard, quotaDetail } from "../lib/quota-ui.js";
import { cofrePanel, vaultGuidePanel } from "../lib/secrets-view.js";
import { turboButton } from "../lib/turbo-ui.js";

const store = () => { try { return sessionStorage; } catch (_) { return null; } };

export const refresh = { intervalMs: REFRESH.fastMs };

const COLLECTOR_KIND = { ok: "ok", stale: "stale", failed: "fail", unknown: "unknown" };
const COLLECTOR_WORD = { ok: "em dia", stale: "desatualizado", failed: "falhou", unknown: "nunca rodou" }; // freshness of the collector, not health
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
  cofre: () => ({ infra: () => api("infra") }),
  coletores: () => ({ infra: () => api("infra"), collect: () => api("collect/status") }),
};

export default {
  title: "Infra & Quotas",
  titleFor: (route) => (tabOf(route) === "quotas" && route.slug ? `Infra & Quotas · Quotas · ${route.slug}` : tabOf(route) ? `Infra & Quotas · ${TAB_LABEL[tabOf(route)]}` : "Infra & Quotas"),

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
    else if (tab === "quotas") body = quotasSection(r, ctx, route);
    else if (tab === "backup") body = i ? backupsPanel(i.backups, r.summary) : down("Backups");
    else if (tab === "bancos") body = databasesSummary(i, r);
    else if (tab === "certificados") body = i ? certsPanel(i.certs) : down("Certificados");
    else if (tab === "host") body = i ? [hostPanel(i.host, r.live), h("div", { class: "app-cols" }, servicesPanel(i.services), dockerPanel(i.docker)), deploysPanel(i.deploys)] : down("Host");
    else if (tab === "cofre") body = [i ? cofrePanel(i.cofre) : down("Cofre"), vaultGuidePanel()];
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
    strip = panel({ title: "Em alerta", meta: countBadge(v.alerts.length, v.alerts.some((a) => a.tone === "fail") ? "fail" : "warn") },
      h("ul", { class: "app-items", "data-alerts": true }, v.alerts.map((a) => {
        const line = alertLine(a, r.infra, r.network);
        return h("li", null, h("div", { class: "app-row" }, h("span", { class: "app-grow" }, a.label),
          status({ kind: a.tone === "neutral" ? "unknown" : a.tone, words: a.word, showAge: false }),
          h("span", { class: "app-sub app-break", title: line.full, "aria-label": line.full }, line.text),
          h("a", { class: "app-link", href: a.href, "aria-label": `${a.label}: ver detalhes` }, "ver detalhes")));
      })));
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

/** One status element per block: state + level (statusOf) and the age of its observation. */
function itemStatus(item, ageS) {
  return status({ kind: statusOf({ state: item.state, level: item.level }), at: item.observed_at, ageS });
}

function networkSection(r, ctx) {
  if (!r.network.ok) return [trafficSection(r, ctx), blockError("Rede indisponível", r.network.error)];
  const n = r.network.data;
  const ts = n.tailscale;
  const targets = n.targets || [];
  const max = n.max_targets || NET_MAX_TARGETS;
  const full = targets.length >= max;
  // the collection age is shown once in the header when every target shares it; otherwise per row
  const stamps = new Set(targets.map((t) => (t.sample && t.sample.ts) || ""));
  const shared = stamps.size === 1 && !stamps.has("") && targets.every((t) => typeof t.sample.age_s === "number") ? targets[0].sample : null;
  const tsCard = ts ? panel({ title: "Tailscale", meta: itemStatus(ts) },
    h("span", { class: "app-sub" }, ts.reason || ""),
    kv([
      ["Estado do serviço", ts.backend_state || "sem dado"],
      ["Este nó", ts.hostname ? `${ts.hostname} (${ts.self_online ? "online" : "offline"})` : "sem dado"],
      ["Nós online", typeof ts.peers_online === "number" ? `${ts.peers_online} de ${ts.peers_total}` : "sem dado"],
      ["Última leitura", ts.sample && typeof ts.sample.age_s === "number" ? status({ kind: ts.state === "stale" ? "stale" : "ok", ageS: ts.sample.age_s }) : "sem dado"],
    ]),
    h("p", { class: "app-sub" }, "O servidor não informa endereços IP nem nomes de outros nós.")) : null;
  const sum = networkSummary(n);
  const overall = panel({ title: "Rede (geral)", meta: itemStatus(n) },
    kv(networkRows(sum)),
    sum.why.length ? h("p", { class: "app-sub" }, `${n.reason || ""}${n.reason ? " · " : ""}A rede só fica verde quando há sonda cadastrada e dado recente; sem alvos o estado é “sem dado”. As faixas de latência e de falhas são suas: `,
      h("a", { class: "app-link", href: "/cockpit/config/" }, "editar em Configuração"), ".") : null);
  return [
    trafficSection(r, ctx),
    h("div", { class: "app-cols" }, overall, tsCard),
    h("div", { class: "app-toolbar" }, h("h3", null, "Alvos de sonda"), h("span", { class: "app-grow" }), shared ? status({ kind: targets.some((t) => t.state === "stale") ? "stale" : "ok", ageS: shared.age_s }) : null, h("span", { class: "app-sub" }, `${targets.length} de ${max}`),
      button("Adicionar alvo", { kind: "primary", small: false, disabled: full, title: full ? `Limite de ${max} alvos` : undefined, onclick: () => createTarget(ctx, targets.length) })),
    full ? alertBox("warn", "Limite de alvos", `Já há ${max} alvos: remova um para adicionar outro.`) : null,
    dataTable({
      title: "Alvos de sonda", label: "Alvos de sonda de rede", searchLabel: "Buscar alvo", keep: "net-targets", rows: targets, pageSize: 10,
      emptyText: "Nenhuma sonda cadastrada. Sem alvos, a rede fica em “sem dado”.",
      columns: [
        { label: "Alvo", value: (t) => t.label || "", cell: (t) => h("div", { class: "app-stack-tight" }, h("strong", { class: "app-break" }, t.label), h("span", { class: "app-sub app-mono" }, `${t.kind}  ${t.host}${t.port ? `:${t.port}` : ""}`)) },
        { label: "Estado", value: (t) => t.state, cell: (t) => h("div", { class: "app-stack-tight" }, t.enabled ? status({ kind: statusOf({ state: t.state, level: t.level }), showAge: false }) : status({ kind: "na", words: "desligado" }), h("span", { class: "app-sub" }, t.reason || "")) },
        { label: "Latência", num: true, value: (t) => (t.sample && typeof t.sample.latency_ms === "number" ? t.sample.latency_ms : -1), cell: (t) => (t.sample && typeof t.sample.latency_ms === "number" ? `${t.sample.latency_ms} ms` : "sem dado") },
        { label: "Última amostra", value: (t) => (t.sample ? t.sample.ts || "" : ""), cell: (t) => (shared ? null : t.sample && typeof t.sample.age_s === "number" ? status({ kind: t.state === "stale" ? "stale" : "ok", ageS: t.sample.age_s }) : status({ kind: "unknown", words: "nunca medido", showAge: false })) },
        { label: "Falhas seguidas", num: true, value: (t) => t.consecutive_failures ?? 0, cell: (t) => String(t.consecutive_failures ?? 0) },
        { label: "Ações", sort: false, cell: (t) => h("div", { class: "app-actions" },
          t.check_pending ? h("span", { class: "app-sub", role: "status" }, "aguardando o coletor") : button("Checar agora", { disabled: !t.enabled, onclick: (e) => checkNow(ctx, e.currentTarget, t) }),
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

const KNOWN_QUOTA_AGENTS = ["agy", "claude", "codex", "gemini", "opencode", "malice", "grok"];

function withKnownAgents(rows) {
  const present = new Set(quotaAgents(rows));
  const extra = [];
  for (const a of KNOWN_QUOTA_AGENTS) {
    if (present.has(a)) continue;
    if (a === "malice") extra.push({ provider: "malice:requests", agent: "malice", metric: "requests", window: "daily", used: 0, limit: 2000, pct: 0, unit: "chamadas (9router)" });
    else extra.push({ provider: `${a}:requests`, agent: a, metric: "requests", window: "daily", used: null, limit: null, pct: null });
  }
  return [...rows, ...extra];
}

function quotasSection(r, ctx, route) {
  if (!r.infra.ok) return blockError("Quotas indisponíveis", r.infra.error);
  const rawRows = r.infra.data.quotas || [];
  const rows = rawRows.length ? withKnownAgents(rawRows) : rawRows;
  const th = r.thresholds.ok ? (r.thresholds.data.effective || {}).quota : null;
  const collector = r.collect.ok ? (r.collect.data.collectors || []).find((c) => c.name === "quotas") : null;
  const collectorStale = !!collector && collector.state !== "ok";
  const agent = route && route.slug;
  if (agent && !quotaAgents(rows).includes(agent)) {
    // unknown agent: back to the list (replace, so Back does not loop)
    if (typeof location !== "undefined") setTimeout(() => location.replace("#/infra/quotas"), 0);
    return empty(`Agente "${agent}" não existe; voltando para a lista.`);
  }
  const rule = th ? `Faixas (suas): alerta a partir de ${th.warn_pct}%, perigo acima de ${th.danger_pct}%${th.enabled === false ? " (desligadas)" : ""}.` : "Faixas indisponíveis: os medidores ficam sem cor.";
  return [
    collectorStale ? alertBox("warn", "Dados de quota desatualizados", "O coletor de quotas não está em dia: os números abaixo podem estar velhos e não contam como verdes.") : null,
    !rows.length ? empty("Sem medição de quota: o coletor ainda não registrou nenhuma janela.") :
      agent ? quotaDetail({ rows, th, stale: collectorStale, agent }) : quotaBoard({ rows, th, stale: collectorStale, store: store() }),
    h("p", { class: "app-sub" }, rule),
  ];
}

// ------------------------------------------------------------------ the other sections

function hostPanel(host, liveBlock) {
  if (!host) return panel({ title: "Host" }, empty("sem dado"));
  const cpu = pickMetric(liveBlock, "cpu", host.cpu_percent), mem = pickMetric(liveBlock, "mem", host.mem_percent);
  const stale = !!host.stale || host.state !== "ok";
  const badge = status({ kind: host.state === "ok" && host.stale ? "stale" : statusOf({ state: host.state }), ageS: host.age_s });
  // no ruler exists for CPU, memory and disks in /api/settings/thresholds: meters show the value without a colour verdict
  const disks = Object.entries(host.disks || {});
  return panel({ title: "Host", meta: badge },
    stale ? h("p", { class: "app-sub" }, host.state === "ok" ? `Amostra antiga (${ageText(host.age_s)}): os números podem ter mudado.` : `Estado do coletor: ${host.state}.`) : null,
    h("div", { class: "z-stack z-gap-3" },
      h("div", { style: "display:grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--z-space-3);" },
        meter({ label: "CPU", pct: cpu.pct, text: cpu.pct === null ? undefined : `${pctText(cpu.pct)} · ${cpu.sub}` }),
        meter({ label: "Memória", pct: mem.pct, text: mem.pct === null ? undefined : `${pctText(mem.pct)} · ${mem.live ? LIVE_SUB : mem.sub}` })),
      disks.length ? h("div", { style: "display:grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--z-space-3);" },
        disks.map(([name, d]) => meter({ label: `Disco ${name}`, pct: d && d.percent, text: d ? `${pctText(d.percent)} · ${sizeText(d.used)} de ${sizeText(d.total)}` : "sem dado" }))) : null),
    kv([["Uptime", typeof host.uptime_s === "number" ? ageText(host.uptime_s) : "sem dado"], ["Faixas de cor", "o cockpit não define faixa para CPU, memória e disco"]]));
}

function servicesPanel(services) {
  const items = services && services.items ? Object.entries(services.items) : [];
  const down = new Set((services && services.down) || []);
  // header: the block's status (freshness of the collector) and the count of what is down
  const head = status({ kind: statusOf({ state: services && services.state }), ageS: services && services.age_s });
  return panel({ title: "Serviços", meta: h("span", { class: "app-row" }, head, countBadge(down.size, "fail")) },
    items.length ? h("ul", { class: "app-items" }, items.sort((a, b) => Number(down.has(b[0])) - Number(down.has(a[0])) || a[0].localeCompare(b[0])).map(([name, up]) =>
      h("li", null, h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, name), status({ kind: up ? "ok" : "fail", showAge: false, words: up ? "no ar" : "parado" }))))) : empty("Sem dado de serviços."));
}

function dockerPanel(d) {
  d = d || {};
  const head = status({ kind: d.state === "ok" && d.stale ? "stale" : statusOf({ state: d.state }), ageS: d.age_s });
  const tabs = [
    ["containers", "Containers"],
    ["stacks", "Stacks"],
    ["images", "Images"],
    ["networks", "Networks"],
    ["volumes", "Volumes"],
  ];
  const body = h("div", { class: "z-stack z-gap-2" });
  const bar = h("div", { class: "z-cluster z-gap-1" });

  const renderTab = (key) => {
    for (const b of bar.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.tab === key));
    if (d.state !== "ok") { body.replaceChildren(empty("Sem dado do Docker.")); return; }
    if (key === "containers") {
      const list = Array.isArray(d.containers) ? d.containers : [
        ...(d.up || []).map((name) => ({ name, running: true })),
        ...(d.down || []).map((name) => ({ name, running: false })),
      ];
      if (!list.length) {
        body.replaceChildren(h("p", null, `${d.running} de ${d.total} containers rodando.`));
        return;
      }
      body.replaceChildren(h("ul", { class: "app-items" }, list.map((c) => {
        const name = typeof c === "string" ? c : (c.name || c.Names || c.id || "container");
        const up = typeof c === "string" ? true : (c.running ?? /up|running/i.test(String(c.state || c.status || "")));
        return h("li", null, h("div", { class: "app-row" },
          h("span", { class: "app-grow app-break" }, name),
          status({ kind: up ? "ok" : "fail", showAge: false, words: up ? "ligado" : "desligado" })));
      })));
      return;
    }
    const items = Array.isArray(d[key]) ? d[key] : [];
    if (!items.length) { body.replaceChildren(empty(`Sem dado de ${key} no coletor.`)); return; }
    body.replaceChildren(h("ul", { class: "app-items" }, items.map((item) => {
      const label = typeof item === "string" ? item : (item.name || item.Name || item.repository || item.id || JSON.stringify(item));
      return h("li", null, h("span", { class: "app-break" }, label));
    })));
  };

  for (const [key, label] of tabs) {
    bar.appendChild(h("button", { type: "button", class: "z-btn z-btn--sm", "data-tab": key, "aria-pressed": String(key === "containers"), onclick: () => renderTab(key) }, label));
  }
  renderTab("containers");
  return panel({ title: "Docker", meta: h("span", { class: "app-row" }, head, countBadge(d.state === "ok" && d.down ? d.down.length : 0, "fail")) },
    d.state === "ok" ? h("p", { class: "app-sub" }, `${d.running} de ${d.total} containers rodando.`) : null,
    bar,
    body);
}

function backupsPanel(backups, summary) {
  const list = backups || [];
  const item = summary && summary.ok ? (summary.data.items || []).find((x) => x.id === "backup") : null;
  return panel({ title: "Backups por serviço", meta: item ? itemStatus(item) : String(list.length) },
    item ? h("span", { class: "app-sub" }, item.reason || "") : null,
    list.length ? h("ul", { class: "app-items" }, list.map((b) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, b.service), status({ kind: statusOfLevel(b.level), showAge: false }), b.value && typeof b.value.age_days === "number" ? h("span", { class: "app-sub" }, `último há ${b.value.age_days < 1 ? `${Math.round(b.value.age_days * 24)} h` : `${Math.round(b.value.age_days)} d`}`) : null),
      h("span", { class: "app-sub" }, b.reason || "")))) : empty("Nenhum backup registrado."));
}

function databasesSummary(i, r) {
  const item = r.summary.ok ? (r.summary.data.items || []).find((x) => x.id === "bancos") : null;
  const d = i && i.databases;
  const parts = d ? [`${d.count} registrados`, `${d.counts.green} ok`, d.counts.yellow ? `${d.counts.yellow} em atenção` : null,
    d.counts.red ? `${d.counts.red} crítico${d.counts.red === 1 ? "" : "s"}` : null, d.counts.unknown ? `${d.counts.unknown} sem dado` : null, d.unmonitored ? `${d.unmonitored} não monitorados` : null].filter(Boolean) : [];
  return panel({ title: "Bancos", meta: item ? itemStatus(item) : null },
    item ? h("span", { class: "app-sub" }, item.reason || "") : null,
    d ? h("div", { class: "app-row" }, h("span", null, parts.join(" · ")), countBadge(d.counts.red, "fail")) : null,
    h("p", null, h("a", { class: "app-link", href: "#/bancos" }, "Ver, registrar e remover bancos")));
}

function certsPanel(certs) {
  const list = certs || [];
  return panel({ title: "Certificados", meta: String(list.length) },
    list.length ? h("ul", { class: "app-items" }, list.map((c) => h("li", null, h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, c.host), status({ kind: statusOfLevel(c.level), showAge: false })),
      h("span", { class: "app-sub" }, typeof c.days_left === "number" ? `${Math.floor(c.days_left)} dias restantes` : "sem dado"))))
      : [empty("Nenhum certificado monitorado."),
        h("p", { class: "app-sub" }, "O monitoramento nasce dos links https de produção cadastrados nos projetos. Hoje o cadastro é só pelo servidor (python -m server.linkreg add <projeto> <url>); não há tela nem rota HTTP para isso.")]);
}

function collectorsPanel(r) {
  if (!r.collect.ok) return panel({ title: "Coletores" }, blockError("Coletores indisponíveis", r.collect.error));
  const c = r.collect.data;
  return panel({ title: "Coletores", meta: c.pending_requests ? h("span", { class: "app-sub" }, `${c.pending_requests} pedido(s) na fila`) : status({ kind: "ok", at: c.sampled_at, live: true }) },
    h("ul", { class: "app-items" }, (c.collectors || []).map((x) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow" }, x.name), status({ kind: COLLECTOR_KIND[x.state] || "unknown", words: COLLECTOR_WORD[x.state] || x.state, showAge: false }), h("span", { class: "app-sub" }, `há ${ageText(x.age_s)} · a cada ${ageText(x.interval_s)}`)),
      x.error ? h("span", { class: "app-sub" }, x.error) : null))));
}

function deploysPanel(deploys) {
  const list = deploys || [];
  return panel({ title: "Deploys recentes", meta: String(list.length) },
    list.length ? h("ul", { class: "app-items" }, list.map((d) => h("li", null, h("span", { class: "app-break" }, d.project || d.service || d.ref || "deploy"), h("span", { class: "app-sub" }, `${d.status || d.result || ""} ${agoText(d.ts || d.deployed_at)}`), deployMeta(d) ? h("span", { class: "app-sub app-mono app-break" }, deployMeta(d)) : null))) : empty("Nenhum deploy registrado."));
}

function unmonitoredPanel(i) {
  const row = (name, b, extra) => h("li", null, h("div", { class: "app-row" }, h("span", { class: "app-grow" }, name), status({ kind: "na", words: (b && b.state) || "não monitorado" })), extra ? h("span", { class: "app-sub" }, extra) : null);
  return panel({ title: "Não monitorado", meta: "sem coletor" },
    h("ul", { class: "app-items" }, row("Free tiers (Cloudflare, Supabase, Convex, Firebase)", i.free_tiers), row("DNS externo", i.dns), row("Terminal web", i.terminal_web)),
    h("p", { class: "app-sub" }, "Sem coletor, o cockpit não mostra número: nunca aparece como verde."));
}
