import { test } from "node:test";
import assert from "node:assert/strict";
import { progress, jobState, lastError } from "../lib/job-progress.js";

const J = (state, extra = {}) => ({ id: 7, state, ...extra });

test("progress: one sentence per state the API can tell apart", () => {
  assert.equal(progress({ sending: true }).title, "Enviando tarefa…");
  assert.equal(progress({ job: J("requested") }).title, "Aguardando aprovação");
  assert.equal(progress({ job: J("approved") }).title, "Na fila");
  assert.equal(progress({ job: J("running") }).title, "Em execução");
  assert.equal(progress({ job: J("done") }).title, "Execução encerrada");
  assert.equal(progress({ job: J("failed") }).title, "A execução falhou");
  assert.equal(progress({ job: J("rejected") }).title, "Execução recusada");
  assert.equal(progress({ job: J("expired") }).title, "O pedido expirou sem aprovação");
});

test("progress: each state says what happened and which action is available", () => {
  const wait = progress({ job: J("requested") });
  assert.match(wait.text, /ainda não começou/i);
  assert.match(wait.text, /aprove/i);
  const run = progress({ job: J("running") });
  assert.match(run.text, /trabalhando/i);
  assert.match(run.text, /recolher/i);
  const done = progress({ job: J("done"), taskStatus: "feita" });
  assert.equal(done.title, "Tarefa concluída");
  assert.match(done.text, /feita/i);
  const next = progress({ job: J("done"), taskStatus: "aberta" });
  assert.equal(next.title, "Execução encerrada");
  assert.match(next.text, /próximos passos/i);
  const pending = progress({ job: J("done", { report: { attention: true, structured: true } }), taskStatus: "feita" });
  assert.equal(pending.title, "Tarefa concluída");
  assert.equal(pending.tone, "ok");
  assert.equal(jobState(J("done", { task_status: "feita", report: { attention: true } })).label, "Tarefa concluída");
  const fail = progress({ job: J("failed", { error: "Error: HTTP 530" }) });
  assert.match(fail.text, /HTTP 530\./);
  assert.match(fail.text, /verifique a entrega/i);
  assert.match(fail.text, /retome/i);
});

test("progress: only the end states are final, each with its actions", () => {
  for (const s of ["requested", "approved", "running"]) assert.equal(progress({ job: J(s) }).final, false, s);
  for (const s of ["done", "failed", "rejected", "expired"]) assert.equal(progress({ job: J(s) }).final, true, s);
  assert.deepEqual(progress({ job: J("requested") }).actions, ["approve"]);
  assert.deepEqual(progress({ job: J("failed") }).actions, ["failure", "retry"]);
  assert.deepEqual(progress({ job: J("done"), hasDoc: true }).actions, ["refresh"]);
  assert.deepEqual(progress({ job: J("done") }).actions, []);
});

test("progress: a request that never reached the queue is a failure with its message", () => {
  const p = progress({ sendError: "Sem permissão" });
  assert.equal(p.final, true);
  assert.equal(p.tone, "fail");
  assert.match(p.text, /Sem permissão/);
});

test("progress: running shows for how long", () => {
  const p = progress({ job: J("running", { started_at: "2026-12-08T14:00:00Z" }), now: Date.parse("2026-12-08T14:02:05Z") });
  assert.match(p.text, /2 min 05 s/);
});

test("lastError: the last 'Error:' line, never the truncated tail's first piece", () => {
  const tail = "g4p.example/v1)\n! retrying (attempt 11): HTTP 530\nError: Provider request failed with HTTP 530\n";
  assert.equal(lastError(tail), "Error: Provider request failed with HTTP 530");
  assert.equal(lastError("timeout após 600s"), "timeout após 600s");
  assert.equal(lastError(null), "");
  assert.ok(lastError("x".repeat(900)).length <= 200);
});

test("progress: a scheduled run says when and can be cancelled; cancelled says so", () => {
  const now = Date.parse("2026-12-08T12:00:00Z");
  const job = { id: 1, state: "approved", not_before: "2026-12-09T11:00:00Z" };
  const p = progress({ job, now });
  assert.equal(p.title, "Agendada");
  assert.match(p.text, /09\/12/);
  assert.deepEqual(p.actions, ["cancel"]);
  assert.equal(p.final, false);
  assert.equal(progress({ job: { ...job, not_before: "2026-12-08T11:00:00Z" }, now }).title, "Na fila");
  assert.equal(progress({ job: { ...job, state: "rejected" }, now }).title, "Agendamento cancelado");
});

test("progress: non-agent jobs (deploy/restart) talk about the action, never the agent", () => {
  const deploy = (state, extra = {}) => ({ id: 8, kind: "deploy", state, summary: "Publicar front", ...extra });
  const running = progress({ job: deploy("running", { started_at: "2026-12-08T14:00:00Z" }), now: Date.parse("2026-12-08T14:02:05Z") });
  assert.equal(running.title, "Em execução");
  assert.match(running.text, /ação/i);
  assert.doesNotMatch(running.text, /agente/i);
  assert.match(running.text, /2 min 05 s/);
  const done = progress({ job: deploy("done", { exit_code: 0 }) });
  assert.equal(done.title, "Ação concluída");
  assert.match(done.text, /sucesso/i);
  assert.equal(done.final, true);
  const failed = progress({ job: deploy("failed", { error: "Error: falha de publicação" }) });
  assert.equal(failed.title, "A ação falhou");
  assert.match(failed.text, /falha de publicação/);
  assert.deepEqual(failed.actions, []);
  assert.equal(failed.final, true);
  const requested = progress({ job: deploy("requested") });
  assert.match(requested.text, /aprovar|aprove/i);
  assert.deepEqual(requested.actions, ["approve"]);
});

test("queue and execution cards show a partial report as pending, including historical reports", () => {
  const partial = J("done", { kind: "run_agent", report: {
    structured: true, nao_feito: ["Tela de Config"], precisa: ["Aprovar deploy"],
  } });
  assert.deepEqual(jobState(partial), { label: "Encerrada com pendências", tone: "warn" });
  assert.equal(progress({ job: partial }).title, "Execução encerrada");
  assert.equal(jobState(J("done", { kind: "run_agent" })).label, "Execução encerrada");
  assert.equal(jobState(J("done", { kind: "deploy" })).label, "Ação concluída");
});

test("a previous failure stays visible without asking to retry a completed task", () => {
  const job = J("failed", { task_status: "feita", error: "timeout" });
  const result = progress({ job });
  assert.match(result.title, /Tarefa concluída/);
  assert.match(result.text, /falhou/);
  assert.ok(!result.actions.includes("retry"));
  assert.match(jobState(job).label, /concluída/);
});
