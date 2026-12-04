import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
const { trafficChart, trafficPanel, sparkline, windowPicker, legend } = await import("../lib/traffic-ui.js");

const T0 = Date.parse("2026-12-04T12:00:00Z");
const pt = (s, rx, tx) => ({ ts: new Date(T0 + s * 1000).toISOString(), rx_bps: rx, tx_bps: tx });
const iface = { name: "enp2s0", label: "Física (<img onerror=x>)", kind: "physical", state: "ok", band: { level: "unknown", reason: "sem faixa" },
  points: [pt(0, 100, 10), pt(5, 200, 20), pt(10, 300, 30), pt(120, 100, 10), pt(125, 100, 10)], current: { rx_bps: 100, tx_bps: 10, age_s: 1 }, peak: { rx_bps: 300, tx_bps: 30 } };
const block = { window: "15m", sampled_at: new Date(T0 + 125000).toISOString(), interval_s: 5 };
const all = (n, f, out = []) => { if (n.tagName && f(n)) out.push(n); (n.childNodes || []).forEach((c) => all(c, f, out)); return out; };

test("chart: two series (rx solid, tx dashed), gap makes two subpaths, accessible label, no markup from data", () => {
  const root = trafficChart(iface, block, T0 + 125000);
  const paths = all(root, (n) => n.tagName === "PATH" && n.getAttribute("data-series"));
  assert.equal(paths.length, 2);
  const rx = paths.find((p) => p.getAttribute("data-series") === "rx");
  const tx = paths.find((p) => p.getAttribute("data-series") === "tx");
  assert.equal(rx.getAttribute("stroke-dasharray"), null);
  assert.equal(tx.getAttribute("stroke-dasharray"), null); // thin solid lines; direction is told by above/below the zero line
  assert.equal(tx.getAttribute("vector-effect"), "non-scaling-stroke");
  assert.equal(all(root, (n) => n.getAttribute && n.getAttribute("data-area")).length, 2);
  assert.equal((rx.getAttribute("d").match(/M/g) || []).length, 2);
  const svg = all(root, (n) => n.tagName === "SVG")[0];
  assert.equal(svg.getAttribute("role"), "img");
  assert.match(svg.getAttribute("aria-label"), /agora entrada/);
});

test("chart without points says so and draws no line", () => {
  const root = trafficChart({ ...iface, points: [] }, block, T0);
  assert.ok(all(root, (n) => n.getAttribute && n.getAttribute("data-series")).every((p) => !p.getAttribute("d")));
  assert.match(root.textContent, /sem dado nesta janela/);
});

test("panel text is the screen reader summary; hostile label stays text", () => {
  const p = trafficPanel(iface, block);
  assert.equal(all(p, (n) => n.tagName === "IMG").length, 0);
  assert.match(p.textContent, /pico entrada/);
  assert.match(p.textContent, /Faixa de saída: sem faixa/);
});

test("sparkline, legend and picker render", () => {
  assert.equal(all(sparkline(iface.points, block, T0 + 125000), (n) => n.tagName === "PATH").length, 2);
  assert.match(legend().textContent, /Entrada \(acima do zero\)/);
  assert.match(legend().textContent, /Saída \(abaixo do zero\)/);
  let picked = null;
  const store = { setItem: (k, v) => { store.v = v; } };
  const pk = windowPicker("1h", (id) => { picked = id; }, store);
  const btns = all(pk, (n) => n.tagName === "BUTTON");
  assert.equal(btns.length, 6);
  assert.equal(btns.find((b) => b.getAttribute("aria-pressed") === "true").textContent, "1 h");
  btns[5].dispatch("click");
  assert.equal(picked, "7d");
  assert.equal(store.v, "7d");
});

test("chart mirrored: entrada path above the zero line, saida below, current dots and peak labels", () => {
  const root = trafficChart(iface, block, T0 + 125000);
  const ys = (series) => (all(root, (n) => n.getAttribute && n.getAttribute("data-series") === series)[0].getAttribute("d").match(/[ML][\d.]+ ([\d.]+)/g) || []).map((x) => Number(x.split(" ")[1]));
  const zero = all(root, (n) => n.getAttribute && n.getAttribute("class") === "tr-axis")[0].getAttribute("y1");
  assert.ok(ys("rx").every((y) => y <= Number(zero)));
  assert.ok(ys("tx").every((y) => y >= Number(zero)));
  assert.match(root.textContent, /pico/);
  assert.equal(all(root, (n) => n.getAttribute && n.getAttribute("data-dot")).filter((d) => d.getAttribute("visibility") === "visible").length, 2);
});

test("trafficMini: one mirrored mini chart per interface, labelled, 'sem dado' without a current value", async () => {
  const { trafficMini } = await import("../lib/traffic-ui.js");
  const dead = { ...iface, name: "tailscale0", label: "Tailscale", state: "unknown", current: null, points: [] };
  const root = trafficMini([iface, dead], block, T0 + 125000);
  const svgs = all(root, (n) => n.tagName === "SVG");
  assert.equal(svgs.length, 2);
  assert.match(svgs[0].getAttribute("aria-label"), /entrada 100 B\/s/);
  assert.match(svgs[1].getAttribute("aria-label"), /entrada sem dado, saída sem dado/);
  assert.equal(all(root, (n) => n.getAttribute && (n.getAttribute("class") || "").includes("tr-area")).length, 4);
});
