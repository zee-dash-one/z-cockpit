// Delegation UI: state `aguardando`, cross-project links on the task row, next-step awareness and the report's DELEGAR block.
import test from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { TASK_STATUS } from "../lib/forms.js";
import { TASK_STATUS_TERMS } from "../lib/smart-search.js";
import { nextStep } from "../lib/project-flow.js";
import { canRun } from "../lib/assign-ui.js";
import { linkChips, STATUS_WORD, STATUS_ORDER } from "../lib/delegation-ui.js";
import { reportView, reportLine } from "../lib/run-report-ui.js";

const walk = (n, out = []) => { if (n && n.nodeType === 1) { out.push(n); (n.childNodes || []).forEach((c) => walk(c, out)); } return out; };
const textOf = (n) => (!n ? "" : n.nodeType === 3 ? n.data : (n.childNodes || []).map(textOf).join(""));

test("aguardando is a first-class state: listed, searchable, ordered, and never runnable by hand", () => {
  assert.ok(TASK_STATUS.includes("aguardando"));
  assert.deepEqual(TASK_STATUS_TERMS.aguardando, ["aguardando", "bloqueada", "esperando"]);
  assert.equal(STATUS_WORD.aguardando, "aguardando");
  assert.ok(STATUS_ORDER.aberta < STATUS_ORDER.aguardando && STATUS_ORDER.aguardando < STATUS_ORDER.proposta);
  assert.equal(canRun({ status: "aguardando" }), false);
  assert.equal(canRun({ status: "aberta" }), true);
});

test("linkChips: says what the task waits for and where it came from, with the full cross-project ref", () => {
  installFakeDom();
  const waiting = linkChips({ status: "aguardando", awaiting_mode: "retomar", blocked_by: ["z-cockpit#28", "z-cockpit#29"], delegated_from: null });
  assert.match(textOf(waiting), /aguarda z-cockpit#28, z-cockpit#29/);
  assert.match(textOf(waiting), /volta a rodar/);
  const handoff = linkChips({ status: "aguardando", awaiting_mode: "handoff", blocked_by: ["z-cockpit#28"] });
  assert.match(textOf(handoff), /fecha sozinha/);
  const child = linkChips({ status: "aberta", delegated_from: "z-server-01#11", blocked_by: [] });
  assert.match(textOf(child), /de z-server-01#11/);
  assert.equal(linkChips({ status: "aberta", blocked_by: [] }), null);
  const broken = linkChips({ status: "aguardando", awaiting_mode: "handoff", blocked_by: ["x#1"], blocking_issue: "dependência descartada: x#1" });
  assert.match(textOf(broken), /dependência descartada: x#1/);
});

test("nextStep ignores a task blocked by a cross-project dependency and does not pick `aguardando`", () => {
  const tasks = [
    { id: 1, code: "01", status: "aberta", depends_on: ["z-cockpit#28"], deps_ready: false },
    { id: 2, code: "02", status: "aguardando", depends_on: [], deps_ready: true },
    { id: 3, code: "03", status: "aberta", depends_on: [], deps_ready: true },
  ];
  assert.equal(nextStep(tasks).task.code, "03");
  assert.equal(nextStep([tasks[0], tasks[1]]).task, null);
  // old payloads without deps_ready still use the local code check
  assert.equal(nextStep([{ id: 9, code: "09", status: "aberta", depends_on: ["08"] }, { id: 8, code: "08", status: "feita", depends_on: [] }]).task.code, "09");
});

test("report: DELEGAR results and refusals are shown, and an `aguardando` run is not called 'incomplete'", () => {
  installFakeDom();
  const report = {
    structured: true, feito: ["coletor pronto"], nao_feito: [], precisa: [],
    delegations: [{ ref: "z-cockpit#28", status: "aberta", mode: "handoff", job_id: 7 }, { ref: "z-gamma#03", status: "proposta", mode: "retomar", job_id: null }],
    delegation_errors: ["delegação para o mesmo escopo/projeto é proibida"],
  };
  const text = textOf(reportView(report));
  assert.match(text, /Delegado/);
  assert.match(text, /z-cockpit#28/);
  assert.match(text, /rodando/);
  assert.match(text, /z-gamma#03/);
  assert.match(text, /espera você aprovar/);
  assert.match(text, /mesmo escopo\/projeto é proibida/);
  assert.match(reportLine({ ...report, delegation_errors: [] }), /1 feito · 2 delegados/);
});
