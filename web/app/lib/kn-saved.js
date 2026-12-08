// A saved document stays followed after its editor is closed: once the writer has written it, the screen reads it again.
import { createTracker } from "./kn-edit.js";

const DELAYS = [1000, 1000, 2000, 3000, 5000];   // the writer runs on a timer: keep asking for a few minutes
const defaultTimers = { set: (fn, ms) => setTimeout(fn, ms), clear: (id) => clearTimeout(id) };

export const CHANGED_EVENT = "cockpit:knowledge-changed";
const FINAL = new Set(["done", "failed", "rejected", "expired"]);

/** True once, when a followed run that was seen unfinished turns `done` (never for one already done on page load). */
export function createDoneGate() {
  const working = new Set();
  return (item) => {
    const state = item.job?.state;
    if (state && !FINAL.has(state)) working.add(item.key);
    return state === "done" && working.delete(item.key);
  };
}

/** Asks the app to re-read the knowledge screen, if that is what is open (soft: app.js keeps scroll and focus). */
export function refreshKnowledge(loc = globalThis.location, win = globalThis.window) {
  if (win && loc && String(loc.hash).startsWith("#/conhecimento")) win.dispatchEvent(new Event(CHANGED_EVENT));
}

/** ui: { notify(tone, title, text), closeEditor(changeId), refresh(), leave() } */
export function followSave({ get, change, timers = defaultTimers, ui }) {
  const main = (change.ops || []).find((o) => !o.auto);
  let told = false;
  return createTracker({
    get, id: change.id, timers, maxTries: 60, delays: DELAYS, onError: () => {},
    onChange: (c) => {
      if (told) return;
      if (c.state === "applied") {
        told = true;
        ui.closeEditor(change.id);
        if (main && main.op === "delete") ui.leave(); else ui.refresh();
        ui.notify("ok", "Documento atualizado", `Mudança #${change.id} gravada.`);
      } else if (c.state === "failed") {
        told = true;
        ui.notify("fail", "O documento não foi gravado", `Mudança #${change.id}: veja em Mudanças recentes.`);
      }
    },
  }).start();
}
