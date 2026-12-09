import { test } from "node:test";
import assert from "node:assert/strict";
import "./registry-fixture.js"; // the registry says the 9router accounts are the MALICE's
import { activeRuns, activeCount, limitOf, tone, taskRef, workingList } from "../lib/active-agents.js";

const J = (id, state, extra = {}) => ({ id, kind: "run_agent", state, summary: `Tarefa proj#${id} → claude`, payload: { agent: "claude" }, project: "proj", ...extra });
const NOW = Date.parse("2026-12-09T12:00:00Z");

test("only agent runs that are not finished appear, running first", () => {
  const runs = activeRuns([J(1, "done"), J(2, "approved"), J(3, "running"), { id: 4, kind: "deploy", state: "running" }, J(5, "failed")], NOW);
  assert.deepEqual(runs.map((r) => [r.id, r.group]), [[3, "running"], [2, "queued"]]);
});

test("waiting for approval or for a date is listed but not counted as active", () => {
  const runs = activeRuns([J(1, "requested"), J(2, "approved", { not_before: "2026-12-10T08:00:00Z" }), J(3, "running")], NOW);
  assert.deepEqual(runs.map((r) => r.group), ["running", "waiting", "waiting"]);
  assert.equal(activeCount(runs), 1);
});

test("task reference comes from the summary", () => {
  assert.equal(taskRef({ summary: "Tarefa reserva-em-dia-bots#17 → malice" }), "reserva-em-dia-bots#17");
  assert.equal(taskRef({ summary: "Outra coisa" }), "Outra coisa");
});

test("limit: the fullest measured ceiling; no ceiling or no row gives null", () => {
  const rows = [{ provider: "claude:requests", window: "weekly", used: 26, lim: 1000 }, { provider: "claude:tokens", window: "weekly", used: 250000, lim: 500000 },
    { provider: "opencode:tokens", window: "daily", used: 5, lim: 999999999 }];
  assert.equal(Math.round(limitOf("claude", rows).pct), 50);
  assert.equal(limitOf("claude", rows).metric, "tokens");
  assert.equal(limitOf("opencode", rows), null);
  assert.equal(limitOf("malice", rows), null);
  assert.equal(limitOf("claude", [{ provider: "claude:tokens", window: "weekly", used: 900, lim: 500 }]).pct, 100);
});

test("tone follows the user's thresholds, default bands otherwise", () => {
  assert.equal(tone(50, { warn_pct: 40, danger_pct: 60, enabled: true }), "warn");
  assert.equal(tone(95, null), "fail");
  assert.equal(tone(10, null), "ok");
});

import { recentRuns } from "../lib/active-agents.js";
import { installFakeDom } from "./fake-dom.js";
import { reportLine, reportView } from "../lib/run-report-ui.js";
import { progress, needsAttention } from "../lib/job-progress.js";

test("recentRuns: finished agent runs of the last 24 h, newest first", () => {
  const ended = (id, state, at) => J(id, state, { ended_at: at, report: { structured: true } });
  const r = recentRuns([ended(1, "done", "2026-12-09T11:00:00Z"), ended(2, "failed", "2026-12-09T10:00:00Z"), ended(3, "done", "2026-12-07T10:00:00Z"), J(4, "running")], NOW);
  assert.deepEqual(r.map((x) => x.id), [2, 1]);
});

test("report line and attention flag", () => {
  assert.equal(reportLine({ structured: true, feito: ["a", "b"], nao_feito: ["c"], precisa: [] }), "2 feitos · 1 não feito");
  assert.equal(reportLine({ structured: false }), "Sem relatório no formato pedido");
  assert.equal(reportLine({ structured: false, timed_out: true, limit_min: 15 }), "Tempo esgotado (15 min)");
  installFakeDom();
  const dom = reportView({ structured: false, timed_out: true, limit_min: 60, text: "" });
  const textOf = (n) => (!n ? "" : n.nodeType === 3 ? n.data : (n.childNodes || []).map(textOf).join(""));
  const report = { structured: true, precisa: ["Publicar versão"], attention: true };
  const history = textOf(reportView(report, { taskStatus: "feita" }));
  assert.match(history, /Tarefa concluída/);
  assert.match(history, /Publicar versão/);
  assert.doesNotMatch(history, /Precisa de você/);
  assert.match(reportLine(report, "feita"), /histórico/);
  assert.match(reportLine(report, "aberta"), /precisa de você/);
  assert.match(textOf(dom), /limite de tempo.*60 min/);
  assert.doesNotMatch(textOf(dom), /não usou o formato pedido/);
  assert.match(textOf(dom), /nenhuma saída enviada antes do corte de tempo/);
  assert.equal(needsAttention({ structured: true, nao_feito: ["x"] }), true);
  assert.equal(needsAttention({ structured: true, feito: ["x"], nao_feito: [], precisa: [] }), false);
  assert.equal(needsAttention({ structured: true, attention: true }), true);
});

test("progress: a finished run with leftovers says so and offers the report", () => {
  const p = progress({ job: J(7, "done", { report: { structured: true, attention: true, nao_feito: ["x"] } }) });
  assert.equal(p.title, "Execução encerrada");
  assert.equal(p.tone, "warn");
  assert.deepEqual(p.actions, ["report"]);
  const clean = progress({ job: J(7, "done", { report: { structured: true, attention: false } }) });
  assert.equal(clean.title, "Execução encerrada");
  assert.deepEqual(clean.actions, ["report"]);
  assert.deepEqual(progress({ job: J(7, "done") }).actions, []);
});

test("limitOf: the MALICE limit is the fullest of its 9router accounts, measured and not invented", () => {
  const rows = [{ provider: "openrouter-hz:requests", window: "daily", used: 40, lim: 1000 }, { provider: "openrouter-zc:requests", window: "daily", used: 115, lim: 1000 }];
  const m = limitOf("malice", rows);
  assert.equal(Math.round(m.pct * 10), 115);
  assert.equal(m.metric, "zc · requests");
  assert.equal(limitOf("malice", []), null, "no row, no number");
});

test("workingList: working and queued runs with their limit; runs waiting for you stay out", () => {
  const jobs = [J(1, "running", { payload: { agent: "malice" }, started_at: "2026-12-09T11:55:00Z" }), J(2, "requested"), J(3, "approved")];
  const rows = [{ provider: "openrouter-zc:requests", window: "daily", used: 100, lim: 1000 }];
  const w = workingList(jobs, rows, NOW);
  assert.deepEqual(w.map((x) => [x.agent, x.group]), [["malice", "running"], ["claude", "queued"]]);
  assert.equal(Math.round(w[0].limit.pct), 10);
  assert.equal(w[1].limit, null);
});
