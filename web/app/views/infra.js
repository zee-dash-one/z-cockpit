// Infra: host, services, backups, certs, quotas, docker, databases, collectors and "não monitorado" blocks.
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { panel, chip, levelChip, ageBadge, blockError, empty, dataTable, meter, kv } from "../lib/ui.js";
import { agoText, ageText, compactNumber, levelInfo, pctText, sizeText } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.fastMs };

const COLLECTOR_TONE = { ok: "neutral", stale: "warn", failed: "fail", unknown: "neutral" };
const COLLECTOR_WORD = { ok: "em dia", stale: "desatualizado", failed: "falhou", unknown: "nunca rodou" }; // freshness of the collector, not health

export default {
  title: "Infra",

  load() {
    return loadAll({ infra: () => api("infra"), databases: () => api("databases"), collect: () => api("collect/status") });
  },

  render(r) {
    if (!r.infra.ok) return h("div", { class: "app-screen" }, blockError("Infra indisponível", r.infra.error), collectorsPanel(r));
    const i = r.infra.data;
    return h("div", { class: "app-screen" },
      h("div", { class: "app-cols app-cols--wide" }, hostPanel(i.host), servicesPanel(i.services, i.docker)),
      h("div", { class: "app-cols" }, backupsPanel(i.backups), certsPanel(i.certs), deploysPanel(i.deploys)),
      quotasPanel(i.quotas),
      databasesPanel(r),
      h("div", { class: "app-cols app-cols--wide" }, collectorsPanel(r), unmonitoredPanel(i)));
  },
};

function hostPanel(host) {
  if (!host) return panel({ title: "Host" }, empty("sem dado"));
  const stale = !!host.stale || host.state !== "ok";
  const badge = host.state === "ok" ? ageBadge({ ageS: host.age_s, stale: host.stale }) : chip("warn", host.state || "sem dado");
  // no ruler exists for CPU, memory and disks in /api/settings/thresholds: meters show the value without a colour verdict
  const disks = Object.entries(host.disks || {});
  return panel({ title: "Host", meta: badge },
    stale ? h("p", { class: "app-sub" }, host.state === "ok" ? `Amostra antiga (${ageText(host.age_s)}): os números podem ter mudado.` : `Estado do coletor: ${host.state}.`) : null,
    h("div", { class: "app-meters" },
      meter({ label: "CPU", pct: host.cpu_percent }), meter({ label: "Memória", pct: host.mem_percent }),
      disks.map(([name, d]) => meter({ label: `Disco ${name}`, pct: d && d.percent, text: d ? `${pctText(d.percent)} · ${sizeText(d.used)} de ${sizeText(d.total)}` : "sem dado" }))),
    kv([["Uptime", typeof host.uptime_s === "number" ? ageText(host.uptime_s) : "sem dado"], ["Faixas de cor", "o cockpit não define faixa para CPU, memória e disco"]]));
}

function servicesPanel(services, docker) {
  const items = services && services.items ? Object.entries(services.items) : [];
  const down = new Set((services && services.down) || []);
  const d = docker || {};
  // two separate badges: HEALTH (what is down) and FRESHNESS (is the collector data recent)
  const health = down.size ? chip("warn", `${down.size} parado${down.size === 1 ? "" : "s"}`) : items.length ? chip("ok", "todos no ar") : chip("neutral", "sem dado");
  const fresh = services && services.state ? (services.state === "ok" ? chip("neutral", "dado em dia") : chip("warn", `dado ${services.state}`)) : null;
  const dockerHealth = d.state !== "ok" ? chip("neutral", "sem dado") : d.down && d.down.length ? chip("warn", `${d.down.length} parado${d.down.length === 1 ? "" : "s"}`) : chip("ok", "todos rodando");
  return panel({ title: "Serviços e containers", meta: h("span", { class: "app-row" }, health, fresh) },
    items.length ? h("ul", { class: "app-items" }, items.sort((a, b) => Number(down.has(b[0])) - Number(down.has(a[0])) || a[0].localeCompare(b[0])).map(([name, up]) =>
      h("li", null, h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, name), up ? chip("ok", "no ar") : chip("fail", "parado"))))) : empty("Sem dado de serviços."),
    h("div", { class: "app-row" }, h("strong", null, "Docker"), dockerHealth, d.state === "ok" ? h("span", { class: "app-sub" }, `${d.running}/${d.total} rodando`) : null,
      d.state === "ok" || typeof d.age_s === "number" ? ageBadge({ ageS: d.age_s, stale: d.state !== "ok" }) : chip("warn", `dado ${d.state || "sem dado"}`)),
    d.down && d.down.length ? h("p", { class: "app-sub" }, `Parados: ${d.down.join(", ")}`) : null);
}

function backupsPanel(backups) {
  const list = backups || [];
  return panel({ title: "Backups", meta: String(list.length) },
    list.length ? h("ul", { class: "app-items" }, list.map((b) => h("li", null, h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, b.service), levelChip(b.level)), h("span", { class: "app-sub" }, b.reason || "")))) : empty("Nenhum backup registrado."));
}

function certsPanel(certs) {
  const list = certs || [];
  return panel({ title: "Certificados", meta: String(list.length) },
    list.length ? h("ul", { class: "app-items" }, list.map((c) => h("li", null, h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, c.host), levelChip(c.level)),
      h("span", { class: "app-sub" }, typeof c.days_left === "number" ? `${Math.floor(c.days_left)} dias restantes` : "sem dado")))) : empty("Nenhum certificado monitorado."));
}

function deploysPanel(deploys) {
  const list = deploys || [];
  return panel({ title: "Deploys recentes", meta: String(list.length) },
    list.length ? h("ul", { class: "app-items" }, list.map((d) => h("li", null, h("span", { class: "app-break" }, d.project || d.service || d.ref || "deploy"), h("span", { class: "app-sub" }, `${d.status || d.result || ""} ${agoText(d.ts || d.deployed_at)}`)))) : empty("Nenhum deploy registrado."));
}

function quotasPanel(quotas) {
  const list = quotas || [];
  return dataTable({
    title: "Cotas (todas as janelas)", label: "Cotas por provedor e janela", searchLabel: "Buscar cota", keep: "quotas-search", rows: list, pageSize: 10, emptyText: "Sem medição de cota.",
    columns: [
      { label: "Provedor", value: (q) => q.provider, cell: (q) => q.provider },
      { label: "Janela", value: (q) => q.window, cell: (q) => q.window },
      { label: "Uso", num: true, value: (q) => q.pct ?? -1, cell: (q) => `${compactNumber(q.used)} de ${compactNumber(q.limit)} · ${pctText(q.pct)}` },
      { label: "Estado", value: (q) => levelInfo(q.level).word, cell: (q) => h("div", { class: "app-stack-tight" }, levelChip(q.level), h("span", { class: "app-sub" }, q.reason || "")) },
      { label: "Medido", value: (q) => q.ts || "", cell: (q) => agoText(q.ts) },
    ],
  });
}

function databasesPanel(r) {
  if (!r.databases.ok) return panel({ title: "Bancos" }, blockError("Bancos indisponíveis", r.databases.error));
  const dbs = r.databases.data.databases || [];
  const note = (d) => (d.reason || "");
  return dataTable({
    title: "Bancos", label: "Bancos de dados", searchLabel: "Buscar banco", keep: "dbs-search", rows: dbs, pageSize: 10,
    columns: [
      { label: "Banco", value: (d) => d.label || "", cell: (d) => h("div", { class: "app-stack-tight" }, h("span", { class: "app-break" }, d.label || `banco ${d.id}`), h("span", { class: "app-sub" }, d.project ? `projeto ${d.project}` : "sem projeto", d.critical ? " · crítico" : "")) },
      { label: "Sinal", value: (d) => levelInfo(d.level).word, cell: (d) => h("div", { class: "app-stack-tight" }, levelChip(d.level), h("span", { class: "app-sub" }, note(d))) },
      { label: "Tamanho", num: true, value: (d) => (d.stats && d.stats.total_bytes) ?? -1, cell: (d) => (d.stats ? sizeText(d.stats.total_bytes) : "sem dado") },
      { label: "WAL", num: true, value: (d) => (d.stats && d.stats.wal_bytes) ?? -1, cell: (d) => (d.stats ? sizeText(d.stats.wal_bytes) : "sem dado") },
      { label: "Último check", value: (d) => (d.quick_check && d.quick_check.ts) || "", cell: (d) => (d.quick_check && d.quick_check.ts ? h("span", null, agoText(d.quick_check.ts), " ", d.quick_check.ok === true ? chip("ok", "íntegro") : d.quick_check.ok === false ? chip("fail", "falhou") : chip("neutral", "não verificado")) : chip("neutral", d.monitored === false ? "não monitorado" : "só metadados")) },
    ],
  });
}

function collectorsPanel(r) {
  if (!r.collect.ok) return panel({ title: "Coletores" }, blockError("Coletores indisponíveis", r.collect.error));
  const c = r.collect.data;
  return panel({ title: "Coletores", meta: c.pending_requests ? chip("info", `${c.pending_requests} pedido(s) na fila`) : ageBadge({ at: c.sampled_at, live: true }) },
    h("ul", { class: "app-items" }, (c.collectors || []).map((x) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow" }, x.name), chip(COLLECTOR_TONE[x.state] || "neutral", COLLECTOR_WORD[x.state] || x.state), h("span", { class: "app-sub" }, `há ${ageText(x.age_s)} · a cada ${ageText(x.interval_s)}`)),
      x.error ? h("span", { class: "app-sub" }, x.error) : null))));
}

function unmonitoredPanel(i) {
  const row = (name, b, extra) => h("li", null, h("div", { class: "app-row" }, h("span", { class: "app-grow" }, name), chip("neutral", (b && b.state) || "não monitorado")), extra ? h("span", { class: "app-sub" }, extra) : null);
  return panel({ title: "Não monitorado", meta: "sem coletor" },
    h("ul", { class: "app-items" }, row("Free tiers (Cloudflare, Supabase, Convex, Firebase)", i.free_tiers), row("DNS", i.dns), row("Terminal web", i.terminal_web), row("Cofre de segredos", i.cofre, i.cofre && i.cofre.note)),
    h("p", { class: "app-sub" }, "Sem coletor, o cockpit não mostra número: nunca aparece como verde."));
}

