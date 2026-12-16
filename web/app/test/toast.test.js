import test from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
const { showToast } = await import("../lib/toast.js");

test("showToast renders a dismiss button that removes the toast and cancels its timer", () => {
  const container = document.createElement("div");
  let clearedId = null;
  const timers = [];
  const { node } = showToast(container, "ok", "Salvo", "Tarefa atualizada", {
    schedule: (fn, ms) => { timers.push({ fn, ms }); return 42; },
    cancel: (id) => { clearedId = id; },
  });

  assert.equal(container.children.length, 1);
  assert.equal(node.getAttribute("class"), "app-toast");
  assert.equal(timers.length, 1);
  assert.equal(timers[0].ms, 7000);

  const btn = node.children[0].children.find((el) => el.tagName === "BUTTON");
  assert.ok(btn, "expected a dismiss button inside the toast");
  assert.equal(btn.getAttribute("aria-label"), "Dispensar aviso");

  btn.dispatch("click");
  assert.equal(container.children.length, 0);
  assert.equal(clearedId, 42);
});

test("showToast uses 15s timeout for fail tone and auto-removes when timer fires", () => {
  const container = document.createElement("div");
  const timers = [];
  showToast(container, "fail", "Erro", "Falha na rede", {
    schedule: (fn, ms) => { timers.push({ fn, ms }); return 7; },
    cancel: () => {},
  });

  assert.equal(container.children.length, 1);
  assert.equal(timers[0].ms, 15000);
  timers[0].fn();
  assert.equal(container.children.length, 0);
});
