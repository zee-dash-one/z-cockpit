import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
globalThis.document.addEventListener = () => {};
const { quotaBoard, quotaDetail } = await import("../lib/quota-ui.js");

const TS = "2026-12-17T20:00:00Z";
const AGY_ROWS = [
  { provider: "agy:3p", window: "5h", used: 10000, limit: 10000, pct: 100, ts: TS },
  { provider: "agy:3p", window: "weekly", used: 5000, limit: 10000, pct: 50, ts: TS },
  { provider: "agy:gemini", window: "5h", used: 4296, limit: 10000, pct: 42.96, ts: TS },
  { provider: "agy:gemini", window: "weekly", used: 4549, limit: 10000, pct: 45.49, ts: TS },
  { provider: "agy:requests", window: "1m", used: 1, limit: 10, pct: 10, ts: TS },
];
const TH = { enabled: true, warn_pct: 60, danger_pct: 85 };

test("quotaBoard renders AGY gemini and 3p with friendly labels and percentages, never used/10000", () => {
  const board = quotaBoard({ rows: AGY_ROWS, th: TH, stale: false, store: null });
  const text = board.textContent;
  assert.match(text, /Claude\/GPT · 5 horas/);
  assert.match(text, /Claude\/GPT · semanal/);
  assert.match(text, /Gemini · semanal/);
  assert.match(text, /Gemini 5 h/);
  assert.doesNotMatch(text, /10 mil/);
  assert.doesNotMatch(text, /4\.?296/);
  assert.doesNotMatch(text, /3p/);
});

test("quotaDetail renders AGY 5h window name and percent facts without used/10000", () => {
  const detail = quotaDetail({ rows: AGY_ROWS, th: TH, stale: false, agent: "agy" });
  const text = detail.textContent;
  assert.match(text, /janela de 5 horas/);
  assert.match(text, /Claude\/GPT · 5 horas/);
  assert.match(text, /Gemini · 5 horas/);
  assert.match(text, /janela de 5 horas · 100%/);
  assert.match(text, /janela de 5 horas · 43%/);
  assert.doesNotMatch(text, /10 mil/);
  assert.doesNotMatch(text, /10000/);
});
