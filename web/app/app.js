// App shell: hash router, on-demand views, errors and live refresh. No framework, no build.
// A view is a module exporting { title, load(route), render(data, route, ctx) } as default, and optionally
//   export const refresh = { intervalMs }   (use REFRESH.fastMs / REFRESH.slowMs from lib/config.js)
//   load   -> fetches the data (use loadAll so one failing block does not sink the screen)
//   render -> returns the Node for <main>; ctx.prev is the previous node of the same route (to reuse a live widget),
//             ctx.reload() refetches now, ctx.notify(tone, title, text) shows a toast.
// Refresh rules live in lib/refresh.js (scheduler) and lib/config.js (numbers); docs: .docs/app-web.md "Atualização ao vivo".
import { init as zuiInit, destroy as zuiDestroy } from "/cockpit/zui/zui.js";
import { api, mountSession } from "/cockpit/lib/cockpit-api.js";
import { createBell, BELL_ENDPOINT } from "./lib/bell.js";
import { createAgentsBell } from "./lib/agents-bell.js";
import { parseHash, sameRoute } from "./lib/router.js";
import { fingerprint, errorMessage, mergeResults, allBlocksFailed } from "./lib/errors.js";
import { ageText } from "./lib/format.js";
import { h, mount } from "./lib/dom.js";
import { alertBox, loading, button } from "./lib/ui.js";
import { showToast } from "./lib/toast.js";
import { flowState } from "./lib/status-ui.js";
import { captureTables, restoreTables } from "./lib/tablestate.js";
import { captureFocus, restoreFocus } from "./lib/focus.js";
import { createScheduler, browserEnv } from "./lib/refresh.js";
import { REFRESH } from "./lib/config.js";
import { installFetchSignal, setReadSignal, clearReadSignal } from "./lib/net.js";
import { jobToasts } from "./lib/job-toast.js";
import { loadExecutors } from "./lib/executors.js";
import { CHANGED_EVENT } from "./lib/kn-saved.js";
import { initMobileNav } from "./lib/mobile-nav.js";

installFetchSignal();

const VIEW_FILES = { hoje: "hoje", portfolio: "portfolio", agentes: "agentes", infra: "infra", conhecimento: "conhecimento", config: "config", tarefas: "tarefas", memoria: "memoria", prds: "prds", bancos: "bancos", acessos: "acessos", rotinas: "rotinas", scripts: "scripts", notificacoes: "notificacoes", "9router": "ninerouter" };

const main = document.getElementById("view");
const toasts = document.getElementById("toasts");
const pageAlertsEl = document.getElementById("page-alerts");
const updatedEl = document.getElementById("updated");
const titleEl = document.getElementById("page-title");
const banner = document.getElementById("banner");
const mobileNav = initMobileNav(document.querySelector(".app-side"), document.getElementById("nav-toggle"), document.getElementById("app-nav"));

const state = { route: null, view: null, node: null, fp: null, data: null, stale: [], sched: null, seq: 0, loadCtrl: null, statusKey: "" };

function notify(tone, title, text) {
  showToast(toasts, tone, title, text);
}

function markNav(route) {
  for (const a of document.querySelectorAll(".app-nav a")) {
    if (a.dataset.route === route.name) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  mobileNav.close();
  if (pageAlertsEl) pageAlertsEl.replaceChildren();
}

/** True while the user is doing something a re-render would destroy: a dialog, a focused field, a text selection, a busy button. */
function userIsBusy() {
  if (document.querySelector("dialog[open]")) return true;
  const a = document.activeElement;
  if (a && main.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)) return true;
  const sel = window.getSelection && window.getSelection();
  if (sel && !sel.isCollapsed && sel.anchorNode && main.contains(sel.anchorNode) && String(sel).trim() !== "") return true;
  return !!main.querySelector('[aria-busy="true"]');
}

async function loadView(name) {
  const mod = await import(`./views/${VIEW_FILES[name]}.js`);
  return { view: mod.default, refresh: mod.refresh || { intervalMs: REFRESH.slowMs } };
}

// ------------------------------------------------------------------ header status and ageing badges

function setStatus(key, tone, text) {
  if (state.statusKey !== key) {
    state.statusKey = key;
    updatedEl.replaceChildren(flowState(text, tone));
  } else {
    const c = updatedEl.firstChild;
    if (c && c.lastChild) c.lastChild.data = text;
  }
}

function renderStatus() {
  const s = state.sched && state.sched.state();
  if (!s || s.kind === "idle") { if (state.statusKey) { updatedEl.replaceChildren(); state.statusKey = ""; } return; }
  const now = Date.now();
  if (s.kind === "paused") return setStatus("paused", "neutral", `pausado (${s.reason})`);
  if (s.kind === "error") {
    const secs = s.nextAt ? Math.max(0, Math.ceil((s.nextAt - now) / 1000)) : 0;
    return setStatus("error", "warn", `sem conexão com o servidor, tentando de novo em ${secs} s`);
  }
  const age = s.lastOkAt ? (now - s.lastOkAt) / 1000 : null;
  const recent = age !== null && age <= (s.intervalMs * 2) / 1000 + 2;
  if (age === null) return setStatus("wait", "neutral", "carregando");
  if (recent) return setStatus("live", "ok", `ao vivo · atualizado há ${ageText(age)}`);
  return setStatus("old", "neutral", `atualizado há ${ageText(age)}`);
}

function ageBadges() {
  const now = Date.now();
  for (const el of main.querySelectorAll("[data-age-s]")) {
    const base = Number(el.getAttribute("data-age-s"));
    const at = Number(el.getAttribute("data-rendered"));
    if (!Number.isFinite(base) || !Number.isFinite(at) || !el.lastChild) continue;
    el.lastChild.data = `${el.getAttribute("data-age-prefix") || ""}${el.getAttribute("data-age-label") || ""}${ageText(base + (now - at) / 1000)}`;
  }
}

/** After a good refresh the badges that show the age of the response itself go back to "now", even when nothing was redrawn. */
function rebaseLiveBadges() {
  const now = Date.now();
  for (const el of main.querySelectorAll("[data-age-live]")) { el.setAttribute("data-age-s", "0"); el.setAttribute("data-rendered", String(now)); }
  ageBadges();
}

function renderBanner() {
  const s = state.sched && state.sched.state();
  const failing = s && s.kind === "error";
  const stale = state.stale.length > 0;
  main.toggleAttribute("data-stale", failing || stale);
  if (failing) {
    const since = s.lastOkAt ? ` Mostrando os dados de há ${ageText((Date.now() - s.lastOkAt) / 1000)}.` : "";
    banner.textContent = `Sem conexão com o servidor.${since}`;
    banner.hidden = false;
  } else if (stale) {
    banner.textContent = `Parte da tela não atualizou (${state.stale.join(", ")}); esses blocos mostram dados antigos.`;
    banner.hidden = false;
  } else {
    banner.hidden = true;
    banner.textContent = "";
  }
}

let ticker = null;
function startTicker() {
  if (ticker !== null) return;
  ticker = window.setInterval(() => { if (document.visibilityState === "visible") { renderStatus(); ageBadges(); renderBanner(); } }, REFRESH.tickMs);
}

// ------------------------------------------------------------------ rendering

/** Draws `data` for the current view in place: keeps scroll, focus, table state and the live widgets the view reuses. */
function draw(route, data, { soft }) {
  const view = state.view;
  const scroll = window.scrollY;
  const tables = soft ? captureTables(main) : new Map();
  const focus = soft ? captureFocus(main) : null;
  let node;
  try {
    node = view.render(data, route, { prev: soft ? state.node : null, reload: reload, notify });
  } catch (err) {
    console.error(err);
    if (!soft) mount(main, alertBox("fail", `Erro ao desenhar ${view.title}`, errorMessage(err)));
    return false;
  }
  const old = state.node;
  if (old) zuiDestroy(old); // a live widget the view moved into `node` is no longer inside `old`
  state.node = node;
  mount(main, node);
  zuiInit(node);
  restoreTables(node, tables);
  restoreFocus(main, focus);
  if (soft) window.scrollTo(0, scroll);
  return true;
}

/** Puts keyboard focus on the page title (used when the user switches tabs, so a screen reader announces the new page). */
function focusTitle() {
  if (!titleEl.hasAttribute("tabindex")) titleEl.setAttribute("tabindex", "-1");
  titleEl.focus({ preventScroll: true });
}

function reload() {
  if (state.sched) state.sched.trigger();
  else show(parseHash(location.hash));
}

/** Applies a refresh result. Returns false when the user became busy meanwhile (the scheduler then drops it). */
function applyData(route, data, { force }) {
  if (!force && userIsBusy()) return false;
  const { merged, stale } = mergeResults(state.data, data);
  const fp = fingerprint(merged);
  state.stale = stale;
  state.data = merged;
  if (fp !== state.fp) {
    if (!draw(route, merged, { soft: true })) return true;
    state.fp = fp;
  }
  rebaseLiveBadges();
  renderBanner();
  renderStatus();
  return true;
}

function stopLive() {
  if (state.loadCtrl) { state.loadCtrl.abort(); state.loadCtrl = null; }
  if (state.sched) { state.sched.destroy(); state.sched = null; }
  state.statusKey = "";
  updatedEl.replaceChildren();
}

async function show(route) {
  const seq = ++state.seq;
  stopLive();
  state.stale = [];
  banner.hidden = true;
  main.removeAttribute("data-stale");
  let loaded;
  try {
    loaded = await loadView(route.name);
  } catch (err) {
    console.error(err);
    mount(main, alertBox("fail", "Não foi possível abrir a tela", errorMessage(err)));
    return;
  }
  if (seq !== state.seq) return;
  const { view, refresh } = loaded;
  const prevRoute = state.route;
  // a view may keep its screen up while the next route loads (no blank page between documents)
  const keep = state.node && view.leaveForNavigation ? view.leaveForNavigation(prevRoute, route, state.node) : null;
  if (state.node && !keep) zuiDestroy(state.node);
  if (!keep) state.node = null;
  state.view = view; state.route = route; state.fp = null; state.data = null;
  if (!keep) mount(main, loading("Carregando " + view.title));
  const pageTitle = view.titleFor ? view.titleFor(route) : view.title;
  titleEl.textContent = pageTitle;
  document.title = `${pageTitle} · z-cockpit`;
  markNav(route);
  if (!keep) window.scrollTo(0, 0);

  const ctrl = new AbortController();
  state.loadCtrl = ctrl;
  setReadSignal(ctrl.signal);
  let data;
  try {
    data = await view.load(route);
  } catch (err) {
    clearReadSignal(ctrl.signal);
    if (seq !== state.seq) return;
    console.error(err);
    mount(main, alertBox("fail", `Não foi possível carregar ${view.title}`, errorMessage(err)), h("div", null, button("Tentar de novo", { onclick: () => show(route) })));
    return;
  }
  clearReadSignal(ctrl.signal);
  if (seq !== state.seq) return;
  state.loadCtrl = null;
  state.data = data;
  state.fp = fingerprint(data);
  if (keep) {
    await keep.ready;
    if (seq !== state.seq) return;
  }
  if (!draw(route, data, { soft: false })) return;
  if (keep) keep.enter(state.node);
  if (!keep && prevRoute && prevRoute.name === route.name && ((prevRoute.section || null) !== (route.section || null) || (prevRoute.slug || null) !== (route.slug || null))) focusTitle(); // tab switch, or list <-> detail (any slug)

  const sched = createScheduler({
    intervalMs: refresh.intervalMs,
    env: browserEnv({ isActive: () => state.sched === sched && sameRoute(state.route, route), isBusy: userIsBusy }),
    async fetch(signal) {
      setReadSignal(signal);
      try {
        const d = await view.load(route);
        const failed = allBlocksFailed(d);
        if (failed) throw failed;
        return d;
      } finally { clearReadSignal(signal); }
    },
    onData: (d, meta) => applyData(route, d, meta),
    onError: () => { renderBanner(); renderStatus(); },
    onState: () => { renderStatus(); renderBanner(); },
  });
  state.sched = sched;
  if (allBlocksFailed(data)) sched.notify(); else sched.markFresh();
  renderStatus();
}

function onRoute() { show(parseHash(location.hash)); }

function onEnvChange() { if (state.sched) state.sched.notify(); renderStatus(); }

window.addEventListener("hashchange", () => {
  const route = parseHash(location.hash);
  if (route.notFound) history.replaceState(null, "", "#/hoje");
  onRoute();
});
window.addEventListener(CHANGED_EVENT, () => reload()); // a document was written: read again in place
document.addEventListener("visibilitychange", onEnvChange);
window.addEventListener("online", onEnvChange);
window.addEventListener("offline", onEnvChange);
window.addEventListener("pageshow", onEnvChange);

mountSession(document.getElementById("session"));
{
  // read-only alert bell: its own 60 s poll (paused while the tab is hidden), independent of the view scheduler
  const slot = document.getElementById("bell");
  if (slot) {
    const bell = createBell({ fetchAlerts: () => api(BELL_ENDPOINT, { redirectOn401: false }), intervalMs: REFRESH.bellMs });
    slot.replaceChildren(bell.el);
    bell.refresh();
  }
  const slotAg = document.getElementById("agents-bell");
  if (slotAg) {
    const ag = createAgentsBell({ api: (p) => api(p, { redirectOn401: false }), intervalMs: REFRESH.fastMs });
    slotAg.replaceChildren(ag.el);
    ag.refresh();
  }
}
startTicker();
jobToasts()?.restore(); // runs still being followed come back after a reload
// The agent lists of every screen come from the registry (single source): the first screen waits for it, up to 3 s.
await Promise.race([loadExecutors(api), new Promise((resolve) => setTimeout(resolve, 3000))]);
{
  const route = parseHash(location.hash);
  if (route.notFound) history.replaceState(null, "", "#/hoje");
  show(route.notFound ? parseHash("#/hoje") : route);
}
