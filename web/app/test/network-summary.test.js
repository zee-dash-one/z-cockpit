import { test } from "node:test";
import assert from "node:assert/strict";
import { networkSummary, networkRows } from "../lib/network-summary.js";

const t = (id, label, ok, ms, f = 0, enabled = true) => ({ id, label, enabled, consecutive_failures: f, sample: { ok, latency_ms: ms } });

test("networkSummary: counts, average, slowest by name, failures; healthy gives no reasons", () => {
  const s = networkSummary({ state: "ok", level: "green", age_s: 40, targets: [t(1, "A", true, 10), t(2, "B", true, 210), t(3, "C", true, 5), t(4, "off", false, null, 9, false)] });
  assert.deepEqual([s.total, s.responding, s.avgMs, s.slowest, s.failures, s.ageS, s.why], [3, 3, 75, { label: "B", ms: 210 }, 0, 40, []]);
  assert.deepEqual(networkRows(s)[2], ["Mais lento", "B (210 ms)"]);
});

test("networkSummary: no targets, stale, failing and out of range give reasons; never zero for missing", () => {
  const none = networkSummary({ state: "unknown", targets: [] });
  assert.ok(none.why.includes("sem alvos cadastrados"));
  assert.deepEqual(networkRows(none).map((r) => r[1]), ["sem dado", "sem dado", "sem dado", "sem dado"]);
  const bad = networkSummary({ state: "stale", stale: true, targets: [t(1, "A", false, null, 3), t(2, "B", true, 20)] });
  assert.deepEqual([bad.responding, bad.failures, bad.avgMs], [1, 3, 20]);
  assert.ok(bad.why.includes("dado antigo") && bad.why.includes("alvo sem resposta"));
  assert.ok(networkSummary({ state: "ok", level: "yellow", targets: [t(1, "A", true, 900)] }).why.includes("algo fora da faixa"));
});
