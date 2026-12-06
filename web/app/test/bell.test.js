import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
const { summarize, countText, createBell, buttonLabel, BELL_MAX_ITEMS, BELL_ENDPOINT } = await import("../lib/bell.js");

const find = (el, pred) => { if (pred(el)) return el; for (const c of el.childNodes || []) { if (c.nodeType !== 1) continue; const r = find(c, pred); if (r) return r; } return null; };
const all = (el, pred, out = []) => { if (el.nodeType === 1 && pred(el)) out.push(el); for (const c of el.childNodes || []) all(c, pred, out); return out; };
const slot = (el, name) => find(el, (n) => n.getAttribute && n.getAttribute("data-slot") === name);
const NOW = Date.parse("2026-12-06T12:00:00Z");
const A = (id, severity, extra = {}) => ({ id, severity, state: "aberto", title: `t${id}`, summary: `s${id}`, last_at: new Date(NOW - id * 60000).toISOString(), ...extra });

function mk(fetchAlerts, extra = {}) {
  const listeners = {};
  const doc = { visibilityState: "visible", activeElement: null, addEventListener: (t, f) => (listeners[t] ||= []).push(f), removeEventListener() {} };
  const timers = [];
  const bell = createBell({ fetchAlerts, doc, now: () => NOW, setTimer: (f) => { timers.push(f); return timers.length; }, clearTimer() {}, ...extra });
  const fire = (t, e) => (listeners[t] || []).forEach((f) => f(e));
  return { bell, doc, fire, timers };
}
const ok = (alerts) => async () => ({ alerts });

test("count and colour come from the worst open severity; info and reconhecido do not count", () => {
  assert.deepEqual([summarize([]).count, summarize([]).worst], [0, null]);
  const s = summarize([A(1, "aviso"), A(2, "critico"), A(3, "info"), A(4, "critico", { state: "reconhecido" }), A(5, "aviso", { dismissed_at: "2026-12-06T10:00:00Z" })]);
  assert.equal(s.count, 2);
  assert.equal(s.worst, "critico");
  assert.equal(summarize([A(1, "aviso"), A(2, "info")]).worst, "aviso");
  assert.equal(summarize([A(1, "info"), A(2, "critico", { state: "reconhecido" })]).worst, null);
});

test("countText caps at 9+", () => {
  assert.deepEqual([0, 9, 10, 250].map(countText), ["0", "9", "9+", "9+"]);
});

test("ordering: critical first, then most recent, at most 8; dismissed never listed", () => {
  const list = [A(1, "aviso"), A(2, "critico"), A(3, "critico"), ...Array.from({ length: 10 }, (_, i) => A(10 + i, "aviso")), A(99, "critico", { dismissed_at: "x" })];
  const s = summarize(list);
  assert.equal(s.items.length, BELL_MAX_ITEMS);
  assert.deepEqual(s.items.slice(0, 2).map((a) => a.id), [2, 3]); // both critical, id 2 is more recent
  assert.ok(!s.items.some((a) => a.id === 99));
  assert.equal(s.items[2].id, 1); // 1 minute ago beats the older avisos
});

test("button: neutral without alerts, coloured with number and aria-label", async () => {
  const { bell } = mk(ok([]));
  await bell.refresh();
  assert.equal(bell.button.getAttribute("data-tone"), "neutral");
  assert.match(bell.button.getAttribute("aria-label"), /nenhum alerta aberto/);
  assert.equal(find(bell.el, (n) => (n.getAttribute("class") || "") === "bell__count").getAttribute("hidden"), "");
  await mk(ok([A(1, "aviso"), A(2, "critico")])).bell.refresh();
  const b = mk(ok([A(1, "aviso"), A(2, "critico")])).bell;
  await b.refresh();
  assert.equal(b.button.getAttribute("data-tone"), "fail");
  assert.equal(b.button.getAttribute("aria-label"), "Notificações: 2 alertas abertos, crítico");
  assert.equal(find(b.el, (n) => (n.getAttribute("class") || "") === "bell__count").textContent, "2");
  const one = mk(ok([A(1, "aviso")])).bell; await one.refresh();
  assert.equal(one.button.getAttribute("aria-label"), "Notificações: 1 alerta aberto, aviso");
  assert.equal(one.button.getAttribute("data-tone"), "warn");
  const many = mk(ok(Array.from({ length: 12 }, (_, i) => A(i + 1, "aviso")))).bell; await many.refresh();
  assert.equal(find(many.el, (n) => (n.getAttribute("class") || "") === "bell__count").textContent, "9+");
});

test("empty state text in the panel", async () => {
  const { bell } = mk(ok([]));
  await bell.open();
  assert.equal(slot(bell.panel, "counts").textContent, "Nenhum alerta aberto");
  assert.equal(slot(bell.panel, "readonly"), null);
  assert.match(bell.panel.textContent, /Ver todas/);
});

test("API failure: neutral bell with explanation, no fake number", async () => {
  const { bell } = mk(async () => { throw Object.assign(new Error("x"), { status: 503 }); });
  await bell.refresh();
  assert.equal(bell.button.getAttribute("data-tone"), "neutral");
  assert.match(bell.button.getAttribute("title"), /indisponível/);
  assert.equal(find(bell.el, (n) => (n.getAttribute("class") || "") === "bell__count").getAttribute("hidden"), "");
  await bell.open();
  assert.match(bell.panel.textContent, /Alertas indisponíveis: erro 503/);
  assert.equal(buttonLabel(null).includes("indisponível"), true);
});

test("failure after a good read keeps the last good state and marks it stale", async () => {
  let n = 0;
  const { bell } = mk(async () => { if (n++ === 0) return { alerts: [A(1, "critico")] }; throw new Error("net"); });
  await bell.refresh();
  await bell.open(); // refetch fails
  assert.equal(bell.state.sum.count, 1);
  assert.match(bell.button.getAttribute("aria-label"), /1 alerta aberto, crítico \(desatualizado\)/);
  assert.match(slot(bell.panel, "stale").textContent, /Desatualizado há/);
  assert.equal(slot(bell.panel, "list").childNodes.length, 1);
});

test("panel: read-only note, items link to the alert, 'Ver todas' closes", async () => {
  const { bell } = mk(ok([A(7, "critico", { title: "Serviço fora do ar", summary: "z-api caiu" }), A(8, "aviso", { state: "reconhecido" })]));
  await bell.open();
  assert.match(slot(bell.panel, "readonly").textContent, /Somente leitura/);
  assert.equal(slot(bell.panel, "counts").textContent, "1 crítico · 0 avisos");
  const links = all(bell.panel, (n) => n.tagName === "A");
  assert.equal(links[0].getAttribute("href"), "#/notificacoes?alerta=7");
  assert.match(links[0].textContent, /Serviço fora do ar.*z-api caiu.*há 7 min · aberto/);
  assert.match(links[1].textContent, /reconhecido/);
  const all_ = links[links.length - 1];
  assert.equal(all_.getAttribute("href"), "#/notificacoes");
  all_.dispatch("click");
  assert.equal(bell.button.getAttribute("aria-expanded"), "false");
  assert.equal(bell.panel.getAttribute("hidden"), "");
});

test("hostile API text stays text", async () => {
  const evil = '<img src=x onerror=alert(1)>';
  const { bell } = mk(ok([A(1, "critico", { title: evil, summary: `<script>1</script>` })]));
  await bell.open();
  assert.equal(all(bell.panel, (n) => n.tagName === "IMG" || n.tagName === "SCRIPT").length, 0);
  assert.ok(bell.panel.textContent.includes(evil));
});

test("open focuses the panel; Esc closes and returns focus to the button; outside click closes", async () => {
  const { bell, fire } = mk(ok([A(1, "aviso")]));
  const focused = [];
  bell.panel.focus = () => focused.push("panel");
  bell.button.focus = () => focused.push("button");
  await bell.open();
  assert.equal(bell.button.getAttribute("aria-expanded"), "true");
  assert.equal(focused[0], "panel");
  fire("keydown", { key: "Tab" });
  assert.equal(bell.button.getAttribute("aria-expanded"), "true");
  fire("keydown", { key: "Escape" });
  assert.equal(bell.button.getAttribute("aria-expanded"), "false");
  assert.equal(focused[focused.length - 1], "button");
  bell.button.dispatch("click"); // toggles open
  assert.equal(bell.button.getAttribute("aria-expanded"), "true");
  fire("click", { target: bell.panel });
  assert.equal(bell.button.getAttribute("aria-expanded"), "true");
  fire("click", { target: { parentNode: null } });
  assert.equal(bell.button.getAttribute("aria-expanded"), "false");
});

test("polling: one request at a time, skipped while hidden", async () => {
  let calls = 0, release;
  const gate = new Promise((r) => (release = r));
  const { bell, timers, doc, fire } = mk(async () => { calls++; await gate; return { alerts: [] }; });
  const p1 = bell.refresh(), p2 = bell.refresh();
  assert.equal(p1, p2);
  assert.equal(calls, 1);
  release(); await p1;
  doc.visibilityState = "hidden";
  timers[0](); fire("visibilitychange");
  assert.equal(calls, 1);
  doc.visibilityState = "visible";
  fire("visibilitychange");
  assert.equal(calls, 2);
});

test("read-only: only the GET alerts endpoint is requested, never a write route", async () => {
  assert.match(BELL_ENDPOINT, /^alerts\?/);
  assert.ok(!/ack|dismiss|settings|channels/.test(BELL_ENDPOINT));
  const seen = [];
  const { bell } = mk(async () => { seen.push(BELL_ENDPOINT); return { alerts: [A(1, "critico")] }; });
  await bell.open();
  all(bell.panel, () => true).forEach((n) => assert.notEqual(n.tagName, "FORM"));
  assert.equal(all(bell.panel, (n) => n.tagName === "BUTTON").length, 0);
  assert.deepEqual(seen, [BELL_ENDPOINT]);
});
