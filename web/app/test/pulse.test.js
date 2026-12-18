import { test } from "node:test";
import assert from "node:assert/strict";
import { pulseBadges, worstOkLevel, badStates, pulseHref, quotaKind, splitProvider, groupQuotas, quotaAgents, STATE_INFO, INFRA_SECTIONS } from "../lib/pulse.js";

const STATES = ["ok", "unknown", "stale", "failed", "na"];
const LEVELS = ["green", "yellow", "red", "unknown"];

test("invariant: a level tone is never produced unless state is ok, for every state x level", () => {
  for (const state of STATES) for (const level of LEVELS) {
    const b = pulseBadges({ state, level });
    if (state === "ok") assert.ok(b.levelTone !== null, `${state}/${level} has a level`);
    else { assert.equal(b.levelTone, null, `${state}/${level}`); assert.equal(b.levelWord, null); }
    assert.notEqual(b.stateTone, "ok", "the state chip is never the green health tone");
  }
});

test("green only for ok+green; unknown level on ok state is neutral, not green", () => {
  const greens = [];
  for (const state of STATES) for (const level of LEVELS) if (pulseBadges({ state, level }).levelTone === "ok") greens.push(`${state}/${level}`);
  assert.deepEqual(greens, ["ok/green"]);
  assert.equal(pulseBadges({ state: "ok", level: "unknown" }).levelTone, "neutral");
});

test("distinct state words and tones", () => {
  assert.deepEqual(STATES.map((s) => STATE_INFO[s].word), ["em dia", "sem dado", "desatualizado", "falha", "não se aplica"]);
  assert.equal(pulseBadges({ state: "stale", level: "red" }).stateTone, "warn");
  assert.equal(pulseBadges({ state: "failed", level: "green" }).stateTone, "fail");
  assert.equal(pulseBadges({ state: "unknown", level: "green" }).stateTone, "neutral");
  assert.equal(pulseBadges({ state: "na", level: "green" }).stateTone, "neutral");
  assert.equal(pulseBadges({ state: "???", level: "green" }).stateWord, "sem dado");
  assert.equal(pulseBadges(null).levelTone, null);
});

test("worstOkLevel ignores non-ok states and unknown levels", () => {
  const items = [{ state: "ok", level: "green" }, { state: "ok", level: "yellow" }, { state: "stale", level: "red" }, { state: "na", level: "unknown" }];
  assert.equal(worstOkLevel(items), "yellow");
  assert.equal(worstOkLevel([{ state: "stale", level: "red" }]), null);
  assert.equal(worstOkLevel([{ state: "ok", level: "unknown" }]), null);
  assert.equal(worstOkLevel([{ state: "ok", level: "red" }, { state: "ok", level: "green" }]), "red");
  assert.equal(worstOkLevel([]), null);
  assert.deepEqual(badStates([{ state: "stale" }, { state: "failed" }, { state: "failed" }, { state: "unknown" }, { state: "ok" }]), { stale: 1, failed: 2, unknown: 1 });
});

test("pulseHref points at sections of Infra & Quotas; bancos at its own screen", () => {
  assert.equal(pulseHref({ id: "rede", detail_href: "#/infra" }), "#/infra/rede");
  assert.equal(pulseHref({ id: "quotas" }), "#/infra/quotas");
  assert.equal(pulseHref({ id: "certificados" }), "#/infra/certificados");
  assert.equal(pulseHref({ id: "backup" }), "#/infra/backup");
  assert.equal(pulseHref({ id: "bancos", detail_href: "#/bancos" }), "#/infra/bancos");
  assert.equal(pulseHref({ id: "bancos", detail_href: "javascript:alert(1)" }), "#/infra/bancos");
  assert.equal(pulseHref({ id: "servicos" }), "#/infra/host");
  assert.equal(pulseHref({ id: "docker" }), "#/infra/host");
  assert.equal(pulseHref({ id: "outro" }), "#/infra");
  assert.deepEqual(INFRA_SECTIONS.map((s) => s.id), ["rede", "quotas", "backup", "bancos", "certificados", "host", "cofre", "coletores"]);
  assert.equal(pulseHref({ id: "cofre" }), "#/infra/cofre");
});

const Q = (provider, window, pct, extra = {}) => ({ provider, window, used: 1, limit: 100, pct, level: "green", reason: "", ts: "2026-12-04T10:00:00Z", ...extra });

test("quotaKind separates rate limits from quotas; splitProvider", () => {
  assert.equal(quotaKind("1m"), "limite"); assert.equal(quotaKind("30m"), "limite");
  for (const w of ["5h", "daily", "weekly", "monthly"]) assert.equal(quotaKind(w), "cota");
  assert.deepEqual(splitProvider("claude:tokens"), { agent: "claude", metric: "tokens" });
  assert.deepEqual(splitProvider("solo"), { agent: "solo", metric: "uso" });
  assert.deepEqual(splitProvider(null), { agent: "?", metric: "uso" });
});

test("groupQuotas places 5h in cotas and orders 5h before daily/weekly", () => {
  const rows = [Q("agy:gemini", "weekly", 45), Q("agy:gemini", "5h", 45), Q("agy:requests", "1m", 10)];
  const g = groupQuotas(rows, { sort: "nome" })[0];
  assert.deepEqual(g.cotas.map((x) => x.window), ["5h", "weekly"]);
  assert.deepEqual(g.limites.map((x) => x.window), ["1m"]);
});

test("groupQuotas groups by agent, splits windows and puts the highest use first", () => {
  const rows = [Q("a:tokens", "weekly", 10), Q("a:requests", "1m", 90), Q("b:tokens", "monthly", 70), Q("b:requests", "monthly", 20), Q("a:requests", "weekly", 40), Q("c:tokens", "daily", 0)];
  const g = groupQuotas(rows);
  assert.deepEqual(g.map((x) => x.agent), ["a", "b", "c"], "a has the 90% rate limit; b 70; c 0");
  const a = g[0];
  assert.deepEqual(a.cotas.map((x) => `${x.metric}/${x.window}`), ["requests/weekly", "tokens/weekly"], "highest use first");
  assert.deepEqual(a.limites.map((x) => x.window), ["1m"]);
  assert.equal(a.maxPct, 90);
  const byName = groupQuotas(rows, { sort: "nome" });
  assert.deepEqual(byName.map((x) => x.agent), ["a", "b", "c"]);
  assert.deepEqual(byName[1].cotas.map((x) => x.metric), ["requests", "tokens"]);
});

test("groupQuotas filters by agent, ignores unlimited in maxPct and tolerates empty input", () => {
  const rows = [Q("a:tokens", "weekly", 10), Q("b:tokens", "weekly", 50)];
  assert.deepEqual(groupQuotas(rows, { agent: "b" }).map((x) => x.agent), ["b"]);
  assert.deepEqual(groupQuotas(rows, { agent: "zzz" }), []);
  assert.deepEqual(groupQuotas(null), []);
  const unl = groupQuotas([Q("o:tokens", "weekly", 0, { limit: 999999999 })]);
  assert.equal(unl[0].maxPct, -1);
  assert.deepEqual(quotaAgents(rows), ["a", "b"]);
});
