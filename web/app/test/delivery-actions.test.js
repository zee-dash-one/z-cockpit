import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
const {
  actionsOf, deliveryActionsView, createActionJob, approveJob,
} = await import("../lib/delivery-actions-ui.js");
const { reportView } = await import("../lib/run-report-ui.js");

const walk = (n, out = []) => { if (n && n.nodeType === 1) { out.push(n); (n.childNodes || []).forEach((c) => walk(c, out)); } return out; };
const textOf = (n) => (!n ? "" : n.nodeType === 3 ? n.data : (n.childNodes || []).map(textOf).join(""));
const buttons = (root) => walk(root).filter((n) => n.tagName === "BUTTON");
const byLabel = (root, label) => buttons(root).find((b) => {
  const text = `${b.textContent} ${b.getAttribute("aria-label") || ""}`;
  return label instanceof RegExp ? label.test(text) : (b.textContent === label || b.getAttribute("aria-label") === label);
});
const click = async (el) => { for (const fn of el.listeners.click || []) await fn({ currentTarget: el, target: el, preventDefault() {} }); };

const ACTION = {
  id: "publish_front", label: "Publicar front", kind: "deploy", target: "z-cockpit-front",
  commit: "a".repeat(40), commit_short: "aaaaaaa",
  effect: "Publicar o front do commit aaaaaaa em /opt/data/z-cockpit/www sem reiniciar a API.",
  steps: ["Publicar os arquivos versionados de web/ no commit aaaaaaa em www"],
  available: true, reason: null, job_id: null,
};
const REPORT = { structured: true, feito: ["ok"], nao_feito: [], precisa: [], actions: [ACTION] };

function apiMock({ created = { id: 8, state: "requested", kind: "deploy", summary: "Publicar front" }, firstApprove = null, approve = null, createError = null } = {}) {
  const calls = [];
  const replies = [];
  const api = async (path, opts = {}) => {
    const method = opts.method || "GET";
    calls.push(`${method} ${path}${opts.body ? " " + JSON.stringify(opts.body) : ""}`);
    if (method === "POST" && /\/actions\//.test(path)) {
      if (createError) throw createError;
      return created;
    }
    if (method === "POST" && /\/approve$/.test(path)) {
      if (opts.body && opts.body.confirm_token) {
        const out = approve || { ...created, state: "approved" };
        replies.push(out);
        return out;
      }
      if (firstApprove) throw firstApprove;
      const out = approve || { ...created, state: "approved" };
      replies.push(out);
      return out;
    }
    throw new Error(`chamada inesperada: ${method} ${path}`);
  };
  return { api, calls, replies };
}

test("actionsOf: only structured action objects from report, never strings or garbage", () => {
  assert.deepEqual(actionsOf(REPORT), [ACTION]);
  assert.deepEqual(actionsOf({ actions: "publish_front" }), []);
  assert.deepEqual(actionsOf({ actions: [null, "x", { id: "publish_front" }, ACTION] }), [ACTION]);
  assert.deepEqual(actionsOf(null), []);
});

test("deliveryActionsView: shows label, effect, target and commit before approval", () => {
  const view = deliveryActionsView(REPORT, { jobId: 7 });
  assert.ok(view);
  const text = textOf(view);
  assert.match(text, /Ações desta entrega/);
  assert.match(text, /Publicar front/);
  assert.match(text, /Publicar o front do commit aaaaaaa/);
  assert.match(text, /Alvo:\s*z-cockpit-front/);
  assert.match(text, /Commit:\s*aaaaaaa/);
  assert.ok(byLabel(view, "Publicar front"));
});

test("deliveryActionsView: unavailable action shows the allowlist reason and is disabled", () => {
  const action = { ...ACTION, available: false, reason: "alvo fora da allowlist do servidor" };
  const view = deliveryActionsView({ actions: [action] }, { jobId: 7 });
  assert.match(textOf(view), /alvo fora da allowlist/);
  const btn = byLabel(view, "Publicar front");
  assert.ok(btn);
  assert.equal(btn.disabled, true);
});

test("deliveryActionsView: existing active or done job shows status and no new request button", () => {
  for (const state of ["requested", "approved", "running", "done"]) {
    const action = { ...ACTION, job_id: 8, job_state: state };
    const view = deliveryActionsView({ actions: [action] }, { jobId: 7, api: async () => { throw new Error("não deveria chamar"); } });
    const text = textOf(view);
    assert.match(text, new RegExp(`Job #8`));
    assert.match(text, new RegExp({ requested: "Aguardando aprovação", approved: "Na fila", running: "Em execução", done: "Concluída" }[state]));
    assert.equal(buttons(view).length, 0);
  }
});

test("deliveryActionsView: one click creates the fixed action job, confirms 428 with the token and follows it", async () => {
  const err = Object.assign(new Error("428"), { status: 428, data: { confirm_token: "tok-1" } });
  const m = apiMock({ firstApprove: err, approve: { id: 8, state: "approved", kind: "deploy", summary: "Publicar front — aaaaaaa" } });
  const followed = [];
  const view = deliveryActionsView(REPORT, { jobId: 7, api: m.api, follow: (job, extra) => followed.push({ job, extra }) });
  const btn = byLabel(view, "Publicar front");
  assert.ok(btn && !btn.disabled);
  await click(btn);
  assert.deepEqual(m.calls, [
    "POST jobs/7/actions/publish_front",
    'POST jobs/8/approve {}',
    'POST jobs/8/approve {"confirm_token":"tok-1"}',
  ]);
  assert.equal(followed.length, 1);
  assert.equal(followed[0].job.id, 8);
  assert.equal(followed[0].job.state, "approved");
  assert.match(followed[0].extra.label, /Publicar front/);
  assert.match(followed[0].extra.label, /aaaaaaa/);
  assert.match(textOf(view), /Job #8/);
  // clique repetido no mesmo card não cria de novo
  await click(btn);
  assert.equal(m.calls.filter((c) => /actions\//.test(c)).length, 1);
});

test("deliveryActionsView: a failed action shows the error and lets the user retry with a new job", async () => {
  const action = { ...ACTION, job_id: 8, job_state: "failed", job_error: "falha ao publicar" };
  const m = apiMock({ created: { id: 9, state: "requested", kind: "deploy" }, approve: { id: 9, state: "approved", kind: "deploy" } });
  const followed = [];
  const view = deliveryActionsView({ actions: [action] }, { jobId: 7, api: m.api, follow: (job) => followed.push(job) });
  assert.match(textOf(view), /falha ao publicar/);
  const btn = byLabel(view, /tentar novamente/i) || buttons(view)[0];
  assert.ok(btn && !btn.disabled);
  await click(btn);
  assert.ok(m.calls.includes("POST jobs/7/actions/publish_front"));
  assert.ok(m.calls.includes('POST jobs/9/approve {}'));
  assert.equal(followed[0].id, 9);
  assert.match(textOf(view), /Job #9/);
});

test("deliveryActionsView: 409 duplicate leaves the button blocked and shows the server reason", async () => {
  const conflict = Object.assign(new Error("409"), { status: 409, detail: "ação já pedida: job #8 está 'running'" });
  const m = apiMock({ createError: conflict });
  const view = deliveryActionsView(REPORT, { jobId: 7, api: m.api });
  const btn = byLabel(view, "Publicar front");
  await click(btn);
  assert.match(textOf(view), /ação já pedida/);
  assert.equal(btn.disabled, true);
  assert.equal(m.calls.length, 1);
});

test("deliveryActionsView: failure after create does not create a duplicate; retry only approves the same job", async () => {
  let attempts = 0;
  const calls = [];
  const api = async (path, opts = {}) => {
    const method = opts.method || "GET";
    calls.push(`${method} ${path}`);
    if (/\/actions\//.test(path)) return { id: 8, state: "requested", kind: "deploy" };
    if (/\/approve$/.test(path)) {
      attempts += 1;
      if (attempts === 1) throw Object.assign(new Error("rede caiu"), { status: 503, detail: "rede caiu" });
      return { id: 8, state: "approved", kind: "deploy" };
    }
    throw new Error(path);
  };
  const view = deliveryActionsView(REPORT, { jobId: 7, api });
  const btn = byLabel(view, "Publicar front");
  await click(btn);
  assert.match(textOf(view), /rede caiu/);
  assert.equal(btn.disabled, false);
  await click(btn);
  assert.equal(calls.filter((c) => /\/actions\//.test(c)).length, 1);
  assert.equal(calls.filter((c) => /\/approve$/.test(c)).length, 2);
  assert.match(textOf(view), /Job #8/);
});

test("createActionJob and approveJob use encoded ids and the raw confirm_token", async () => {
  const m = apiMock({ firstApprove: Object.assign(new Error("428"), { status: 428, data: { confirm_token: "t" } }) });
  assert.equal((await createActionJob(m.api, 7, "publish_front")).id, 8);
  assert.equal((await approveJob(m.api, 8)).state, "approved");
  assert.deepEqual(m.calls, [
    "POST jobs/7/actions/publish_front",
    'POST jobs/8/approve {}',
    'POST jobs/8/approve {"confirm_token":"t"}',
  ]);
});

test("reportView includes the delivery actions section with the same renderer", () => {
  const dom = reportView(REPORT, { jobId: 7 });
  assert.match(textOf(dom), /Ações desta entrega/);
  assert.match(textOf(dom), /Publicar front/);
  assert.match(textOf(dom), /Alvo:\s*z-cockpit-front/);
  const without = reportView({ structured: true, feito: ["x"], nao_feito: [], precisa: [] });
  assert.doesNotMatch(textOf(without), /Ações desta entrega/);
});

test("explicit Cockpit restart request uses only the fixed template after a click", async () => {
  const report = { structured: true, precisa: ["Reiniciar Cockpit"] };
  const calls = [];
  const api = async (path, opts) => {
    calls.push([path, opts.body]);
    return { id: 91, state: path.endsWith("approve") ? "approved" : "requested" };
  };
  const view = reportView(report, { jobId: 349, api });
  assert.equal(calls.length, 0);
  await click(byLabel(view, "Reiniciar Cockpit"));
  assert.deepEqual(calls, [["jobs/from-template", { template_id: "restart-cockpit" }], ["jobs/91/approve", {}]]);
  for (const item of ["Não reiniciar Cockpit", "Reiniciar Cockpit e outro serviço", "Aprovar o deploy"]) {
    assert.equal(buttons(reportView({ ...report, precisa: [item] }, { jobId: 349 })).length, 0);
  }
  assert.equal(buttons(reportView({ ...report, actions: [{ ...ACTION, id: "install_cockpit" }] }, { jobId: 349 })).length, 1);
});
