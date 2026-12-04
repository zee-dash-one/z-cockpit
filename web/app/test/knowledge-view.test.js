import { test } from "node:test";
import assert from "node:assert/strict";
import { groupByProject, searchGroups, pageDocs, indexStats, loadOpen, saveOpen, NO_PROJECT } from "../lib/knowledge-view.js";

const NOW = Date.parse("2026-12-04T12:00:00Z");
const D = [
  { title: "Alfa um", project: "a", kind: "doc", mtime: "2026-11-01T00:00:00Z" },
  { title: "Beta ADR", project: "b", kind: "adr", mtime: "2026-12-03T00:00:00Z" },
  { title: "Alfa dois", project: "a", kind: "runbook", mtime: "2026-11-20T00:00:00Z" },
  { title: "Solto", kind: "doc", mtime: "2026-12-01T00:00:00Z" },
];

test("groupByProject: sorted by recent activity, docs newest first", () => {
  const g = groupByProject(D);
  assert.deepEqual(g.map((x) => x.project), ["b", NO_PROJECT, "a"]);
  assert.deepEqual(g[2].docs.map((d) => d.title), ["Alfa dois", "Alfa um"]);
  assert.equal(g[0].latest, Date.parse("2026-12-03T00:00:00Z"));
});

test("searchGroups keeps only groups with hits and counts N de M", () => {
  const r = searchGroups(D, "alfa");
  assert.equal(r.shown, 2); assert.equal(r.total, 4);
  assert.deepEqual(r.groups.map((x) => x.project), ["a"]);
  assert.equal(searchGroups(D, "").groups.length, 3);
  assert.equal(searchGroups(D, "adr").groups[0].project, "b");
});

test("pageDocs pages by 20", () => {
  const l = Array.from({ length: 45 }, (_, i) => i);
  assert.deepEqual([pageDocs(l, 1).items.length, pageDocs(l, 1).remaining], [20, 25]);
  assert.deepEqual([pageDocs(l, 3).items.length, pageDocs(l, 3).remaining], [45, 0]);
});

test("indexStats", () => {
  assert.deepEqual(indexStats(D, 2, NOW), { docs: 4, projects: 2, recent: 2, incidents: 2 });
});

test("open state roundtrip and broken storage", () => {
  const m = new Map(); const s = { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v) };
  saveOpen(s, new Set(["a"]));
  assert.deepEqual([...loadOpen(s)], ["a"]);
  assert.equal(loadOpen(null).size, 0);
});

test("group age comes from the real mtime string of the newest doc", async () => {
  const { agoText } = await import("../lib/format.js");
  const g = groupByProject([{ project: "x", kind: "doc", title: "t", path: "a.md", mtime: "2026-11-11T02:49:30Z", size: 9, seen_at: "2026-12-04T23:22:16Z" }])[0];
  assert.equal(g.latestAt, "2026-11-11T02:49:30Z");
  assert.notEqual(agoText(g.latestAt), "sem dado");
});
