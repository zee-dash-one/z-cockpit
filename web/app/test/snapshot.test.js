import { test } from "node:test";
import assert from "node:assert/strict";
import {
  readSnapshot, snapshotAgeS, snapshotAgeText, loadSnapshot, fillTodayFromSnapshot, SNAPSHOT_URL,
} from "../lib/snapshot.js";

const NOW = Date.parse("2026-12-11T12:00:00Z");
const snap = { sampled_at: "2026-12-11T11:48:00Z", today: { sampled_at: "2026-12-11T11:48:00Z", active: [{ slug: "z-cockpit" }] } };

test("readSnapshot keeps the contract and falls back to today.sampled_at", () => {
  assert.deepEqual(readSnapshot(snap), snap);
  const noTop = { today: { sampled_at: "2026-12-11T11:48:00Z", active: [] } };
  assert.equal(readSnapshot(noTop).sampled_at, "2026-12-11T11:48:00Z");
  assert.throws(() => readSnapshot(null), /snapshot inválido/);
  assert.throws(() => readSnapshot({ sampled_at: "x" }), /snapshot inválido/);
});

test("snapshotAgeS and snapshotAgeText show the real age, never a fresh-looking number", () => {
  assert.equal(snapshotAgeS(snap, NOW), 12 * 60);
  assert.equal(snapshotAgeText(snap, NOW), "há 12 min");
  assert.equal(snapshotAgeS({ sampled_at: "lixo" }, NOW), null);
  assert.equal(snapshotAgeText({}, NOW), "horário ilegível");
  assert.equal(snapshotAgeText({ sampled_at: "2026-12-11T12:10:00Z" }, NOW), "há 0 s"); // clock ahead: clamped
});

test("loadSnapshot fetches same-origin and rejects an error page", async () => {
  const calls = [];
  const ok = async (url, opts) => { calls.push([url, opts]); return { ok: true, json: async () => snap }; };
  assert.deepEqual(await loadSnapshot(ok), snap);
  assert.equal(calls[0][0], SNAPSHOT_URL);
  assert.equal(calls[0][1].cache, "no-store");

  const down = async () => ({ ok: false, status: 404, json: async () => null });
  await assert.rejects(() => loadSnapshot(down), /snapshot indisponível \(404\)/);
});

test("fillTodayFromSnapshot only fills a failed today block", async () => {
  const failed = { today: { ok: false, data: null, error: new Error("api fora") }, projects: { ok: false, data: null, error: new Error("api fora") } };
  const snapped = await fillTodayFromSnapshot(failed, async () => snap);
  assert.equal(snapped.today.ok, true);
  assert.deepEqual(snapped.today.data, snap.today);
  assert.equal(snapped.snapshot.ok, true);
  assert.equal(snapped.projects.ok, false); // the rest stays as it came

  const healthy = { today: { ok: true, data: { active: [] }, error: null } };
  assert.equal(await fillTodayFromSnapshot(healthy, async () => { throw new Error("must not load"); }), healthy);

  const noSnap = await fillTodayFromSnapshot(failed, async () => { throw new Error("404"); });
  assert.equal(noSnap.today.ok, false);
  assert.equal(noSnap.snapshot, undefined);
});
