import { installFakeDom } from "./fake-dom.js";
installFakeDom();
import { test } from "node:test";
import assert from "node:assert/strict";
const { toOrbit, infraBars, axisCounts, axisGroup } = await import("../lib/orbit-map.js");

const sig = (level) => ({ level, value: null, reason: "" });
const project = (over = {}) => ({
  slug: "z-cockpit", name: "z-cockpit", stage: "ideia", is_active: true, rag: "red", next_action: null,
  updated_at: "2026-12-01 23:23:32",
  rag_detail: {
    operation: { level: "green", signals: { backup: sig("green"), quota: sig("green"), "db.health": sig("unknown") } },
    momentum: { level: "red", signals: { commit: sig("green"), next_action: sig("red") } },
  },
  ...over,
});
const host = { state: "ok", stale: false, cpu_percent: 41, mem_percent: 58.3, disks: { system: { percent: 70.7 }, data: { percent: 17.9 } } };

test("axisCounts ignores unknown signals", () => {
  assert.deepEqual(axisCounts(project().rag_detail.operation), { good: 2, known: 2 });
  assert.deepEqual(axisCounts({ signals: { a: sig("unknown") } }), { good: 0, known: 0 });
  assert.deepEqual(axisCounts(null), { good: 0, known: 0 });
  assert.equal(axisGroup("Operação", { signals: {} }), null);
});

test("active projects feed the list, with real groups and no progress", () => {
  const o = toOrbit({ today: { active: [project()] }, projects: [project()], infra: { host } });
  assert.equal(o.items.length, 1);
  const it = o.items[0];
  assert.equal(it.id, "z-cockpit");
  assert.equal(it.active, true);
  assert.equal("progress" in it, false);
  assert.deepEqual(it.groups, [{ label: "Operação", unit: "x/y", value: 2, max: 2 }, { label: "Momentum", unit: "x/y", value: 1, max: 2 }]);
  assert.equal(it.summary, "op 2/2 | mom 1/2");
  assert.deepEqual(it.status, { label: "Estágio", value: "Ideia", state: "fail" });
  assert.equal(it.action.label, "definir próxima ação");
  assert.equal(it.action.href, "#/portfolio/z-cockpit");
  assert.equal(o.selected, "z-cockpit");
});

test("next action text is used when it exists and stays a plain string", () => {
  const o = toOrbit({ today: { active: [project({ next_action: "<b>x</b>" })] }, projects: [] });
  assert.equal(o.items[0].action.label, "<b>x</b>");
});

test("inactive projects use the last commit, then updated_at; archived are left out", () => {
  const withCommit = project({ slug: "a", name: "a", is_active: false, rag_detail: { momentum: { signals: { commit: { level: "green", value: { last_commit_at: "2026-11-01T10:00:00Z" } } } } } });
  const noCommit = project({ slug: "b", name: "b", is_active: false, rag_detail: {} });
  const archived = project({ slug: "c", is_active: false, stage: "arquivado" });
  const o = toOrbit({ today: { active: [] }, projects: [withCommit, noCommit, archived] });
  const byId = Object.fromEntries(o.items.map((i) => [i.id, i]));
  assert.equal(byId.a.updated, "2026-11-01T10:00:00.000Z");
  assert.equal(byId.b.updated, "2026-12-01T23:23:32.000Z");
  assert.equal(byId.c, undefined);
  assert.equal(byId.a.active, false);
  assert.equal(o.selected, undefined);
});

test("the current selection is kept when still active, else the first active", () => {
  const a = project({ slug: "a" }), b = project({ slug: "b" });
  assert.equal(toOrbit({ today: { active: [a, b] }, projects: [], selected: "b" }).selected, "b");
  assert.equal(toOrbit({ today: { active: [a, b] }, projects: [], selected: "gone" }).selected, "a");
});

test("infra rings come from real host fields only", () => {
  assert.deepEqual(infraBars({ host }).map((b) => [b.id, b.value]), [["cpu", 41], ["mem", 58.3], ["disk-system", 70.7], ["disk-data", 17.9]]);
  assert.deepEqual(infraBars({ host: { ...host, cpu_percent: null } }).map((b) => b.id), ["mem", "disk-system", "disk-data"]);
  assert.deepEqual(infraBars({ host: { ...host, stale: true } }), []);
  assert.deepEqual(infraBars({ host: { state: "sem dado" } }), []);
  assert.deepEqual(infraBars(null), []);
  const o = toOrbit({ today: { active: [project()] }, projects: [], infra: { host: { state: "indisponível" } } });
  assert.equal("infra" in o, false);
});

test("falls back to the active projects of the list when today is missing", () => {
  const o = toOrbit({ projects: [project(), project({ slug: "x", name: "x", is_active: false })] });
  assert.equal(o.items.filter((i) => i.active).length, 1);
  assert.deepEqual(toOrbit({}).items, []);
});

test("control characters and ANSI from the API never reach the orbit text", () => {
  const o = toOrbit({ today: { active: [project({ name: "a\u001b[31mb\u0000c", next_action: "x\u0000y" })] }, projects: [] });
  assert.equal(o.items[0].name, "abc");
  assert.equal(o.items[0].action.label, "xy");
});
