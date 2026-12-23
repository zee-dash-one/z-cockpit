import { test } from "node:test";
import assert from "node:assert/strict";
import { normalize, editDistance, tokenMatchesTerm, filterGroups, highlightParts, AGENT_ALIASES } from "../lib/quota-search.js";
import { METRIC_WORD, classify, topMeters, restRows, compactLine, rowLabel, sharedTs, noCeiling, sortGroups, boardModel, loadView, saveView, DEFAULT_VIEW, accountQuotas, officialUsageLine, renewalLine, codexPlanSlots } from "../lib/quota-view.js";
import { groupQuotas } from "../lib/pulse.js";

const TS = "2026-12-04T22:21:25Z";
const row = (provider, window, used, limit, pct, ts = TS) => ({ provider, window, used, limit, pct, ts });
const ROWS = [
  row("agy:tokens", "weekly", 242460, 2000000, 12.1), row("agy:requests", "weekly", 13, 1000, 1.3), row("agy:requests", "1m", 1, 10, 10),
  row("claude:tokens", "weekly", 83274, 500000, 16.7), row("claude:requests", "weekly", 26, 1000, 2.6), row("claude:requests", "1m", 2, 10, 20),
  row("codex:tokens", "monthly", 359846, 1000000, 36), row("codex:requests", "monthly", 53, 1000, 5.3),
  row("gemini:requests", "daily", 14, 50, 28), row("gemini:tokens", "daily", 139080, 1500000, 9.3),
  row("opencode:tokens", "weekly", 134868, 999999999, 0), row("opencode:requests", "1m", 2, 999999, 0),
];
const TH = { enabled: true, warn_pct: 60, danger_pct: 85 };
const agentsOf = (m) => m.groups.map((g) => g.agent).sort();
const view = (o) => ({ ...DEFAULT_VIEW, open: [], ...o });

test("normalize drops accents and case", () => {
  assert.equal(normalize("Diária ÇÃO"), "diaria cao");
});

test("edit distance and typo tolerance (4+ letters, one error)", () => {
  assert.equal(editDistance("claude", "claued", 2) <= 2, true);
  assert.equal(editDistance("gemini", "gemni", 1), 1);
  assert.equal(tokenMatchesTerm("gemni", "gemini"), true);
  assert.equal(tokenMatchesTerm("geni", "gemini"), true);   // substring-ish: one deletion of the start
  assert.equal(tokenMatchesTerm("xyzw", "gemini"), false);
  assert.equal(tokenMatchesTerm("gmn", "gemini"), false);   // under 4 letters: no typo tolerance
  assert.equal(tokenMatchesTerm("ok", "tokens"), false);    // short tokens match word starts only
  assert.equal(tokenMatchesTerm("ok", "ok"), true);
});

test("search by agent name and aliases", () => {
  const m = (q) => agentsOf(boardModel(ROWS, view({ q }), TH));
  assert.deepEqual(m("agy"), ["agy"]);
  assert.deepEqual(m("antigravity"), ["agy"]);
  assert.deepEqual(m("Google Antigravity"), ["agy"]);
  assert.deepEqual(m("anthropic"), ["claude"]);
  assert.deepEqual(m("claude"), ["claude"]);
  for (const a of ["openai", "chatgpt", "gpt", "codex"]) assert.deepEqual(m(a), ["codex"], a);
  assert.ok(m("gemini").includes("gemini"));
  assert.deepEqual(m("google").sort(), ["agy", "gemini"]);
  assert.deepEqual(m("antigravty"), ["agy"]); // one typo
  assert.deepEqual(m("claued"), ["claude"]);
  assert.deepEqual(m("nada-disso"), []);
  assert.equal(Object.keys(AGENT_ALIASES).length >= 5, true);
});

test("search by window, metric and state words, narrowing the items", () => {
  const m = boardModel(ROWS, view({ q: "mensal" }), TH);
  assert.deepEqual(agentsOf(m), ["codex"]);
  assert.equal(m.itemsShown, 2);
  const diaria = boardModel(ROWS, view({ q: "diária" }), TH);
  assert.deepEqual(agentsOf(diaria), ["gemini"]);
  assert.deepEqual(agentsOf(boardModel(ROWS, view({ q: "week" }), TH)), ["agy", "claude", "opencode"]);
  const one = boardModel(ROWS, view({ q: "claude semanal tokens" }), TH);
  assert.equal(one.itemsShown, 1);
  assert.equal(boardModel(ROWS, view({ q: "minuto" }), TH).itemsShown, 3);
});

test("search by state: alerta, perigo and ok follow the user's thresholds", () => {
  const hot = [...ROWS, row("claude:tokens", "daily", 90, 100, 90)];
  assert.deepEqual(agentsOf(boardModel(hot, view({ q: "perigo" }), TH)), ["claude"]);
  assert.deepEqual(agentsOf(boardModel(hot, view({ q: "alerta" }), TH)), []);
  assert.deepEqual(agentsOf(boardModel(hot, view({ q: "alerta" }), { ...TH, warn_pct: 25 })), ["codex", "gemini"]);
  assert.ok(boardModel(hot, view({ q: "ok" }), TH).itemsShown > 0);
  assert.equal(boardModel(ROWS, view({ q: "perigo" }), null).itemsShown, 0); // no thresholds: no state
});

test("agent filter and counts N of M", () => {
  const m = boardModel(ROWS, view({ agent: "claude" }), TH);
  assert.deepEqual(agentsOf(m), ["claude"]);
  assert.equal(m.agentsTotal, 1);
  const all = boardModel(ROWS, view({}), TH);
  assert.equal(all.agentsTotal, 5); assert.equal(all.agentsShown, 5); assert.equal(all.filtering, false);
  const f = boardModel(ROWS, view({ q: "agy" }), TH);
  assert.equal(f.agentsShown, 1); assert.equal(f.agentsTotal, 5); assert.equal(f.filtering, true);
});

test("REGRESSION: the board reads the view on every call, so a filter change needs no new fetch, and the saved view survives a 'refresh'", () => {
  const store = new Map();
  const st = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, v) };
  let v = loadView(st);
  assert.equal(boardModel(ROWS, v, TH).agentsShown, 5);
  v = { ...v, q: "agy", sort: "nome", open: ["agy"] }; saveView(st, v);
  assert.deepEqual(agentsOf(boardModel(ROWS, v, TH)), ["agy"]);   // same rows (same fingerprint), different result
  const again = loadView(st);                                      // what the next 5 s refresh sees
  assert.deepEqual(again, v);
  assert.deepEqual(agentsOf(boardModel(ROWS, again, TH)), ["agy"]);
  assert.deepEqual(loadView({ getItem: () => "{broken" }), DEFAULT_VIEW);
  assert.deepEqual(loadView({ getItem: () => { throw new Error("x"); } }), DEFAULT_VIEW);
});

test("classify uses the user's thresholds, never fixed numbers", () => {
  const q = row("a:tokens", "daily", 1, 100, 55);
  assert.equal(classify(q, { enabled: true, warn_pct: 50, danger_pct: 85 }), "warn");
  assert.equal(classify(q, { enabled: true, warn_pct: 60, danger_pct: 85 }), "ok");
  assert.equal(classify({ ...q, pct: 86 }, TH), "fail");
  assert.equal(classify({ ...q, pct: 85 }, TH), "warn");
  assert.equal(classify(q, null), null);
  assert.equal(classify(q, { ...TH, enabled: false }), null);
  assert.equal(classify(q, TH, true), null); // stale collector: no verdict
  assert.equal(classify(row("a:t", "weekly", 5, 999999999, 0), TH), null);
});

test("top meters: highest use, tie by daily > weekly > monthly, rate windows only in alert/danger, no ceiling excluded", () => {
  const g = groupQuotas([
    row("x:tokens", "monthly", 1, 10, 40), row("x:requests", "weekly", 1, 10, 40), row("x:tokens", "daily", 1, 10, 40), row("x:requests", "daily", 1, 10, 5),
    row("x:requests", "1m", 1, 10, 30), row("x:tokens", "30m", 1, 10, 70), row("x:tokens", "weekly", 5, 999999999, 0),
  ], {})[0];
  const top = topMeters(g, TH);
  assert.equal(top.length, 3);
  assert.deepEqual(top.map((q) => `${q.window}:${q.metric}`), ["30m:tokens", "daily:tokens", "weekly:requests"]); // 30m is 70% = alert
  const rest = restRows(g, top);
  assert.equal(rest.length, 4);
  assert.ok(!rest.includes(top[0]));
  const calm = topMeters(g, { ...TH, warn_pct: 80 });
  assert.deepEqual(calm.map((q) => q.window), ["daily", "weekly", "monthly"]);
});

test("formatting: compact line and no ceiling", () => {
  assert.deepEqual(compactLine(row("a:tokens", "monthly", 1200, 10000, 12)), { window: "mensal", pct: "12%", amount: "1,2 mil/10 mil" });
  assert.equal(compactLine(row("a:tokens", "weekly", 134868, 999999999, 0)).pct, "sem limite");
  assert.equal(noCeiling(row("a:r", "1m", 2, 999999, 0)), true);
  assert.equal(noCeiling(row("a:r", "1m", 2, 10, 20)), false);
});

test("shared collection time: one for the header when all rows share it", () => {
  const same = groupQuotas(ROWS, {}).find((g) => g.agent === "agy");
  assert.equal(sharedTs(same), TS);
  const mixed = groupQuotas([row("z:a", "daily", 1, 10, 1, TS), row("z:b", "daily", 1, 10, 1, "2026-12-04T22:30:00Z")], {})[0];
  assert.equal(sharedTs(mixed), null);
});

test("default order is by severity, then highest use", () => {
  const hot = [...ROWS, row("agy:tokens", "daily", 90, 100, 90)];
  const groups = groupQuotas(hot, { sort: "nome" });
  assert.equal(sortGroups(groups, "gravidade", TH)[0].agent, "agy");
  assert.equal(sortGroups(groups, "gravidade", TH)[1].agent, "codex"); // 36% highest among the rest
  assert.equal(sortGroups(groups, "nome", TH)[0].agent, "agy");
});

test("highlight splits text into plain and hit parts, accent-insensitive", () => {
  assert.deepEqual(highlightParts("Google Antigravity", "gravity"), [{ text: "Google Anti", hit: false }, { text: "gravity", hit: true }]);
  assert.deepEqual(highlightParts("diária", "diaria"), [{ text: "diária", hit: true }]);
  assert.deepEqual(highlightParts("claude", ""), [{ text: "claude", hit: false }]);
  assert.deepEqual(highlightParts("claude", "x"), [{ text: "claude", hit: false }]);
});

test("opencode free_hits: never a top meter, classify 0 -> null and 2 -> warn, no fixed threshold", () => {
  const g = groupQuotas([
    row("opencode:free_hits", "daily", 2, 999999999, 0), row("opencode:requests", "daily", 25, 999999999, 0),
    row("opencode:requests", "1m", 2, 999999, 0), row("x:tokens", "daily", 1, 10, 30),
  ], {})[0];
  assert.deepEqual(topMeters(g, TH).map((q) => q.metric), ["tokens"]);
  assert.equal(topMeters({ ...g, cotas: [row("opencode:free_hits", "daily", 90, 100, 90)], limites: [] }, TH).length, 0);
  assert.equal(classify(row("opencode:free_hits", "daily", 0, 999999999, 0), TH), null);
  assert.equal(classify(row("opencode:free_hits", "daily", 2, 999999999, 0), TH), "warn");
  assert.equal(classify(row("opencode:free_hits", "daily", 2, 999999999, 0), null), "warn");
  assert.equal(classify(row("opencode:free_hits", "daily", 2, 999999999, 0), TH, true), null);
  assert.equal(METRIC_WORD.free_hits, "Limite grátis atingido");
});

test("opencode card is found by 'gratis' and 'zen' (aliases) and by 'free limit' on the free_hits row", () => {
  const names = (q) => agentsOf(boardModel([...ROWS, row("opencode:free_hits", "daily", 2, 999999999, 0)], view({ q }), TH));
  assert.deepEqual(names("gratis"), ["opencode"]);
  assert.deepEqual(names("zen"), ["opencode"]);
  assert.deepEqual(names("limite"), ["opencode"]);
});

test("grok plan shows the percent, not the hundredths stored as used/lim", () => {
  const stored = row("grok:plan", "monthly", 5286, 10000, 52.86);
  const g = groupQuotas([stored], {})[0];
  const line = compactLine(g.cotas[0]);
  assert.equal(METRIC_WORD.plan, "Plano");
  assert.equal(rowLabel(g.cotas[0]), "Plano · mensal");
  assert.equal(line.amount, "52,9%");
  assert.equal(line.amount.includes("mil"), false);
  assert.deepEqual(topMeters(g, TH).map((q) => q.provider), ["grok:plan"]);
});

test("Codex account limits show remaining allowance, with no fabricated token count", async () => {
  const { codexAllowance } = await import("../lib/quota-view.js");
  assert.match(codexAllowance({ used_pct: 70 }), /30% disponível/);
});

test("AGY gemini and 3p map friendly labels, 5h window and percent without used/10000", () => {
  const rows = [
    row("agy:3p", "5h", 10000, 10000, 100),
    row("agy:3p", "weekly", 5000, 10000, 50),
    row("agy:gemini", "5h", 4296, 10000, 42.96),
    row("agy:gemini", "weekly", 4549, 10000, 45.49),
  ];
  const g = groupQuotas(rows, {})[0];
  assert.equal(METRIC_WORD.gemini, "Gemini");
  assert.equal(METRIC_WORD["3p"], "Claude/GPT");
  const g5h = g.cotas.find((q) => q.metric === "gemini" && q.window === "5h");
  const p5h = g.cotas.find((q) => q.metric === "3p" && q.window === "5h");
  assert.equal(rowLabel(g5h), "Gemini · 5 horas");
  assert.equal(rowLabel(p5h), "Claude/GPT · 5 horas");
  assert.deepEqual(compactLine(g5h), { window: "5 h", pct: "43%", amount: "43%" });
  assert.deepEqual(compactLine(p5h), { window: "5 h", pct: "100%", amount: "100%" });
  assert.deepEqual(topMeters(g, TH).map((q) => `${q.provider}:${q.window}`), [
    "agy:3p:5h",
    "agy:3p:weekly",
    "agy:gemini:weekly",
  ]);
  const found5h = boardModel(rows, view({ q: "5 horas" }), TH);
  assert.equal(found5h.itemsShown, 2);
});

test("Claude official slots are only the 5h session and the weekly all-models window", () => {
  const rows = [
    row("claude:plan", "5h", 5100, 10000, 51),
    row("claude:plan", "weekly", 8400, 10000, 84),
    row("claude:fable", "weekly", 1000, 10000, 10),
    row("claude:tokens", "weekly", 3046965, 500000, 609.4),
  ];
  const account = accountQuotas("claude", rows);
  assert.deepEqual(account.main.map((slot) => slot.label), ["Sessão · 5 horas", "Todos os modelos · Semanal"]);
  assert.equal(account.main.length, 2);
  assert.equal(account.columns, 2);
  assert.equal(account.main[0].row.pct, 51);
  assert.equal(account.main[1].row.pct, 84);
});

test("official usage line shows used and available percents from the same reading", () => {
  assert.equal(officialUsageLine({ pct: 51 }), "51% utilizado · 49% disponível");
  assert.equal(officialUsageLine({ pct: 84.5 }), "84,5% utilizado · 15,5% disponível");
  assert.equal(officialUsageLine({ pct: 0 }), "0% utilizado · 100% disponível");
  assert.equal(officialUsageLine({}), "sem medição");
});

test("codex plan slots read official windows, keep a stale reading, and never turn missing into zero", () => {
  const now = Date.parse("2026-12-23T22:30:00Z");
  const slots = codexPlanSlots({
    interval_minutes: 10,
    attempted_at: "2026-12-23T22:29:00Z",
    windows: [
      { window: "5h", state: "ok", used_pct: 1, resets_at: "2026-12-23T23:20:23Z", sampled_at: "2026-12-23T22:00:00Z" },
      { window: "weekly", state: "stale", used_pct: 60, resets_at: "2026-12-28T15:52:43Z", sampled_at: "2026-12-23T21:00:00Z" },
    ],
  }, now);
  assert.deepEqual(slots.map((s) => s.label), ["5 horas", "Semanal"]);
  assert.equal(slots[0].pct, 1);
  assert.equal(officialUsageLine({ pct: slots[0].pct }), "1% utilizado · 99% disponível");
  assert.equal(slots[0].notice, null);
  assert.equal(slots[1].pct, 60);
  assert.equal(officialUsageLine({ pct: slots[1].pct }), "60% utilizado · 40% disponível");
  assert.match(slots[1].notice, /desatualizada/);
  const missing = codexPlanSlots({ windows: [{ window: "5h", state: "missing" }, { window: "weekly", state: "failed" }] }, now);
  assert.equal(missing[0].pct, null);
  assert.equal(officialUsageLine({ pct: missing[0].pct }), "sem medição");
  assert.equal(missing[1].pct, null);
  assert.match(missing[1].notice, /falhou|sem medição/);
  const old = codexPlanSlots({
    windows: [{ window: "5h", state: "ok", used_pct: 9, resets_at: "2026-12-23T23:20:23Z", sampled_at: "2026-12-23T22:00:00Z" }],
  }, now);
  assert.equal(old[0].pct, 9);
});

test("renewal line uses local clock, independent windows and a countdown", () => {
  const now = Date.parse("2026-12-22T19:25:00Z");
  const sameDay = new Date(now + (2 * 3600 + 15 * 60) * 1000);
  const p = (n) => String(n).padStart(2, "0");
  const sameClock = `${p(sameDay.getHours())}h${p(sameDay.getMinutes())}`;
  assert.equal(renewalLine(sameDay.toISOString(), now), `Renova: ${sameClock} · faltam 2h15`);
  const nextDay = new Date(now);
  nextDay.setDate(nextDay.getDate() + 1);
  nextDay.setHours(1, 0, 0, 0);
  const nextClock = `${p(nextDay.getDate())}/${p(nextDay.getMonth() + 1)} às 01h00`;
  const remainMs = nextDay.getTime() - now;
  const remainH = Math.floor(remainMs / 3600000);
  const remainM = Math.floor((remainMs % 3600000) / 60000);
  const remain = remainH ? `${remainH}h${p(remainM)}` : `${remainM} min`;
  assert.equal(renewalLine(nextDay.toISOString(), now), `Renova: ${nextClock} · faltam ${remain}`);
  assert.equal(renewalLine(null, now), "Renova: sem horário");
  assert.equal(renewalLine("2026-12-22T18:00:00Z", Date.parse("2026-12-22T19:25:00Z")), "Renova: horário vencido");
});
