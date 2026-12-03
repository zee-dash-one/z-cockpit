// App shell: hash router, on-demand views, errors, light refresh. No framework, no build.
// A view is a module exporting { title, load(route), render(data, route, ctx) }:
//   load   -> fetches the data (use loadAll so one failing block does not sink the screen)
//   render -> returns the Node for <main>; ctx.prev is the previous node of the same route (to reuse a live widget),
//             ctx.reload() refetches now, ctx.notify(tone, title, text) shows a toast.
import { init as zuiInit, destroy as zuiDestroy } from "/cockpit/zui/zui.js";
import { mountSession } from "/cockpit/lib/cockpit-api.js";
import { parseHash, sameRoute } from "./lib/router.js";
import { fingerprint, errorMessage } from "./lib/errors.js";
import { ageText } from "./lib/format.js";
import { h, mount } from "./lib/dom.js";
import { alertBox, loading, button } from "./lib/ui.js";

const REFRESH_MS = 60_000;
const VIEW_FILES = { hoje: "hoje", portfolio: "portfolio", agentes: "agentes", infra: "infra", conhecimento: "conhecimento", config: "config" };

const main = document.getElementById("view");
const toasts = document.getElementById("toasts");
const updatedEl = document.getElementById("updated");
const titleEl = document.getElementById("page-title");

const state = { route: null, view: null, node: null, fp: null, loadedAt: 0, seq: 0, busy: false };

function notify(tone, title, text) {
  const box = alertBox(tone, title, text);
  toasts.appendChild(box);
  setTimeout(() => box.remove(), tone === "fail" ? 15_000 : 7_000);
}

function markNav(route) {
  for (const a of document.querySelectorAll(".app-nav a")) {
    if (a.dataset.route === route.name) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
}

function tickStatus() {
  updatedEl.textContent = state.loadedAt ? `atualizado há ${ageText((Date.now() - state.loadedAt) / 1000)} · a cada 60 s` : "";
}

/** True while the user is typing or a dialog is open: a refresh must not swap the DOM under them. */
function userIsBusy() {
  const a = document.activeElement;
  if (a && main.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)) return true;
  if (document.querySelector("dialog[open]")) return true;
  return !!main.querySelector('[aria-busy="true"]');
}

/** Inputs marked data-keep (search boxes) survive a re-render. */
function collectKeep(root) {
  const kept = new Map();
  for (const el of root.querySelectorAll("[data-keep]")) kept.set(el.getAttribute("data-keep"), el.value);
  return kept;
}
function restoreKeep(root, kept) {
  for (const el of root.querySelectorAll("[data-keep]")) {
    const v = kept.get(el.getAttribute("data-keep"));
    if (v) { el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); }
  }
}

async function loadView(name) {
  const file = VIEW_FILES[name];
  return (await import(`./views/${file}.js`)).default;
}

async function show(route, { refresh = false, force = false } = {}) {
  const seq = ++state.seq;
  let view;
  try {
    view = await loadView(route.name);
  } catch (err) {
    console.error(err);
    mount(main, alertBox("fail", "Não foi possível abrir a tela", errorMessage(err)));
    return;
  }
  const same = sameRoute(state.route, route);
  const soft = refresh && same;
  if (!soft) {
    if (state.node) zuiDestroy(state.node);
    state.node = null;
    mount(main, loading("Carregando " + view.title));
    titleEl.textContent = view.title;
    document.title = `${view.title} · z-cockpit`;
    markNav(route);
    window.scrollTo(0, 0);
  }
  let data;
  try {
    data = await view.load(route);
  } catch (err) {
    if (seq !== state.seq) return;
    console.error(err);
    if (soft) { notify("warn", "Atualização falhou", errorMessage(err)); return; }
    mount(main, alertBox("fail", `Não foi possível carregar ${view.title}`, errorMessage(err)),
      h("div", null, button("Tentar de novo", { onclick: () => show(route) })));
    return;
  }
  if (seq !== state.seq) return;
  const fp = fingerprint(data);
  state.loadedAt = Date.now();
  tickStatus();
  if (soft && !force && fp === state.fp) return;
  if (soft && !force && userIsBusy()) return;
  const kept = soft ? collectKeep(main) : new Map();
  let node;
  try {
    node = view.render(data, route, { prev: soft ? state.node : null, reload: () => show(route, { refresh: true, force: true }), notify });
  } catch (err) {
    console.error(err);
    mount(main, alertBox("fail", `Erro ao desenhar ${view.title}`, errorMessage(err)));
    return;
  }
  const old = state.node;
  if (old) zuiDestroy(old); // a live widget the view moved into `node` is no longer inside `old`
  state.route = route; state.view = view; state.node = node; state.fp = fp;
  mount(main, node);
  zuiInit(node);
  restoreKeep(node, kept);
}

function onRoute() {
  const route = parseHash(location.hash);
  if (route.notFound) { history.replaceState(null, "", "#/hoje"); }
  show(route);
}

window.addEventListener("hashchange", onRoute);
setInterval(() => {
  tickStatus();
  if (document.visibilityState !== "visible" || !state.node) return;
  if (Date.now() - state.loadedAt >= REFRESH_MS - 500) show(parseHash(location.hash), { refresh: true });
}, 15_000);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && state.node && Date.now() - state.loadedAt >= REFRESH_MS) show(parseHash(location.hash), { refresh: true });
});

mountSession(document.getElementById("session"));
onRoute();
