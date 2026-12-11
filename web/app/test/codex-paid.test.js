import { test } from "node:test";
import assert from "node:assert/strict";
import { quotaRows } from "../lib/agents-view.js";

const quota = [
  { provider: "codex:tokens", window: "monthly", used: 364000, lim: 1000000 },
  { provider: "codex:requests", window: "monthly", used: 55, lim: 1000 },
  { provider: "claude:requests", window: "monthly", used: 10, lim: 100 },
  { provider: "codex:requests", window: "daily", used: 5, lim: 100 },
];

test("paid Codex: the local monthly cap is dropped, other agents and other windows stay", () => {
  const rows = quotaRows({ codex_paid: true, quota });
  assert.deepEqual(rows.map((r) => `${r.provider}/${r.window}`), ["claude:requests/monthly", "codex:requests/daily"]);
});

test("not paid (or unknown): every row stays", () => {
  assert.equal(quotaRows({ codex_paid: false, quota }).length, 4);
  assert.equal(quotaRows({ quota }).length, 4);
  assert.deepEqual(quotaRows(null), []);
});
