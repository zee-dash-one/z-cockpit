import { test } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";

installFakeDom();
globalThis.document.addEventListener = () => {};
const { compactAccountQuotas, quotaBoard, quotaDetail } = await import("../lib/quota-ui.js");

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
  assert.match(text, /Gemini 5h/);
  assert.match(text, /Gemini Semanal/);
  assert.match(text, /Outros · 5h: 100% \/ Semanal: 50%/);
  assert.doesNotMatch(text, /Claude\/GPT/);
  assert.doesNotMatch(text, /10 mil/);
  assert.doesNotMatch(text, /4\.?296/);
  assert.doesNotMatch(text, /3p/);
});

test("quotaDetail renders AGY 5h window name and percent facts without used/10000", () => {
  const detail = quotaDetail({ rows: AGY_ROWS, th: TH, stale: false, agent: "agy" });
  const text = detail.textContent;
  const order = ["Gemini 5h", "Claude/GPT 5h", "Gemini Semanal", "Claude/GPT Semanal"];
  for (const label of order) assert.ok(text.includes(label), label);
  assert.deepEqual([...order].sort((a, b) => text.indexOf(a) - text.indexOf(b)), order);
  assert.match(text, /100%/);
  assert.match(text, /43%/);
  assert.doesNotMatch(text, /10000/);
});

test("Claude account slots stay separate from local usage and Fable is disabled when absent", () => {
  const rows = [
    { provider: "claude:tokens", window: "weekly", used: 1000, limit: 1, pct: 100000, ts: TS },
    { provider: "claude:plan", window: "weekly", used: 2000, limit: 10000, pct: 20, ts: TS },
    { provider: "claude:plan", window: "5h", used: 3000, limit: 10000, pct: 30, ts: TS },
  ];
  const board = quotaBoard({ rows, th: TH, stale: false, store: null });
  assert.match(board.textContent, /Sessão · 5 horas.*30% utilizado.*70% disponível.*Todos os modelos · Semanal.*20% utilizado.*80% disponível/);
  assert.doesNotMatch(board.textContent, /Fable/);
  assert.match(board.textContent, /Métricas locais/);
  assert.match(board.textContent, /tokens semanal/);
});

test("Claude card shows official renewal, countdown and last update, and keeps local 609% out of the official bars", () => {
  const now = Date.parse("2026-12-22T19:25:00Z");
  const sessionReset = new Date(now + (2 * 3600 + 15 * 60) * 1000).toISOString();
  const weekReset = "2026-12-23T04:00:00Z";
  const rows = [
    { provider: "claude:tokens", window: "weekly", used: 3046965, limit: 500000, pct: 609.4, ts: "2026-12-22T19:20:00Z" },
    { provider: "claude:plan", window: "5h", used: 5100, limit: 10000, pct: 51, ts: "2026-12-22T19:20:00Z", reset_at: sessionReset },
    { provider: "claude:plan", window: "weekly", used: 8400, limit: 10000, pct: 84, ts: "2026-12-22T19:20:00Z", reset_at: weekReset },
  ];
  const board = quotaBoard({ rows, th: TH, stale: false, store: null, now });
  const text = board.textContent;
  assert.match(text, /Cota oficial/);
  assert.match(text, /51% utilizado · 49% disponível/);
  assert.match(text, /84% utilizado · 16% disponível/);
  assert.match(text, /faltam 2h15/);
  assert.match(text, /Renova:/);
  assert.match(text, /Métricas locais/);
  const official = text.split("Métricas locais")[0];
  assert.doesNotMatch(official, /609/);
  assert.match(text.split("Métricas locais")[1], /609/);
});

test("Claude card without official reading says unavailable and still lists local metrics apart", () => {
  const rows = [
    { provider: "claude:tokens", window: "weekly", used: 3046965, limit: 500000, pct: 609.4, ts: TS },
  ];
  const board = quotaBoard({ rows, th: TH, stale: false, store: null });
  assert.match(board.textContent, /Cota oficial/);
  assert.match(board.textContent, /indisponível|Sem medição/);
  assert.match(board.textContent, /Métricas locais/);
  const official = board.textContent.split("Métricas locais")[0];
  assert.doesNotMatch(official, /609/);
});

test("Claude detail keeps official bars above local metrics", () => {
  const now = Date.parse("2026-12-22T19:25:00Z");
  const rows = [
    { provider: "claude:tokens", window: "weekly", used: 3046965, limit: 500000, pct: 609.4, ts: TS },
    { provider: "claude:plan", window: "5h", used: 5100, limit: 10000, pct: 51, ts: TS, reset_at: "2026-12-22T21:40:00Z" },
    { provider: "claude:plan", window: "weekly", used: 8400, limit: 10000, pct: 84, ts: TS, reset_at: "2026-12-23T04:00:00Z" },
  ];
  const detail = quotaDetail({ rows, th: TH, stale: false, agent: "claude", now });
  const text = detail.textContent;
  assert.ok(text.indexOf("Sessão · 5 horas") < text.indexOf("Métricas locais"));
  assert.ok(text.indexOf("Todos os modelos · Semanal") < text.indexOf("Métricas locais"));
  assert.match(text, /51% utilizado · 49% disponível/);
  assert.doesNotMatch(text.split("Métricas locais")[0], /609/);
});

test("compact Claude keeps short 5h and Semanal labels in the bell", () => {
  const rows = [
    { provider: "claude:plan", window: "5h", used: 5100, limit: 10000, pct: 51, ts: TS },
    { provider: "claude:plan", window: "weekly", used: 8400, limit: 10000, pct: 84, ts: TS },
  ];
  const card = compactAccountQuotas("claude", rows, TH);
  assert.equal(card.textContent, "5hSemanal");
  assert.doesNotMatch(card.textContent, /Sessão|Todos os modelos/);
});

test("compact AGY shows both Gemini tracks and summarizes Claude/GPT as text", () => {
  const card = compactAccountQuotas("agy", AGY_ROWS, TH);
  assert.match(card.textContent, /^5hSemanalOutros · 5h: 100% \/ Semanal: 50%$/);
  const bars = card.children.filter((row) => row.children.length === 2).map((row) => row.children[1]);
  assert.equal(bars.length, 2);
  assert.equal(bars[0].getAttribute("aria-valuenow"), "42.96");
  assert.equal(bars[1].getAttribute("aria-valuenow"), "45.49");
});
