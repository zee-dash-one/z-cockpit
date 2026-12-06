// Header bell: read-only summary of the alerts that ask for attention. GET alerts only; never acks or dismisses (that is the
// Notificações screen, local hil session). API text only enters the page through h() (text nodes / attribute values).
// Pure helpers (summarize, labels) + createBell({ fetchAlerts, ... }) so node tests can drive it with a fake DOM.
import { h, icon } from "./dom.js";
import { agoText, ageText } from "./format.js";
import { status } from "./status-ui.js";
import { severityWord } from "./alerts-view.js";

export const BELL_MAX_ITEMS = 8;
export const BELL_ENDPOINT = "alerts?state=vivos&limit=100"; // aberto + reconhecido; dispensados never come without include_dismissed
const ICON_BELL = "M6 17V11a6 6 0 0 1 12 0v6l1.5 2h-15zM10 21h4";
const RANK = { critico: 0, aviso: 1, info: 2 };
const KIND = { critico: "fail", aviso: "warn", info: "unknown" };
const ts = (a) => { const t = Date.parse(String(a.last_at || "").replace(" ", "T") + (/[zZ]|[+-]\d\d:?\d\d$/.test(String(a.last_at || "")) ? "" : "Z")); return Number.isNaN(t) ? 0 : t; };

/** Alerts that ask for attention: state aberto, not dismissed, severity critico|aviso (info and reconhecido do not count). */
export const asksAttention = (a) => !!a && a.state === "aberto" && !a.dismissed_at && (a.severity === "critico" || a.severity === "aviso");

/** Alerts -> { count, worst, critico, aviso, items (<= 8, critical first, then most recent) }. Works on a plain array. */
export function summarize(alerts) {
  const live = (Array.isArray(alerts) ? alerts : []).filter((a) => a && !a.dismissed_at && (a.state === "aberto" || a.state === "reconhecido"));
  const open = live.filter(asksAttention);
  const critico = open.filter((a) => a.severity === "critico").length;
  const aviso = open.length - critico;
  const items = [...live].sort((a, b) => (RANK[a.severity] ?? 3) - (RANK[b.severity] ?? 3) || ts(b) - ts(a) || (Number(b.id) || 0) - (Number(a.id) || 0)).slice(0, BELL_MAX_ITEMS);
  return { count: open.length, worst: critico ? "critico" : aviso ? "aviso" : null, critico, aviso, items };
}

export const countText = (n) => (n > 9 ? "9+" : String(n));

/** aria-label / title of the button. `st` is "ok" | "error" (error with no good state yet = unavailable). */
export function buttonLabel(sum, { failed = false, stale = false, reason = "" } = {}) {
  if (!sum) return `Notificações: indisponível${reason ? ` (${reason})` : ""}. Os alertas não puderam ser lidos.`;
  const base = sum.count === 0 ? "Notificações: nenhum alerta aberto" : `Notificações: ${sum.count} ${sum.count === 1 ? "alerta aberto" : "alertas abertos"}, ${severityWord(sum.worst)}`;
  return failed || stale ? `${base} (desatualizado)` : base;
}

export function createBell({ fetchAlerts, now = () => Date.now(), doc = globalThis.document, setTimer = (f, ms) => globalThis.setInterval(f, ms), clearTimer = (t) => globalThis.clearInterval(t), intervalMs = 60000, isHidden = () => !!(doc && doc.visibilityState === "hidden"), id = "bell-panel" } = {}) {
  const st = { sum: null, alerts: [], okAt: null, failed: false, reason: "", inflight: null, open: false, fp: "", timer: null };
  const countEl = h("span", { class: "bell__count", hidden: true }, "");
  const btn = h("button", { type: "button", class: "bell__btn", "aria-expanded": "false", "aria-controls": id, onclick: () => (st.open ? close(true) : open()) }, icon(ICON_BELL), countEl);
  const panel = h("div", { class: "bell__panel", id, role: "region", "aria-label": "Resumo das notificações", tabindex: "-1", hidden: true });
  const el = h("span", { class: "bell" }, btn, panel);

  const inside = (n) => { for (let x = n; x; x = x.parentNode) if (x === el) return true; return false; };
  const focusTo = (n) => { if (n && typeof n.focus === "function") n.focus(); };

  function paintButton() {
    const sum = st.sum;
    const label = buttonLabel(sum, { failed: st.failed, reason: st.reason });
    btn.setAttribute("aria-label", label);
    btn.setAttribute("title", label);
    btn.setAttribute("data-tone", sum && sum.worst ? KIND[sum.worst] : "neutral");
    btn.setAttribute("data-stale", st.failed ? "true" : "false");
    const n = sum ? sum.count : 0;
    if (n > 0) { countEl.removeAttribute("hidden"); countEl.textContent = countText(n); } else { countEl.setAttribute("hidden", ""); countEl.textContent = ""; }
  }

  function item(a) {
    const kind = KIND[a.severity] || "unknown";
    const t = a.title || a.kind || "alerta";
    return h("li", { "data-alert": a.id },
      h("a", { class: "bell__item", href: `#/notificacoes?alerta=${Number(a.id) || 0}`, onclick: () => close(false) },
        h("span", { class: "bell__row" }, status({ kind, words: severityWord(a.severity), showAge: false }), h("strong", { class: "bell__title" }, t)),
        a.summary ? h("span", { class: "bell__summary" }, a.summary) : null,
        h("span", { class: "bell__meta" }, `${agoText(a.last_at, now())} · ${a.state === "reconhecido" ? "reconhecido" : "aberto"}`)));
  }

  function renderPanel() {
    const sum = st.sum;
    const kids = [h("div", { class: "bell__head" }, h("strong", null, "Alertas"))];
    if (!sum) {
      kids.push(h("p", { class: "bell__note", role: "status" }, `Alertas indisponíveis${st.reason ? `: ${st.reason}` : ""}. Tente de novo em instantes.`));
    } else {
      if (st.failed) kids.push(h("p", { class: "bell__note", "data-slot": "stale", role: "status" }, `Desatualizado há ${ageText((now() - st.okAt) / 1000)}: não deu para atualizar agora.`));
      kids.push(h("p", { class: "bell__sum", "data-slot": "counts" }, sum.count === 0 ? "Nenhum alerta aberto" : `${sum.critico} ${sum.critico === 1 ? "crítico" : "críticos"} · ${sum.aviso} ${sum.aviso === 1 ? "aviso" : "avisos"}`));
      if (sum.items.length) kids.push(h("ul", { class: "bell__list", "data-slot": "list" }, sum.items.map(item)));
      if (sum.count > 0) kids.push(h("p", { class: "bell__note", "data-slot": "readonly" }, "Somente leitura: reconhecer e dispensar ficam na tela Notificações (sessão local do hil)."));
    }
    kids.push(h("a", { class: "bell__all", href: "#/notificacoes", onclick: () => close(false) }, "Ver todas"));
    const hadFocus = st.open && inside(doc && doc.activeElement);
    panel.replaceChildren(...kids);
    if (hadFocus) focusTo(panel);
  }

  const fingerprint = () => JSON.stringify([st.failed, st.reason, st.sum && [st.sum.count, st.sum.items.map((a) => [a.id, a.title, a.summary, a.state, a.severity, a.last_at])]]);
  function update() { paintButton(); const fp = fingerprint(); if (fp !== st.fp || !st.open) { st.fp = fp; renderPanel(); } }

  /** One request at a time; a failure keeps the last good state (and says it is stale). */
  function refresh() {
    if (st.inflight) return st.inflight;
    st.inflight = (async () => {
      try {
        const res = await fetchAlerts();
        const list = res && Array.isArray(res.alerts) ? res.alerts : null;
        if (!list) throw new Error("resposta sem alertas");
        st.alerts = list; st.sum = summarize(list); st.okAt = now(); st.failed = false; st.reason = "";
      } catch (err) {
        st.failed = true;
        st.reason = err && err.status ? `erro ${err.status}` : "sem resposta do servidor";
      } finally { st.inflight = null; }
      update();
    })();
    return st.inflight;
  }

  function open() {
    st.open = true;
    panel.removeAttribute("hidden");
    btn.setAttribute("aria-expanded", "true");
    renderPanel();
    focusTo(panel);
    return refresh();
  }
  function close(restoreFocus) {
    if (!st.open) return;
    st.open = false;
    panel.setAttribute("hidden", "");
    btn.setAttribute("aria-expanded", "false");
    if (restoreFocus) focusTo(btn);
  }

  const onKey = (e) => { if (st.open && e && e.key === "Escape") { if (e.preventDefault) e.preventDefault(); close(true); } };
  const onDown = (e) => { if (st.open && e && !inside(e.target)) close(false); };
  const onVis = () => { if (!isHidden()) refresh(); };
  if (doc && doc.addEventListener) {
    doc.addEventListener("keydown", onKey);
    doc.addEventListener("click", onDown);
    doc.addEventListener("visibilitychange", onVis);
  }
  st.timer = setTimer(() => { if (!isHidden()) refresh(); }, intervalMs);
  update();

  return { el, button: btn, panel, refresh, open, close, state: st, destroy() {
    clearTimer(st.timer);
    if (doc && doc.removeEventListener) { doc.removeEventListener("keydown", onKey); doc.removeEventListener("click", onDown); doc.removeEventListener("visibilitychange", onVis); }
  } };
}
