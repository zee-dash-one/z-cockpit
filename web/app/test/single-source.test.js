// Rule of the single source (.docs/fonte-unica.md): the list of agents lives in the registry (server/executors.py, served by
// GET api/executors). No screen module spells a list of agents, and no screen invents a limit.
import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const files = (dir) => readdirSync(join(ROOT, dir)).filter((f) => f.endsWith(".js")).map((f) => join(dir, f));
const SOURCES = [...files("lib"), ...files("views"), "app.js"];
const AGENTS = "claude|codex|gemini|opencode|agy|malice|grok";
const LIST = new RegExp(`["'](${AGENTS})["']\\s*,\\s*["'](${AGENTS})["']`);

test("no screen module spells a list of agents", () => {
  const bad = [];
  for (const f of SOURCES) readFileSync(join(ROOT, f), "utf8").split("\n").forEach((l, i) => { if (LIST.test(l)) bad.push(`${f}:${i + 1}: ${l.trim().slice(0, 80)}`); });
  assert.deepEqual(bad, []);
});

test("the quota screen never invents a limit or a use for an agent without data", () => {
  const src = readFileSync(join(ROOT, "views/infra.js"), "utf8");
  assert.ok(!/limit:\s*\d+/.test(src), "a number written as a limit");
  assert.ok(!src.includes("chamadas (9router)"));
});
