// Follows agent runs: asks GET jobs/{id} until the run ends and remembers what is on screen across a page reload.
// Pure (api, storage and timers come from outside).

import { isScheduled } from "./job-progress.js";

export const WATCH_KEY = "cockpit.jobs.watch";
export const POLL_MS = 3000;
export const SCHEDULED_POLL_MS = 30_000;
const FINAL = new Set(["done", "failed", "rejected", "expired"]);
const KEEP = ["jobId", "taskId", "label", "docHref", "agent"];

export function createWatcher({ api, storage, setTimeout: later = globalThis.setTimeout, onChange }) {
  let list = [];
  let seq = 0;
  const alive = (item) => list.includes(item);
  const emit = () => {
    try { storage.setItem(WATCH_KEY, JSON.stringify(list.filter((i) => i.jobId).map((i) => Object.fromEntries(KEEP.map((k) => [k, i[k] ?? null]))))); } catch (_) { /* private mode */ }
    onChange(list);
  };

  const poll = (item) => later(async () => {
    if (!alive(item)) return;
    try {
      item.job = await api(`jobs/${item.jobId}`);
      item.offline = false;
      if (item.taskId) {
        try { item.task = await api(`tasks/${item.taskId}`); } catch (_) { /* keep the last task reading */ }
      }
    } catch (_) {
      item.offline = true; // includes the abort of a screen change: try again, it says nothing about the run
    }
    if (!alive(item)) return;
    emit();
    if (!item.job || !FINAL.has(item.job.state)) poll(item);
  }, isScheduled(item.job) ? SCHEDULED_POLL_MS : item.job || item.offline ? POLL_MS : 0);

  const add = (meta) => {
    const item = { key: ++seq, job: null, sending: false, sendError: null, offline: false, ...meta };
    list = [...list, item];
    return item;
  };

  function follow(meta) {
    const same = list.find((i) => i.jobId === meta.jobId);
    if (same) return same.key;
    const item = add(meta);
    emit();
    poll(item);
    return item.key;
  }

  return {
    follow,
    replace(key, meta) {
      const item = list.find(i => i.key === key);
      if (!item) return follow(meta);
      Object.assign(item, meta, { job: null, offline: false, continuation: null });
      emit();
      poll(item);
      return key;
    },
    async syncTasks(jobs) {
      const statuses = new Map(jobs.map(j => [j.id, j.task_status]));
      // Cards survive reloads and may outlive the 100 runs in the header.
      const older = list.filter(i => FINAL.has(i.job?.state) && i.taskId &&
        !statuses.has(i.jobId) && (!i.nextCheck || Date.now() >= i.nextCheck));
      let changed = false;
      for (const item of list) {
        const status = statuses.get(item.jobId);
        if (!status || !FINAL.has(item.job?.state) || item.task?.status === status) continue;
        item.task = { ...item.task, status };
        changed = true;
      }
      if (changed) emit();
      await Promise.all(older.map(async item => {
        item.nextCheck = Date.now() + 60_000;
        let task;
        try { task = await api(`tasks/${item.taskId}`); } catch (_) { return; }
        if (alive(item) && task?.status && task.status !== item.task?.status) {
          item.task = task;
          emit();
        }
      }));
    },
    /** A request being sent: returns { sent({ jobId, taskId }), failed(message) }. */
    start(meta) {
      const item = add({ ...meta, sending: true });
      emit();
      return {
        sent(ids) { if (!alive(item)) return; Object.assign(item, ids, { sending: false }); emit(); poll(item); },
        failed(message) { if (!alive(item)) return; Object.assign(item, { sending: false, sendError: String(message) }); emit(); },
      };
    },
    close(key) { list = list.filter((i) => i.key !== key); emit(); },
    restore() {
      let saved = [];
      try { saved = JSON.parse(storage.getItem(WATCH_KEY) || "[]"); } catch (_) { saved = []; }
      for (const m of Array.isArray(saved) ? saved : []) if (m && Number.isInteger(m.jobId)) follow(m);
    },
    items: () => list,
  };
}
