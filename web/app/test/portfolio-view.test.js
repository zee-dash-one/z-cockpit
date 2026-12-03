import { test } from "node:test";
import assert from "node:assert/strict";
import { sortActive, sortParking, projectTerms, listCounters, summaryCounters, lastCommitAt } from "../lib/portfolio-view.js";
import { matchItem } from "../lib/smart-search.js";

const P = [
  { slug: "b", name: "Beta", is_active: true, rag: "green", stage: "mvp" },
  { slug: "a", name: "Alfa", is_active: true, rag: "green", stage: "beta" },
  { slug: "c", name: "Cabo", is_active: true, rag: "red", stage: "producao" },
  { slug: "d", name: "Dado", is_active: false, rag: "unknown", stage: "ideia" },
  { slug: "e", name: "Eco", is_active: false, rag: "yellow", stage: "ideia" },
];

test("sortActive: worst health first, then name; only active; no mutation", () => {
  const copy = JSON.stringify(P);
  assert.deepEqual(sortActive(P).map((p) => p.slug), ["c", "a", "b"]);
  assert.deepEqual(sortParking(P).map((p) => p.slug), ["e", "d"]);
  assert.equal(JSON.stringify(P), copy);
});

test("listCounters: active limit (9), parking, alerts, no data", () => {
  assert.deepEqual(listCounters(P), { active: 3, overLimit: false, parking: 2, withAlert: 2, noData: 1 });
  const nineActive = Array.from({ length: 9 }, (_, i) => ({ slug: `p${i}`, is_active: true, rag: "green" }));
  assert.equal(listCounters(nineActive).overLimit, false);
  assert.equal(listCounters([...nineActive, { slug: "p9", is_active: true, rag: "green" }]).overLimit, true);
  assert.deepEqual(listCounters([]), { active: 0, overLimit: false, parking: 0, withAlert: 0, noData: 0 });
  assert.equal(listCounters([{ slug: "x", is_active: false }]).noData, 1);
});

test("projectTerms: name, slug, stage, health word and state aliases", () => {
  const hit = (p, q) => matchItem(p, q, projectTerms);
  assert.ok(hit(P[2], "cabo"));
  assert.ok(hit(P[2], "producao"));
  assert.ok(hit(P[2], "perigo"));
  assert.ok(hit(P[2], "critico"));
  assert.ok(hit(P[4], "alerta"));
  assert.ok(hit(P[3], "sem dado"));
  assert.ok(hit(P[0], "em dia"));
  assert.ok(!hit(P[0], "perigo"));
});

test("summaryCounters: open tasks, proposals, databases with a problem; null when not loaded", () => {
  const tasks = [{ status: "proposta" }, { status: "aberta" }, { status: "em_andamento" }, { status: "feita" }];
  const databases = [{ level: "green" }, { level: "yellow" }, { level: "unknown" }, {}];
  assert.deepEqual(summaryCounters({ tasks, databases }), { openTasks: 3, proposals: 1, dbProblems: 2 });
  assert.deepEqual(summaryCounters({}), { openTasks: null, proposals: null, dbProblems: null });
});

test("lastCommitAt reads the momentum commit signal", () => {
  assert.equal(lastCommitAt({ rag_detail: { momentum: { signals: { commit: { value: { last_commit_at: "2026-12-01T10:00:00Z" } } } } } }), "2026-12-01T10:00:00Z");
  assert.equal(lastCommitAt({}), null);
});
