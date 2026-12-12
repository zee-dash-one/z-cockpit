// Single source for naming and linking things the user must be able to find: a task (project#code), a document or PRD,
// and the cockpit links agents write in their reports. The server side is server/taskref.py (same hash, see refs.test.js).
import { h } from "./dom.js";
import { docHash } from "./kn-data.js";

/** The one name of a task everywhere: project#code, or servidor#code (the server sends `ref`; this is the same rule). */
export const taskRefOf = (t) => (t && t.ref) || (!t || t.scope === "servidor" || !t.project ? `servidor#${t && t.code}` : `${t.project}#${t.code}`);
/** The ref of a job's task: the server field, else (old jobs) read from "Tarefa x#y → agent", else null. */
export const jobTaskRef = (job) => {
  if (job && job.task_ref) return job.task_ref;
  const m = /^Tarefa\s+(\S+#\S+)/.exec(String((job && job.summary) || ""));
  return m ? m[1] : null;
};
/** Is this text a task ref ("devotio#05", "servidor#S-02")? */
export const isRef = (x) => new RegExp(`^(?:[a-z0-9][a-z0-9-]*|servidor)#${CODE}$`).test(String(x ?? ""));
export const taskHref = (ref) => `#/tarefas?q=${encodeURIComponent(ref)}`;
export const docHref = (id, opts = {}) => docHash({ id, ...opts });

/** A ref as a link, anything else (the old "sem tarefa" text) as plain text. */
export const refNode = (x, onclick) => (isRef(x) ? taskLink(x, undefined, onclick ? { onclick } : {}) : String(x ?? ""));

/** A link to a task: the ref as text (mono), opens the task in its tab. `text` overrides the label. */
export function taskLink(ref, text, attrs = {}) {
  return h("a", { class: "app-link app-mono app-break", href: taskHref(ref), title: `Abrir a tarefa ${ref}`, ...attrs }, text || ref);
}
export function docLink(id, text, attrs = {}) {
  return h("a", { class: "app-link app-mono app-break", href: docHref(id), title: `Abrir o documento ${id}`, ...attrs }, text || id);
}

// Cockpit URL an agent copied from the prompt (any host, path /cockpit/app/), a task ref, in that order.
const CODE = "[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?"; // ends in a letter or digit: "devotio#05." keeps the period out
const RE = new RegExp(`(https?://[^\\s<>"')\\]]*/cockpit/app/(#/[^\\s<>"')\\]]*[^\\s<>"')\\].,;:!?]))|(?<![\\w#/.-])((?:[a-z0-9][a-z0-9-]*|servidor)#${CODE})`, "g");

/** What a pasted cockpit hash is about: { href, label }. */
function fromHash(hash) {
  const doc = /^#\/conhecimento\/([^?#\s]+)/.exec(hash);
  if (doc) { try { return { href: hash, label: decodeURIComponent(doc[1]) }; } catch (_) { return { href: hash, label: hash }; } }
  const task = /^#\/tarefas(?:\/[a-z]+)?\?q=([^&\s]+)/.exec(hash);
  if (task) { try { return { href: hash, label: decodeURIComponent(task[1]) }; } catch (_) { return { href: hash, label: hash }; } }
  return { href: hash, label: hash };
}

/** Text -> nodes: plain text stays text; task refs and cockpit links become links. Never innerHTML (the text is written by agents). */
export function linkifyRefs(text) {
  const src = String(text ?? "");
  const out = [];
  let at = 0;
  for (const m of src.matchAll(RE)) {
    if (m.index > at) out.push(src.slice(at, m.index));
    if (m[1]) { const { href, label } = fromHash(m[2]); out.push(h("a", { class: "app-link app-mono app-break", href }, label)); }
    else out.push(taskLink(m[3]));
    at = m.index + m[0].length;
  }
  if (at < src.length) out.push(src.slice(at));
  return out.length ? out : [src];
}
