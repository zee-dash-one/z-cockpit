// Infra dashboard (pure): the alert strip and the big-number cards. Every number carries the state of its observation;
// a card is never green unless the data is fresh (state ok) and the level says so. No threshold is invented here:
// quota uses the user's ruler (stateFromThresholds); the other areas use the level the server computed from the user's ruler.
import { pulseBadges, pulseHref, isUnlimited, quotaKind, splitProvider } from "./pulse.js";
import { stateFromThresholds, pctText } from "./format.js";
import { pickMetric } from "./live.js";

const RANK = { ok: 1, neutral: 0, warn: 2, fail: 3 };
const itemOf = (summary, id) => (summary && summary.ok ? (summary.data.items || []).find((x) => x.id === id) : null) || null;
const worst = (a, b) => ((RANK[b] ?? 0) > (RANK[a] ?? 0) ? b : a);

/** Tone for an area from its pulse item: the level when the state is ok, else the state tone. null without an item. */
export function itemTone(item) {
  if (!item) return null;
  const b = pulseBadges(item);
  if (item.state === "ok") return b.levelTone === "info" ? "neutral" : b.levelTone;
  return b.stateTone === "info" ? "neutral" : b.stateTone;
}

/** Pulse items that need attention: failed, stale, unknown ("sem dado") or fresh with level yellow/red. `na` is left out. */
export function dashboardAlerts(summary) {
  if (!summary || !summary.ok) return [];
  const out = [];
  for (const it of summary.data.items || []) {
    const b = pulseBadges(it);
    let tone = null, word = null;
    if (it.state === "failed") { tone = "fail"; word = b.stateWord; }
    else if (it.state === "stale") { tone = "warn"; word = b.stateWord; }
    else if (it.state === "unknown") { tone = "neutral"; word = b.stateWord; }
    else if (it.state === "ok" && it.level === "red") { tone = "fail"; word = b.levelWord; }
    else if (it.state === "ok" && it.level === "yellow") { tone = "warn"; word = b.levelWord; }
    else if (it.state === "ok" && b.levelTone !== "ok") { tone = "neutral"; word = b.levelWord; } // ok without a real level is not green
    if (tone) out.push({ id: it.id, label: it.label || it.id, tone, word, reason: it.reason || "", href: pulseHref(it) });
  }
  return out.sort((a, b) => RANK[b.tone] - RANK[a.tone]);
}

/** "clear" only when the summary loaded, at least one area has a fresh observation and nothing needs attention. */
export function dashboardVerdict(summary) {
  if (!summary || !summary.ok) return { kind: "unavailable", alerts: [] };
  const items = summary.data.items || [];
  const alerts = dashboardAlerts(summary);
  if (alerts.length) return { kind: "alerts", alerts };
  if (!items.some((x) => x.state === "ok")) return { kind: "nodata", alerts };
  return { kind: "clear", alerts, count: items.filter((x) => x.state === "ok").length };
}

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
export const ALERT_MAX = 80;

/** Visible text cut to at most `max` characters (code points), ending in "…" at a word boundary when possible. */
export function truncateText(s, max = ALERT_MAX) {
  const chars = Array.from(String(s || ""));
  if (chars.length <= max) return chars.join("");
  const cut = chars.slice(0, max - 1).join("");
  const sp = cut.lastIndexOf(" ");
  return `${(sp > max / 2 ? cut.slice(0, sp) : cut).trimEnd()}…`;
}

/**
 * One line for an alert of the "Em alerta" strip: { text, full }. `text` is a short count taken from the data already loaded
 * (banks with a problem, nodes offline, stopped services, stopped containers); without a count it is the server's reason.
 * `text` is at most ALERT_MAX characters; `full` is the whole reason, for title/aria-label. Never contains "null".
 */
export function alertLine(alert, infra, network) {
  const reason = typeof alert.reason === "string" ? alert.reason.trim() : "";
  const word = typeof alert.word === "string" ? alert.word : "";
  const full = reason || word || "";
  const i = infra && infra.ok ? infra.data : null;
  let count = null;
  if (alert.id === "bancos" && i && i.databases && i.databases.counts) {
    const c = i.databases.counts;
    const bad = (c.red || 0) + (c.yellow || 0);
    const unk = c.unknown || 0;
    if (bad) count = `${plural(bad, "banco com problema", "bancos com problema")}${unk ? `, ${unk} sem dado` : ""}`;
    else if (unk) count = plural(unk, "banco sem dado", "bancos sem dado");
  } else if (alert.id === "rede") {
    const ts = network && network.ok ? network.data.tailscale : null;
    if (ts && typeof ts.peers_online === "number" && typeof ts.peers_total === "number" && ts.peers_online < ts.peers_total) count = plural(ts.peers_total - ts.peers_online, "nó offline", "nós offline");
  } else if (alert.id === "host" && i && i.services && i.services.items) {
    const down = Object.values(i.services.items).filter((v) => !v).length;
    if (down) count = plural(down, "serviço parado", "serviços parados");
  }
  return { text: truncateText(count || full || "sem detalhe"), full: full || count || "" };
}

const NO_DATA = (id, label, href, sub = "sem dado", tone = "neutral") => ({ id, label, value: "sem dado", sub, tone, href, missing: true });
const stateSub = (state) => ({ stale: "desatualizado", failed: "falha", unknown: "sem dado" }[state] || "sem dado");
const stateTone = (state) => ({ stale: "warn", failed: "fail" }[state] || "neutral");
const days = (d) => (d < 1 ? `${Math.round(d * 24)} h` : `${Math.round(d)} d`);

/**
 * Big-number cards from the dashboard data: { summary, infra, network, thresholds, collect } (loadAll blocks).
 * Each card: { id, label, value, sub, tone, href, missing }.
 */
export function dashboardCards({ summary, infra, network, thresholds, live }) {
  const i = infra && infra.ok ? infra.data : null;
  const cards = [];
  const host = i && i.host;
  const hostFresh = !!host && host.state === "ok" && !host.stale;
  const hostTone = itemTone(itemOf(summary, "host")) || "neutral";
  const hostCard = (id, label, pct, sub) => (!hostFresh ? NO_DATA(id, label, "#/infra/host", host ? stateSub(host.stale ? "stale" : host.state) : "sem dado", host ? stateTone(host.stale ? "stale" : host.state) : "neutral")
    : typeof pct !== "number" ? NO_DATA(id, label, "#/infra/host") : { id, label, value: pctText(pct), sub, tone: hostTone, href: "#/infra/host" });
  // CPU and memory: the API sampler's 5 s average when it exists; else the collector's short-window value, labelled as such.
  const liveCard = (id, label, field, collectorPct) => {
    const m = pickMetric(live, field, hostFresh ? collectorPct : null);
    if (m.live) return { id, label, value: pctText(m.pct), sub: m.sub, tone: hostFresh ? hostTone : "neutral", href: "#/infra/host" };
    return hostCard(id, label, collectorPct, m.sub);
  };
  cards.push(liveCard("cpu", "CPU", "cpu", host && host.cpu_percent));
  cards.push(liveCard("mem", "Memória", "mem", host && host.mem_percent));
  const disks = host ? Object.entries(host.disks || {}).filter(([, d]) => d && typeof d.percent === "number") : [];
  const fullest = disks.sort((a, b) => b[1].percent - a[1].percent)[0];
  cards.push(hostCard("disk", "Disco mais cheio", fullest && fullest[1].percent, fullest ? fullest[0] : ""));

  const sv = i && i.services;
  const svItems = sv && sv.items ? Object.entries(sv.items) : [];
  if (!sv || sv.state !== "ok" || !svItems.length) cards.push(NO_DATA("services", "Serviços ativos", "#/infra/host", sv && sv.state && sv.state !== "ok" ? stateSub(sv.state) : "sem dado", sv ? stateTone(sv.state) : "neutral"));
  else {
    const up = svItems.filter(([, v]) => v).length;
    const down = svItems.length - up;
    cards.push({ id: "services", label: "Serviços ativos", value: `${up} de ${svItems.length}`, sub: down ? `${down} parado${down === 1 ? "" : "s"}` : "todos no ar", tone: down ? "fail" : "ok", href: "#/infra/host" });
  }

  const dk = i && i.docker;
  if (!dk || dk.state !== "ok" || typeof dk.total !== "number") cards.push(NO_DATA("docker", "Containers rodando", "#/infra/host", dk && dk.state && dk.state !== "ok" ? stateSub(dk.state) : "sem dado", dk ? stateTone(dk.state) : "neutral"));
  else {
    const down = (dk.down || []).length;
    cards.push({ id: "docker", label: "Containers rodando", value: `${dk.running} de ${dk.total}`, sub: down ? `${down} parado${down === 1 ? "" : "s"}` : "todos rodando", tone: down ? "warn" : "ok", href: "#/infra/host" });
  }

  const net = network && network.ok ? network.data : null;
  const ts = net && net.tailscale;
  if (!ts || ts.state !== "ok" || typeof ts.peers_online !== "number") cards.push(NO_DATA("tailscale", "Nós Tailscale online", "#/infra/rede", ts ? stateSub(ts.state) : "sem dado", ts ? stateTone(ts.state) : "neutral"));
  else {
    const t = itemTone(ts);
    cards.push({ id: "tailscale", label: "Nós Tailscale online", value: `${ts.peers_online} de ${ts.peers_total}`, sub: ts.peers_online < ts.peers_total ? `${ts.peers_total - ts.peers_online} offline` : "todos online", tone: t === "ok" || t === "neutral" ? (ts.peers_online < ts.peers_total ? "warn" : t) : t, href: "#/infra/rede" });
  }

  const bk = i && Array.isArray(i.backups) ? i.backups.filter((b) => b.value && typeof b.value.age_days === "number") : [];
  const bkTone = itemTone(itemOf(summary, "backup"));
  if (!bk.length) cards.push(NO_DATA("backup", "Último backup", "#/infra/backup", i ? "nenhum registrado" : "sem dado"));
  else {
    const last = bk.reduce((a, b) => (b.value.age_days < a.value.age_days ? b : a));
    cards.push({ id: "backup", label: "Último backup", value: `há ${days(last.value.age_days)}`, sub: last.service || "", tone: bkTone || "neutral", href: "#/infra/backup" });
  }

  const dbs = i && i.databases;
  const dbTone = itemTone(itemOf(summary, "bancos"));
  if (!dbs || !dbs.counts) cards.push(NO_DATA("bancos", "Bancos com problema", "#/infra/bancos"));
  else {
    const bad = (dbs.counts.red || 0) + (dbs.counts.yellow || 0);
    const unk = dbs.counts.unknown || 0;
    cards.push({ id: "bancos", label: "Bancos com problema", value: String(bad), sub: `de ${dbs.count} registrados${unk ? `, ${unk} sem dado` : ""}`,
      tone: dbs.counts.red ? "fail" : bad ? "warn" : unk ? "neutral" : dbTone === "ok" ? "ok" : "neutral", href: "#/infra/bancos" });
  }

  const th = thresholds && thresholds.ok ? (thresholds.data.effective || {}).quota : null;
  const qItem = itemOf(summary, "quotas");
  const qFresh = !qItem || qItem.state === "ok";
  const quotas = (i && i.quotas || []).filter((q) => quotaKind(q.window) === "cota" && !isUnlimited(q) && typeof q.pct === "number");
  if (!quotas.length) cards.push(NO_DATA("quota", "Quota mais alta", "#/infra/quotas", i ? "sem medição" : "sem dado"));
  else {
    const top = quotas.reduce((a, b) => (b.pct > a.pct ? b : a));
    cards.push({ id: "quota", label: "Quota mais alta", value: pctText(top.pct), sub: `${splitProvider(top.provider).agent}${qFresh ? "" : " (desatualizado)"}`,
      tone: qFresh ? (stateFromThresholds(top.pct, th) || "neutral") : "warn", href: "#/infra/quotas" });
  }

  const certs = (i && i.certs || []).filter((c) => typeof c.days_left === "number");
  const cTone = itemTone(itemOf(summary, "certificados"));
  if (!certs.length) cards.push(NO_DATA("certs", "Certificado que vence primeiro", "#/infra/certificados", i ? "nenhum monitorado" : "sem dado"));
  else {
    const first = certs.reduce((a, b) => (b.days_left < a.days_left ? b : a));
    cards.push({ id: "certs", label: "Certificado que vence primeiro", value: `${Math.floor(first.days_left)} dias`, sub: first.host || "", tone: cTone || "neutral", href: "#/infra/certificados" });
  }
  cards.push(cofreCard(i && i.cofre));
  return cards;
}

/** "Cofre" card: pending items (absent required keys + overdue rotation). Locked is a warning; not configured or no data is neutral, never green. */
export function cofreCard(c) {
  const href = "#/infra/cofre";
  if (!c || c.state === "unknown") return NO_DATA("cofre", "Cofre", href);
  if (c.state === "na") return NO_DATA("cofre", "Cofre", href, "não configurado");
  if (c.state !== "ok") return NO_DATA("cofre", "Cofre", href, stateSub(c.state), stateTone(c.state));
  const n = c.counts || {};
  const bad = (n.missing_required || 0) + (n.overdue || 0);
  const locked = c.vault === "locked";
  const sub = [locked ? "trancado" : null, n.missing_required ? `${n.missing_required} ausente${n.missing_required === 1 ? "" : "s"}` : null,
    n.overdue ? `${n.overdue} rotação vencida` : null, n.near_due ? `${n.near_due} perto do prazo` : null].filter(Boolean).join(" · ");
  const tone = bad ? "fail" : locked || n.near_due ? "warn" : c.vault === "open" ? "ok" : "neutral";
  return { id: "cofre", label: "Cofre: pendências", value: String(bad), sub: sub || "rotação em dia", tone, href };
}

const PROBE_WORD = { ok: "ok", warn: "aviso", fail: "falha", neutral: "sem dado" };
export const PROBE_GLYPH = { ok: "●", warn: "▲", fail: "■", neutral: "○" }; // shape differs per tone: colour is never the only cue

/**
 * One probe target -> { id, name, tone, text, href }. Uses the state/level the server computed (no threshold here):
 * green only when state is ok AND level is green; off, stale, failed, unknown and unlevelled targets are never green.
 * `text` is the accessible words, e.g. "ok · 14 ms", "desligado", "falha · 3 falhas seguidas".
 */
export function probeTarget(t) {
  const name = (t && (t.label || t.host)) || "alvo";
  const ms = t && t.sample && typeof t.sample.latency_ms === "number" ? `${t.sample.latency_ms} ms` : null;
  let tone, word;
  if (!t || t.enabled === false) { tone = "neutral"; word = "desligado"; }
  else {
    const b = pulseBadges(t);
    if (t.state === "ok") {
      tone = b.levelTone === "ok" || b.levelTone === "warn" || b.levelTone === "fail" ? b.levelTone : "neutral";
      word = tone === "neutral" ? "sem nível" : PROBE_WORD[tone];
    } else { tone = b.stateTone === "warn" || b.stateTone === "fail" ? b.stateTone : "neutral"; word = b.stateWord; }
  }
  const fails = t && t.consecutive_failures > 0 && tone !== "ok" && t.enabled !== false ? `${t.consecutive_failures} falha${t.consecutive_failures === 1 ? "" : "s"} seguida${t.consecutive_failures === 1 ? "" : "s"}` : null;
  const text = [word, tone !== "neutral" || t.state === "stale" ? ms : null, fails].filter(Boolean).join(" · ");
  return { id: t && t.id, name, tone, text, href: "#/infra/rede" };
}

/** Card model for "Sonda": { tone, summary, items }. `network` is the loadAll block of /api/network. */
export function probeCard(network) {
  if (!network || !network.ok) return { tone: "neutral", summary: "indisponível", items: [], unavailable: true };
  const items = (network.data.targets || []).map(probeTarget);
  if (!items.length) return { tone: "neutral", summary: "Nenhuma sonda cadastrada", items };
  const bad = items.filter((i) => i.tone === "warn" || i.tone === "fail");
  const gray = items.filter((i) => i.tone === "neutral");
  const n = `${items.length} alvo${items.length === 1 ? "" : "s"}`;
  if (bad.length) return { tone: bad.some((i) => i.tone === "fail") ? "fail" : "warn", summary: `${n} · ${bad.length} em alerta`, items };
  if (gray.length) return { tone: "neutral", summary: `${n} · ${gray.length} sem dado`, items };
  return { tone: "ok", summary: `${n} · todos ok`, items };
}

/** Detalhe de um deploy: ambiente, commit curto (7) e job, só o que veio (deploys antigos não têm). -> texto ("" se nada). */
export function deployMeta(d) {
  const x = d || {};
  const parts = [];
  if (x.env != null && String(x.env).trim()) parts.push(`ambiente ${String(x.env).trim()}`);
  if (x.commit_sha != null && String(x.commit_sha).trim()) parts.push(`commit ${String(x.commit_sha).trim().slice(0, 7)}`);
  if (x.job_id != null && String(x.job_id).trim()) parts.push(`job ${String(x.job_id).trim()}`);
  return parts.join(" · ");
}
