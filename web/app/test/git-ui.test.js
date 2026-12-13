import test from "node:test";
import assert from "node:assert/strict";
import { facts, headline, needsAttention, preview, requestSync } from "../lib/git-ui.js";
import { syncConflictContext } from "../lib/agent-ask.js";

const row = (o) => ({ repo: "r", branch: "main", dirty: 0, ahead: 0, behind: 0, files: [], blocked: "", deploys: false, last: null, ...o });

test("o resumo e o que pede atenção", () => {
  assert.equal(facts(row({})), "em dia");
  assert.equal(facts(row({ dirty: 2, behind: 1 })), "2 arquivos não salvos · 1 a trazer");
  assert.equal(headline([row({})]), "Tudo em dia com o GitHub");
  assert.equal(headline([row({ dirty: 1 }), row({ last: { status: "conflict" } })]), "1 em conflito · 1 com arquivos não salvos");
  assert.ok(!needsAttention(row({ last: { status: "ok", committed: 0, sent: 0, received: 0 } })));
  assert.ok(needsAttention(row({ last: { status: "ok", received: 2 } })));
});

test("só confirma quando vai commitar ou publicar", () => {
  assert.equal(preview([row({ behind: 3 }), row({ dirty: 1, blocked: "sem remoto" })]), null);
  assert.equal(preview([row({ dirty: 1 })]).dirty.length, 1);
  assert.equal(preview([row({ ahead: 1, deploys: true })]).deploys.length, 1);
});

test("o pedido é acompanhado e o conflito leva o agente à branch do PR, sem juntar", async () => {
  const api = async (path) => (path === "git/sync" ? { id: "a" } : { state: "done", results: [1] });
  assert.deepEqual(await requestSync(api, {}, { every: 1 }), [1]);
  const c = syncConflictContext({ repo: "x", project: "x", conflict: { branch: "sync/s-1", base: "main", url: "u", files: ["a"] } });
  const how = c.items.find((i) => i.key === "alvo").value;
  assert.ok(how.includes("worktree") && how.includes("Não faça o merge"));
  assert.ok(c.request.length > 5);
});

test("repositório que a sincronia não toca não pede atenção nem entra no resumo", () => {
  const off = row({ blocked: "o remoto é de outra pessoa", dirty: 2, last: { status: "skipped" } });
  assert.ok(!needsAttention(off));
  assert.equal(headline([off]), "Tudo em dia com o GitHub");
  assert.equal(preview([row({ ahead: 1, deploys: true, branch: "feat/x" })]), null);
});
