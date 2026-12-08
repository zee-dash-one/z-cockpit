import test from "node:test";
import assert from "node:assert/strict";
import { followSave, refreshKnowledge } from "../lib/kn-saved.js";

function rig(states) {
  const queue = [], log = [];
  const timers = { set: (fn) => { queue.push(fn); return queue.length; }, clear: () => {} };
  const get = async () => states.length > 1 ? states.shift() : states[0];
  const ui = { notify: (...a) => log.push(["notify", a[0], a[1]]), closeEditor: (id) => log.push(["close", id]), refresh: () => log.push(["refresh"]), leave: () => log.push(["leave"]) };
  const flush = async () => { for (let i = 0; i < 80 && queue.length; i++) await queue.shift()(); };
  return { timers, get, ui, log, flush };
}
const CHANGE = { id: 7, ops: [{ op: "update", path: ".docs/a.md" }] };

test("once written, the editor closes and the screen is read again, even after a long wait", async () => {
  const r = rig([...Array(20).fill({ id: 7, state: "approved" }), { id: 7, state: "applied", ops: CHANGE.ops }]);
  await followSave({ get: r.get, change: CHANGE, timers: r.timers, ui: r.ui });
  await r.flush();
  assert.deepEqual(r.log, [["close", 7], ["refresh"], ["notify", "ok", "Documento atualizado"]]);
});

test("a deleted document goes back to the list", async () => {
  const del = [{ op: "delete", path: ".docs/a.md" }, { op: "update", path: ".docs/pai.md", auto: true }];
  const r = rig([{ id: 7, state: "applied", ops: del }]);
  await followSave({ get: r.get, change: { id: 7, ops: del }, timers: r.timers, ui: r.ui });
  await r.flush();
  assert.deepEqual(r.log.map((x) => x[0]), ["close", "leave", "notify"]);
});

test("a failed write says so and keeps the editor", async () => {
  const r = rig([{ id: 7, state: "failed" }]);
  await followSave({ get: r.get, change: CHANGE, timers: r.timers, ui: r.ui });
  await r.flush();
  assert.deepEqual(r.log, [["notify", "fail", "O documento não foi gravado"]]);
});

test("only the knowledge screen is read again", () => {
  const sent = [];
  const win = { dispatchEvent: (e) => sent.push(e.type) };
  refreshKnowledge({ hash: "#/agentes" }, win);
  refreshKnowledge({ hash: "#/conhecimento/x?projeto=a" }, win);
  assert.deepEqual(sent, ["cockpit:knowledge-changed"]);   // soft re-read: no blank screen, scroll stays
});

test("the screen is read again only for a run seen working and then done", async () => {
  const { createDoneGate } = await import("../lib/kn-saved.js");
  const gate = createDoneGate();
  assert.equal(gate({ key: 1, job: { state: "done" } }), false);        // already finished when the page opened
  assert.equal(gate({ key: 2, job: null }), false);
  assert.equal(gate({ key: 2, job: { state: "running" } }), false);
  assert.equal(gate({ key: 2, job: { state: "done" } }), true);
  assert.equal(gate({ key: 2, job: { state: "done" } }), false);        // once
});
