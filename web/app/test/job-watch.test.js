import { test } from "node:test";
import assert from "node:assert/strict";
import { createWatcher } from "../lib/job-watch.js";

function world(states) {
  const store = new Map();
  const timers = [];
  const calls = [];
  const w = {
    store, timers, calls,
    storage: { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) },
    setTimeout: (fn) => { timers.push(fn); return timers.length; },
    api: async (path) => {
      calls.push(path);
      if (String(path).startsWith("tasks/")) return { id: 3, status: "em_andamento", title: "t" };
      const s = states.shift(); if (s instanceof Error) throw s; return { id: 7, state: s };
    },
    async tick() { const due = timers.splice(0); for (const fn of due) await fn(); },
  };
  return w;
}

test("watcher: follows the job until it ends, then stops asking", async () => {
  const w = world(["approved", "running", "done"]);
  const seen = [];
  const watcher = createWatcher({ ...w, onChange: (items) => seen.push(items.map((i) => (i.sending ? "sending" : i.job?.state))) });
  const h = watcher.start({ label: "Atualizar X", docHref: "#/conhecimento/x" });
  assert.deepEqual(seen.at(-1), ["sending"]);
  h.sent({ jobId: 7, taskId: 3 });
  await w.tick(); await w.tick(); await w.tick(); await w.tick();
  assert.equal(watcher.items()[0].job.state, "done");
  assert.deepEqual(w.calls, ["jobs/7", "tasks/3", "jobs/7", "tasks/3", "jobs/7", "tasks/3"]);
  assert.equal(watcher.items()[0].task.status, "em_andamento");
  assert.equal(w.timers.length, 0);
});

test("watcher: a read that fails or is aborted is retried, never shown as a failed task", async () => {
  const w = world(["running", new Error("aborted"), "done"]);
  const watcher = createWatcher({ ...w, onChange: () => {} });
  watcher.follow({ jobId: 7, taskId: 3 });
  await w.tick(); await w.tick();
  assert.equal(watcher.items()[0].job.state, "running");
  assert.equal(watcher.items()[0].offline, true);
  await w.tick();
  assert.equal(watcher.items()[0].job.state, "done");
  assert.equal(watcher.items()[0].offline, false);
});

test("watcher: one toast per job, kept across a page reload until closed", async () => {
  const w = world(["running", "running"]);
  const a = createWatcher({ ...w, onChange: () => {} });
  a.follow({ jobId: 7, taskId: 3, label: "um" });
  a.follow({ jobId: 7, taskId: 3, label: "um" });
  assert.equal(a.items().length, 1);
  const b = createWatcher({ ...w, onChange: () => {} });
  b.restore();
  assert.equal(b.items()[0].jobId, 7);
  assert.equal(b.items()[0].label, "um");
  b.close(b.items()[0].key);
  const c = createWatcher({ ...w, onChange: () => {} });
  c.restore();
  assert.equal(c.items().length, 0);
});

test("watcher: closing stops the polling, a send error stays on screen", async () => {
  const w = world(["running"]);
  const watcher = createWatcher({ ...w, onChange: () => {} });
  watcher.follow({ jobId: 7, taskId: 3 });
  watcher.close(watcher.items()[0].key);
  await w.tick();
  assert.deepEqual(w.calls, []);
  watcher.start({ label: "x" }).failed("Sem permissão");
  assert.equal(watcher.items()[0].sendError, "Sem permissão");
});

test("watcher: garbage in storage is ignored", () => {
  const w = world([]);
  w.store.set("cockpit.jobs.watch", "{not json");
  const watcher = createWatcher({ ...w, onChange: () => {} });
  watcher.restore();
  assert.equal(watcher.items().length, 0);
});

test("finished cards follow completion and reopening without polling the job again", async () => {
  const w = world(["done"]);
  const watcher = createWatcher({ ...w, onChange: () => {} });
  watcher.follow({ jobId: 7, taskId: 3 });
  await w.tick();
  for (const status of ["feita", "aberta"]) {
    watcher.syncTasks([{ id: 7, task_status: status }]);
    assert.equal(watcher.items()[0].task.status, status);
  }
  assert.equal(w.timers.length, 0);
});

test("a card older than the recent jobs list checks its task directly", async () => {
  const w = world(["done"]);
  const watcher = createWatcher({ ...w, onChange: () => {} });
  watcher.follow({ jobId: 7, taskId: 3 });
  await w.tick();
  await watcher.syncTasks([]);
  assert.deepEqual(w.calls, ["jobs/7", "tasks/3", "tasks/3"]);
});

test("a continuation replaces the existing card and survives reload", async () => {
  const w = world(["done", "running", "done"]);
  const watcher = createWatcher({ ...w, onChange: () => {} });
  const key = watcher.follow({ jobId: 7, taskId: 3 });
  await w.tick();
  watcher.replace(key, { jobId: 8, taskId: 3 });
  assert.equal(watcher.items().length, 1);
  await w.tick();
  assert.equal(watcher.items()[0].job.state, "running");
  assert.equal(JSON.parse(w.store.get("cockpit.jobs.watch"))[0].jobId, 8);
  await w.tick();
  assert.equal(watcher.items()[0].job.state, "done");
});
