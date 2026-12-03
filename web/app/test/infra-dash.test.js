import { test } from "node:test";
import assert from "node:assert/strict";
import { dashboardAlerts, dashboardVerdict, dashboardCards, itemTone, deployMeta } from "../lib/infra-dash.js";

const sum = (...items) => ({ ok: true, data: { items } });
const it = (id, state, level, extra = {}) => ({ id, label: id, state, level, reason: "r", ...extra });
const card = (cards, id) => cards.find((c) => c.id === id);

test("alerts: only yellow/red (fresh), failed, stale and unknown; na and green are left out; worst first", () => {
  const a = dashboardAlerts(sum(it("rede", "ok", "green"), it("quotas", "ok", "yellow"), it("backup", "failed", "red"), it("host", "stale", "green"),
    it("bancos", "unknown", "unknown"), it("certificados", "na", "unknown"), it("coletores", "ok", "red")));
  assert.deepEqual(a.map((x) => x.id), ["backup", "coletores", "quotas", "host", "bancos"]);
  assert.equal(a.find((x) => x.id === "quotas").href, "#/infra/quotas");
  assert.equal(a.find((x) => x.id === "bancos").tone, "neutral");
});

test("verdict is clear only with fresh data and nothing in alert; never green on missing data", () => {
  assert.equal(dashboardVerdict(sum(it("rede", "ok", "green"), it("host", "ok", "green"))).kind, "clear");
  assert.equal(dashboardVerdict(sum(it("rede", "ok", "green"), it("host", "unknown", "unknown"))).kind, "alerts");
  assert.equal(dashboardVerdict(sum(it("rede", "ok", "green"), it("host", "stale", "green"))).kind, "alerts");
  assert.equal(dashboardVerdict(sum(it("rede", "na", "unknown"))).kind, "nodata");
  assert.equal(dashboardVerdict(sum()).kind, "nodata");
  assert.equal(dashboardVerdict({ ok: false, error: "x" }).kind, "unavailable");
  assert.equal(dashboardVerdict(null).kind, "unavailable");
  assert.equal(dashboardVerdict(sum(it("rede", "ok", "unknown"))).kind, "alerts"); // ok without a real level is not green
});

test("itemTone follows the level only when the state is ok", () => {
  assert.equal(itemTone(it("a", "ok", "green")), "ok");
  assert.equal(itemTone(it("a", "ok", "red")), "fail");
  assert.equal(itemTone(it("a", "stale", "green")), "warn");
  assert.equal(itemTone(it("a", "failed", "green")), "fail");
  assert.equal(itemTone(it("a", "unknown", "green")), "neutral");
  assert.equal(itemTone(null), null);
});

const FULL = {
  summary: sum(it("host", "ok", "green"), it("backup", "ok", "green"), it("bancos", "ok", "green"), it("certificados", "ok", "yellow"), it("quotas", "ok", "green")),
  infra: { ok: true, data: {
    host: { state: "ok", stale: false, cpu_percent: 12.3, mem_percent: 55, disks: { "/": { percent: 40 }, "/data": { percent: 81 } } },
    services: { state: "ok", items: { a: true, b: true, c: false }, down: ["c"] },
    docker: { state: "ok", running: 4, total: 5, down: ["x"] },
    backups: [{ service: "pg", value: { age_days: 2 } }, { service: "git", value: { age_days: 0.5 } }],
    databases: { count: 6, counts: { green: 4, yellow: 1, red: 0, unknown: 1 } },
    quotas: [{ provider: "claude:tokens", window: "weekly", pct: 85, limit: 100 }, { provider: "codex:tokens", window: "daily", pct: 20, limit: 100 }, { provider: "x:requests", window: "1m", pct: 99, limit: 100 }, { provider: "y:tokens", window: "monthly", pct: 99, limit: 999_999_999 }],
    certs: [{ host: "a.example", days_left: 40.7 }, { host: "b.example", days_left: 12.2 }],
  } },
  network: { ok: true, data: { tailscale: { state: "ok", level: "green", peers_online: 3, peers_total: 4, reason: "" } } },
  thresholds: { ok: true, data: { effective: { quota: { warn_pct: 70, danger_pct: 90, enabled: true } } } },
};

test("cards: the numbers that matter, with the user's quota ruler", () => {
  const c = dashboardCards(FULL);
  assert.deepEqual(c.map((x) => x.id), ["cpu", "mem", "disk", "services", "docker", "tailscale", "backup", "bancos", "quota", "certs", "cofre"]);
  assert.equal(card(c, "disk").sub, "/data");
  assert.match(card(c, "disk").value, /81/);
  assert.equal(card(c, "services").value, "2 de 3");
  assert.equal(card(c, "services").tone, "fail");
  assert.equal(card(c, "docker").value, "4 de 5");
  assert.equal(card(c, "tailscale").value, "3 de 4");
  assert.equal(card(c, "tailscale").tone, "warn");
  assert.equal(card(c, "backup").value, "há 12 h");
  assert.equal(card(c, "backup").sub, "git");
  assert.equal(card(c, "bancos").value, "1");
  assert.equal(card(c, "bancos").tone, "warn");
  assert.match(card(c, "quota").value, /85/);
  assert.equal(card(c, "quota").sub, "claude");
  assert.equal(card(c, "quota").tone, "warn"); // 85 >= warn 70, <= danger 90
  assert.equal(card(c, "certs").sub, "b.example");
  assert.equal(card(c, "certs").value, "12 dias");
  assert.equal(card(c, "certs").tone, "warn");
  assert.equal(card(c, "cpu").tone, "ok");
  for (const x of c) assert.match(x.href, /^#\/infra\/[a-z]+$/);
});

test("cards: quota has no tone without the ruler and goes warn when the collector is not fresh", () => {
  const noRuler = dashboardCards({ ...FULL, thresholds: { ok: false } });
  assert.equal(card(noRuler, "quota").tone, "neutral");
  const stale = dashboardCards({ ...FULL, summary: sum(it("quotas", "stale", "green")) });
  assert.equal(card(stale, "quota").tone, "warn");
  assert.match(card(stale, "quota").sub, /desatualizado/);
});

test("cards: stale or missing data shows 'sem dado', never a green number", () => {
  const staleHost = { ...FULL, infra: { ok: true, data: { ...FULL.infra.data, host: { ...FULL.infra.data.host, state: "stale" }, services: { state: "failed", items: { a: true } }, docker: { state: "unknown" } } } };
  const c = dashboardCards(staleHost);
  for (const id of ["cpu", "mem", "disk", "services", "docker"]) { assert.equal(card(c, id).value, "sem dado", id); assert.notEqual(card(c, id).tone, "ok", id); }
  assert.equal(card(c, "services").tone, "fail");
  const none = dashboardCards({ summary: { ok: false }, infra: { ok: false }, network: { ok: false }, thresholds: { ok: false } });
  assert.equal(none.length, 11);
  for (const x of none) { assert.equal(x.value, "sem dado"); assert.equal(x.tone, "neutral"); }
});

import { probeTarget, probeCard } from "../lib/infra-dash.js";
const tg = (o) => ({ id: 1, label: "Internet (Cloudflare)", enabled: true, state: "ok", level: "green", sample: { latency_ms: 14 }, consecutive_failures: 0, ...o });

test("probeTarget: green only for fresh ok + green; everything else is never green", () => {
  const ok = probeTarget(tg());
  assert.deepEqual([ok.name, ok.tone, ok.text, ok.href], ["Internet (Cloudflare)", "ok", "ok · 14 ms", "#/infra/rede"]);
  assert.equal(probeTarget(tg({ level: "yellow" })).tone, "warn");
  assert.equal(probeTarget(tg({ level: "red" })).tone, "fail");
  assert.equal(probeTarget(tg({ level: "unknown" })).tone, "neutral");
  assert.equal(probeTarget(tg({ state: "stale" })).tone, "warn");
  assert.equal(probeTarget(tg({ state: "stale" })).text, "desatualizado · 14 ms");
  const f = probeTarget(tg({ state: "failed", level: "red", sample: null, consecutive_failures: 3 }));
  assert.deepEqual([f.tone, f.text], ["fail", "falha · 3 falhas seguidas"]);
  assert.equal(probeTarget(tg({ state: "unknown", level: "unknown" })).tone, "neutral");
  const off = probeTarget(tg({ enabled: false }));
  assert.deepEqual([off.tone, off.text], ["neutral", "desligado"]);
});

test("probeCard: summary and tone; empty and unavailable are gray", () => {
  const net = (...t) => ({ ok: true, data: { targets: t } });
  assert.deepEqual([probeCard(net(tg(), tg({ id: 2 }))).summary, probeCard(net(tg())).tone], ["2 alvos · todos ok", "ok"]);
  assert.equal(probeCard(net(tg(), tg({ id: 2, level: "yellow" }))).summary, "2 alvos · 1 em alerta");
  assert.equal(probeCard(net(tg(), tg({ id: 2, state: "failed", level: "red" }))).tone, "fail");
  assert.equal(probeCard(net(tg(), tg({ id: 2, enabled: false }))).tone, "neutral");
  assert.deepEqual([probeCard(net()).summary, probeCard(net()).tone], ["Nenhuma sonda cadastrada", "neutral"]);
  assert.equal(probeCard({ ok: false, error: "x" }).unavailable, true);
});

import { alertLine, truncateText, ALERT_MAX } from "../lib/infra-dash.js";

test("truncateText: at most ALERT_MAX code points, word boundary, no surrogate split", () => {
  assert.equal(truncateText("curto"), "curto");
  const long = "queue botz-chat (vazio?): arquivo vazio (0 bytes): candidato a limpeza; state.db /opt/data (vazio?): mais coisa";
  const t = truncateText(long);
  assert.ok(Array.from(t).length <= ALERT_MAX);
  assert.ok(t.endsWith("…"));
  assert.ok(long.startsWith(t.slice(0, -1)));
  assert.equal(Array.from(truncateText("🙂".repeat(100), 10)).length, 10);
  assert.equal(truncateText(""), "");
});

test("alertLine: counts from loaded data, full reason kept for title, never 'null'", () => {
  const bancos = it("bancos", "ok", "red", { label: "Bancos", reason: "queue botz-chat (vazio?): arquivo vazio (0 bytes): candidato a limpeza; state.db /opt/data (vazio?): x" });
  const infra = { ok: true, data: { databases: { count: 9, counts: { red: 1, yellow: 2, unknown: 1 } } } };
  const b = alertLine(bancos, infra, null);
  assert.equal(b.text, "3 bancos com problema, 1 sem dado");
  assert.equal(b.full, bancos.reason);
  assert.equal(alertLine(bancos, { ok: false }, null).text, truncateText(bancos.reason));
  const rede = it("rede", "ok", "red", { label: "Rede", reason: "2 nós" });
  const net = { ok: true, data: { tailscale: { peers_online: 3, peers_total: 5 } } };
  assert.equal(alertLine(rede, null, net).text, "2 nós offline");
  assert.equal(alertLine(rede, null, { ok: true, data: { tailscale: { peers_online: 5, peers_total: 5 } } }).text, "2 nós");
  const host = it("host", "failed", "unknown", { label: "Host", reason: "" });
  const svc = { ok: true, data: { services: { items: { a: true, b: false, c: false } } } };
  assert.equal(alertLine(host, svc, null).text, "2 serviços parados");
  const noReason = alertLine(it("backup", "failed", "unknown", { label: "Backup", reason: "", word: "falha" }), null, null);
  assert.deepEqual([noReason.text, noReason.full], ["falha", "falha"]);
  for (const x of [b, alertLine(rede, null, null), noReason]) assert.doesNotMatch(x.text, /null|undefined/);
});

test("deployMeta: env, commit curto (7) e job; deploy antigo sem os campos não quebra", () => {
  assert.equal(deployMeta({ env: "prod", commit_sha: "a54b9740123456789", job_id: 42 }), "ambiente prod · commit a54b974 · job 42");
  assert.equal(deployMeta({ commit_sha: "abc" }), "commit abc");
  for (const d of [{}, null, undefined, { env: null, commit_sha: "", job_id: null }, { project: "z", ok: 1 }]) assert.equal(deployMeta(d), "");
});
