import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
const body = document.createElement("body");
body.appendChild = body.appendChild.bind(body);
document.body = body;
const make = document.createElement;
document.createElement = (t) => {
  const el = make(t);
  if (t === "dialog") { el.closed = false; el.showModal = () => { el.opened = true; }; el.close = () => { el.closed = true; for (const fn of el.listeners.close || []) fn({}); }; el.remove = () => {}; }
  return el;
};
const { openRunDialog, canSendAgain, INSTRUCTION_MAX } = await import("../lib/run-dialog.js");

const walk = (n, out = []) => { if (n.nodeType === 1) { out.push(n); n.childNodes.forEach((c) => walk(c, out)); } return out; };
const byText = (root, t) => walk(root).filter((n) => n.tagName === "BUTTON").find((b) => b.textContent === t);
const click = async (el) => { for (const fn of el.listeners.click || []) await fn({ currentTarget: el, target: el, preventDefault() {} }); };
const type = (el, value) => { el.value = value; for (const fn of el.listeners.input || []) fn({ target: el }); };
const textOf = (n) => (n.nodeType === 3 ? n.data : n.childNodes.map(textOf).join(""));

test("canSendAgain: open and finished tasks yes; discarded and proposal no", () => {
  for (const s of ["aberta", "em_andamento", "feita"]) assert.equal(canSendAgain({ status: s }), true);
  for (const s of ["descartada", "proposta"]) assert.equal(canSendAgain({ status: s }), false);
  assert.equal(canSendAgain(null), false);
});

test("without send: only Fechar in the footer, title in the header", () => {
  const dlg = openRunDialog({ title: "Tarefa 01", body: "x" });
  assert.ok(byText(dlg, "Fechar"));
  assert.equal(byText(dlg, "Enviar novo pedido…"), undefined);
  assert.match(textOf(dlg), /Tarefa 01/);
});

test("send: the request button is disabled while empty and sends the trimmed text with agent and weight", async () => {
  const got = [];
  const dlg = openRunDialog({ title: "T", body: "x", send: { agents: ["codex", "claude"], agent: "claude", tier: "heavy", onSend: async (v) => { got.push(v); } } });
  await click(byText(dlg, "Enviar novo pedido…"));
  const go = byText(dlg, "Enviar pedido");
  const area = walk(dlg).find((n) => n.tagName === "TEXTAREA");
  // the fake DOM has no default option logic: set what the browser would show (the real default is checked in the browser)
  const selects = walk(dlg).filter((n) => n.tagName === "SELECT");
  const opt = (sel) => sel.childNodes.find((o) => o.getAttribute("selected") !== null && o.getAttribute("selected") !== "false" || o.selected === true);
  assert.deepEqual(selects.map((s) => (opt(s) || { value: "" }).value || textOf(opt(s) || { nodeType: 3, data: "" })), ["claude", "heavy"].map((v) => (v === "heavy" ? "pesado" : v)));
  selects[0].value = "claude"; selects[1].value = "heavy";
  assert.equal(go.disabled, true);
  type(area, "   ");
  assert.equal(go.disabled, true);
  type(area, "  Pode preservar as alterações locais.  ");
  assert.equal(go.disabled, false);
  await click(go);
  assert.deepEqual(got, [{ agent: "claude", tier: "heavy", instruction: "Pode preservar as alterações locais." }]);
  assert.equal(dlg.closed, true);
});

test("send failure keeps the dialog open and the typed text", async () => {
  const dlg = openRunDialog({ title: "T", body: "x", send: { agents: ["codex"], agent: "codex", tier: "light", onSend: async () => { throw new Error("HTTP 409"); } } });
  await click(byText(dlg, "Enviar novo pedido…"));
  const area = walk(dlg).find((n) => n.tagName === "TEXTAREA");
  type(area, "tente de outro jeito");
  await click(byText(dlg, "Enviar pedido"));
  assert.equal(dlg.closed, false);
  assert.match(textOf(dlg), /Não foi enviado/);
  assert.equal(area.value, "tente de outro jeito");
  assert.equal(area.disabled, false);
});

test("Voltar keeps the text for the next time", async () => {
  const dlg = openRunDialog({ title: "T", body: "x", send: { agents: ["codex"], agent: "codex", onSend: async () => {} } });
  await click(byText(dlg, "Enviar novo pedido…"));
  type(walk(dlg).find((n) => n.tagName === "TEXTAREA"), "meu texto");
  await click(byText(dlg, "Voltar"));
  assert.ok(byText(dlg, "Enviar novo pedido…"));
  await click(byText(dlg, "Enviar novo pedido…"));
  assert.equal(walk(dlg).find((n) => n.tagName === "TEXTAREA").value, "meu texto");
});

test("the text limit matches the server", () => assert.equal(INSTRUCTION_MAX, 800));
