import test from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { browserAccess } from "../lib/browser-access.js";

function setup(t) {
  installFakeDom();
  const create = document.createElement;
  const definitions = new Map();
  globalThis.customElements = definitions;
  definitions.define = definitions.set.bind(definitions);
  globalThis.HTMLElement = create("section").constructor;
  HTMLElement.prototype.attachShadow = function () {
    this.shadowRoot = create("shadow-root");
    this.shadowRoot.append = (...nodes) => nodes.forEach((node) => this.shadowRoot.appendChild(node));
    return this.shadowRoot;
  };
  document.createElement = (name) => definitions.has(name) ? new (definitions.get(name))() : create(name);
  const visibility = new EventTarget();
  document.visibilityState = "visible";
  document.addEventListener = visibility.addEventListener.bind(visibility);
  document.removeEventListener = visibility.removeEventListener.bind(visibility);
  globalThis.window = new EventTarget();
  const requests = [];
  const respond = [];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    requests.push({ url, ...options });
    const next = respond.shift();
    assert.ok(next, "Unexpected network request");
    return next;
  });
  const panel = browserAccess();
  const mount = () => {
    panel.isConnected = true;
    panel.connectedCallback();
  };
  const unmount = () => {
    panel.isConnected = false;
    panel.disconnectedCallback();
  };
  t.after(unmount);
  const find = (tag) => {
    const queue = [panel.shadowRoot];
    while (queue.length) {
      const item = queue.shift();
      if (item.tagName === tag) return item;
      queue.push(...item.children);
    }
  };
  return {
    panel,
    mount,
    unmount,
    requests,
    respond: (status, data) => respond.push({ status, ok: status >= 200 && status < 300, json: async () => data }),
    button: () => find("BUTTON"),
    login: () => find("A"),
    setVisibility: (value) => {
      document.visibilityState = value;
      visibility.dispatchEvent(new Event("visibilitychange"));
    },
  };
}

const flush = () => new Promise((resolve) => setImmediate(resolve));
const state = (state, remaining_seconds = 0, pending = null) => ({ state, remaining_seconds, pending, error: null });

test("reads with same-origin cookies and changes access only through an explicit POST", async (t) => {
  const ui = setup(t);
  ui.respond(200, state("closed"));
  ui.mount();
  await flush();
  assert.equal(ui.requests.length, 1);
  assert.equal(ui.requests[0].url, "/cockpit/api/browser-access");
  assert.equal(ui.requests[0].method, "GET");
  assert.equal(ui.requests[0].credentials, "same-origin");
  assert.equal(ui.button().textContent, "Liberar por 1 hora");
  ui.respond(202);
  ui.respond(200, state("closed", 0, "open"));
  ui.button().dispatch("click");
  assert.equal(ui.button().disabled, true);
  await flush();
  assert.equal(ui.requests[1].method, "POST");
  assert.equal(ui.requests[1].credentials, "same-origin");
  assert.deepEqual(JSON.parse(ui.requests[1].body), { action: "open" });
  assert.equal(ui.requests[2].method, "GET");
  assert.equal(ui.button().disabled, true);
  ui.respond(200, state("open", 3540));
  ui.setVisibility("hidden");
  ui.setVisibility("visible");
  await flush();
  assert.match(ui.panel.shadowRoot.textContent, /59:00/);
  assert.equal(ui.button().textContent, "Fechar agora");
  ui.respond(409);
  ui.respond(200, state("open", 3500, "close"));
  ui.button().dispatch("click");
  await flush();
  assert.deepEqual(JSON.parse(ui.requests[4].body), { action: "close" });
  assert.equal(ui.button().textContent, "Fechar agora");
  assert.equal(ui.button().disabled, true);
  assert.match(ui.panel.shadowRoot.textContent, /Fechando/);
});

test("links to login in a safe new tab and refreshes on return", async (t) => {
  const ui = setup(t);
  ui.respond(401);
  ui.mount();
  await flush();
  assert.equal(ui.login().hidden, false);
  assert.equal(ui.login().getAttribute("href"), "/cockpit/login/?next=/cockpit/app/%23/infra/rede");
  assert.equal(ui.login().getAttribute("target"), "_blank");
  assert.match(ui.login().getAttribute("rel"), /noopener/);
  ui.respond(200, state("open", 120));
  window.dispatchEvent(new Event("focus"));
  await flush();
  assert.equal(ui.login().hidden, true);
  assert.equal(ui.button().textContent, "Fechar agora");
});

test("skips hidden tabs and stops refreshing once removed", async (t) => {
  const ui = setup(t);
  ui.setVisibility("hidden");
  ui.mount();
  assert.equal(ui.requests.length, 0);
  ui.respond(503);
  ui.setVisibility("visible");
  await flush();
  assert.match(ui.panel.shadowRoot.textContent, /Indisponível/);
  ui.unmount();
  await flush();
  window.dispatchEvent(new Event("focus"));
  ui.setVisibility("visible");
  assert.equal(ui.requests.length, 1);
});
