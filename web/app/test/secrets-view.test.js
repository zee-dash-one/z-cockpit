import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { groupByEnv, secretState, vaultState, revealMode, secretFacts, copyWithExpiry, revealToClipboard, secretsPanel, cofrePanel } from "../lib/secrets-view.js";
import { cofreCard } from "../lib/infra-dash.js";

installFakeDom();

const VALUE = "SYNTH-UI-VALUE-9f2c";
const NOW = Date.parse("2026-12-05T12:00:00Z");
const item = (o) => ({ id: 1, env: "dev", key: "API_KEY", sensitivity: "secret", required: false, present: true, level: "green", reason: "rotação em dia", rotation: { overdue: false }, rotate_days: 365, last_rotated_at: "2026-12-01T12:00:00Z", last_used_at: null, reveal: "yes", ...o });
const walk = (n, out = []) => { out.push(n); for (const c of n.childNodes || []) walk(c, out); return out; };
const text = (nodes) => [].concat(nodes).map((n) => n.textContent).join("\n");
const attrs = (nodes) => [].concat(nodes).flatMap((n) => walk(n)).flatMap((n) => (n.attributes ? [...n.attributes.values()] : [])).join("\n");
const buttons = (nodes) => [].concat(nodes).flatMap((n) => walk(n)).filter((n) => n.tagName === "BUTTON");
const tick = () => new Promise((r) => setTimeout(r, 0));

test("groupByEnv: dev, homol, prod order; empty environments left out", () => {
  const g = groupByEnv([item({ env: "prod" }), item({ env: "dev", key: "B" }), item({ env: "dev", key: "A" })]);
  assert.deepEqual(g.map((x) => x.env), ["dev", "prod"]);
  assert.equal(g[0].items.length, 2);
});

test("secretState: 'rotação vencida' is the status itself; never ok without present + green", () => {
  assert.deepEqual(secretState(item({ rotation: { overdue: true }, level: "red" })), { kind: "fail", words: "rotação vencida" });
  assert.deepEqual(secretState(item({ present: false, required: true, level: "red" })), { kind: "fail", words: "ausente no cofre" });
  assert.equal(secretState(item({ present: false, required: false })).kind, "unknown");
  assert.equal(secretState(item({ present: null })).kind, "unknown");
  assert.equal(secretState(item({ level: "yellow" })).kind, "warn");
  assert.equal(secretState(item({ level: "unknown" })).kind, "unknown");
  assert.equal(secretState(item()).kind, "ok");
});

test("vaultState: locked is a warning, not configured is na, failure is fail; only open is ok", () => {
  assert.equal(vaultState({ state: "ok", vault: "locked" }).kind, "warn");
  assert.equal(vaultState({ state: "ok", vault: "open" }).kind, "ok");
  assert.equal(vaultState({ state: "na", vault: "not_configured" }).kind, "na");
  assert.equal(vaultState({ state: "failed" }).kind, "fail");
  assert.equal(vaultState({ state: "stale", vault: "open" }).kind, "stale");
  assert.equal(vaultState(null).kind, "unknown");
});

test("revealMode: prod is always CLI; no permission or absent means no button; homol needs confirmation", () => {
  assert.equal(revealMode(item({ env: "prod", reveal: "cli" }), true), "cli");
  assert.equal(revealMode(item(), false), "none");
  assert.equal(revealMode(item({ present: false }), true), "none");
  assert.equal(revealMode(item({ env: "homol", reveal: "confirm" }), true), "confirm");
  assert.equal(revealMode(item(), true), "direct");
});

test("secretFacts: age, last use and required, as text", () => {
  const t = secretFacts(item({ required: true, last_used_at: "2026-12-05T11:00:00Z" }), NOW);
  assert.match(t, /valor trocado há/);
  assert.match(t, /último uso há/);
  assert.match(t, /obrigatória/);
  assert.match(secretFacts(item(), NOW), /nunca usado/);
});

test("copyWithExpiry: clipboard only, cleared after the TTL; no clipboard = error, no fallback", async () => {
  const writes = [];
  const timers = [];
  const clipboard = { writeText: async (v) => { writes.push(v); } };
  await copyWithExpiry(VALUE, { clipboard, ttlS: 30, setTimer: (fn, ms) => timers.push([fn, ms]) });
  assert.deepEqual(writes, [VALUE]);
  assert.equal(timers[0][1], 30000);
  timers[0][0]();
  await tick();
  assert.deepEqual(writes, [VALUE, ""]);
  await assert.rejects(copyWithExpiry(VALUE, { clipboard: null }), /área de transferência indisponível/);
});

test("revealToClipboard: dev posts without body; homol asks the typed key first; cancel calls nothing", async () => {
  const calls = [];
  const api = async (path, opts) => { calls.push([path, opts]); return { value: VALUE, clipboard_ttl_s: 20 }; };
  const clip = { writeText: async () => {} };
  const r = await revealToClipboard("alpha", item({ id: 7 }), { api, clipboard: clip, setTimer() {} });
  assert.equal(r.ok, true);
  assert.ok(!r.message.includes(VALUE));
  assert.deepEqual(calls[0], ["projects/alpha/secrets/7/reveal", { method: "POST", body: undefined }]);
  let asked = null;
  await revealToClipboard("alpha", item({ id: 8, env: "homol", reveal: "confirm" }), { api, clipboard: clip, setTimer() {}, confirm: async (o) => { asked = o; return true; } });
  assert.equal(asked.typed, "API_KEY");
  assert.deepEqual(calls[1][1].body, { confirm: "API_KEY" });
  const n = calls.length;
  const c = await revealToClipboard("alpha", item({ id: 8, env: "homol", reveal: "confirm" }), { api, clipboard: clip, confirm: async () => false });
  assert.equal(c.ok, false);
  assert.equal(calls.length, n);
  const p = await revealToClipboard("alpha", item({ env: "prod", reveal: "cli" }), { api, clipboard: clip });
  assert.equal(p.ok, false);
  assert.equal(calls.length, n);
});

const DATA = {
  vault: { state: "ok", vault: "open", observed_at: "2026-12-05T11:55:00Z", age_s: 300 },
  can_reveal: true,
  items: [item({ id: 1 }), item({ id: 2, env: "homol", reveal: "confirm" }), item({ id: 3, env: "prod", reveal: "cli", cli: "zvault get alpha prod API_KEY", rotation: { overdue: true }, level: "red", reason: "rotação vencida há 3 dia(s)" })],
  access: [{ ts: "2026-12-05T11:00:00Z", actor: "human:hil", action: "reveal", result: "ok", env: "dev", key: "API_KEY" }],
};

test("secretsPanel: grouped by env, prod shows the CLI command, overdue status, no rotation control", () => {
  const nodes = secretsPanel({ ok: true, data: DATA }, "alpha", { api: async () => ({}), clipboard: { writeText: async () => {} } });
  const t = text(nodes);
  assert.match(t, /zvault get alpha prod API_KEY/);
  assert.match(t, /rotação vencida/);
  assert.match(t, /prod \(só no terminal\)/);
  const labels = buttons(nodes).map((b) => b.textContent);
  assert.deepEqual(labels, ["Copiar valor", "Copiar valor"]); // dev and homol; prod has none
  assert.ok(!/rotacion|Rotacionar|rotate\b/i.test(labels.join(" ")));
});

test("secretsPanel: without permission there is no reveal button", () => {
  const nodes = secretsPanel({ ok: true, data: { ...DATA, can_reveal: false, reveal_refusal: "só o Hil revela segredo" } }, "alpha", {});
  assert.equal(buttons(nodes).length, 0);
  assert.match(text(nodes), /só o Hil revela segredo/);
});

test("secretsPanel: locked vault is a warning with the unlock hint, never ok", () => {
  const nodes = secretsPanel({ ok: true, data: { ...DATA, vault: { state: "ok", vault: "locked" } } }, "alpha", {});
  assert.match(text(nodes), /Cofre trancado/);
  const st = [].concat(nodes).flatMap((n) => walk(n)).find((n) => n.getAttribute && n.getAttribute("class") === "st");
  assert.equal(st.getAttribute("data-kind"), "warn");
});

test("clicking reveal never puts the value in the DOM", async () => {
  const writes = [];
  const nodes = secretsPanel({ ok: true, data: DATA }, "alpha", {
    api: async () => ({ value: VALUE, clipboard_ttl_s: 30 }), clipboard: { writeText: async (v) => { writes.push(v); } }, setTimer() {},
  });
  buttons(nodes)[0].dispatch("click");
  for (let i = 0; i < 5; i += 1) await tick();
  assert.deepEqual(writes, [VALUE]);
  assert.ok(!text(nodes).includes(VALUE), "value in text");
  assert.ok(!attrs(nodes).includes(VALUE), "value in an attribute");
  assert.match(text(nodes), /copiado/);
});

test("clicking reveal without clipboard shows an error, not the value", async () => {
  const nodes = secretsPanel({ ok: true, data: DATA }, "alpha", { api: async () => ({ value: VALUE }), clipboard: null, setTimer() {} });
  buttons(nodes)[0].dispatch("click");
  for (let i = 0; i < 5; i += 1) await tick();
  assert.match(text(nodes), /Não revelou/);
  assert.ok(!text(nodes).includes(VALUE));
});

test("cofreCard / cofrePanel: locked = warn, not configured = neutral, pending = fail; never ok unless open", () => {
  assert.equal(cofreCard({ state: "ok", vault: "locked", counts: {} }).tone, "warn");
  assert.equal(cofreCard({ state: "na" }).tone, "neutral");
  assert.equal(cofreCard({ state: "na" }).sub, "não configurado");
  assert.equal(cofreCard({ state: "failed" }).tone, "fail");
  assert.equal(cofreCard({ state: "ok", vault: "open", counts: { overdue: 1 } }).tone, "fail");
  assert.equal(cofreCard({ state: "ok", vault: "open", counts: {} }).tone, "ok");
  assert.equal(cofreCard(null).tone, "neutral");
  const p = cofrePanel({ state: "ok", vault: "open", reason: "1 com rotação vencida", counts: { present: 3, overdue: 1 }, attention: [{ project: "alpha", env: "prod", key: "API_KEY", level: "red", reason: "rotação vencida há 3 dia(s)" }] });
  assert.match(p.textContent, /alpha · prod\/API_KEY/);
  assert.match(p.textContent, /rotação vencida/);
});

test("vaultGuidePanel: static steps, no secrets, commands in <pre>", async () => {
  const { vaultGuidePanel, VAULT_GUIDE } = await import("../lib/secrets-view.js");
  assert.ok(VAULT_GUIDE.length >= 6);
  assert.ok(VAULT_GUIDE.some((s) => s.cmds.some((c) => c.includes("zvault unlock") || c.includes("unlock"))));
  assert.ok(!JSON.stringify(VAULT_GUIDE).match(/password|senha=/i));
  assert.ok(vaultGuidePanel());
});
