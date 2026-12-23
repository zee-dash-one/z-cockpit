// Every named import between local modules must exist: one wrong name makes the browser reject the whole page.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join, resolve } from "node:path";

const APP = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const files = ["", "views", "lib"].flatMap((d) => readdirSync(join(APP, d)).filter((f) => f.endsWith(".js")).map((f) => join(APP, d, f)));
const exportsOf = (src) => new Set([
  ...[...src.matchAll(/^export\s+(?:async\s+)?(?:function\*?|const|let|class)\s+([\w$]+)/gm)].map((m) => m[1]),
  ...[...src.matchAll(/^export\s*\{([^}]*)\}/gm)].flatMap((m) => m[1].split(",").map((x) => x.trim().split(/\s+as\s+/).pop()).filter(Boolean)),
]);

test("named imports of local modules exist in the imported file", () => {
  const broken = [];
  for (const file of files) {
    for (const m of readFileSync(file, "utf8").matchAll(/^import\s*\{([^}]*)\}\s*from\s*["'](\.[^"']+)["']/gm)) {
      const target = resolve(dirname(file), m[2]);
      const have = exportsOf(readFileSync(target, "utf8"));
      for (const name of m[1].split(",").map((x) => x.trim().split(/\s+as\s+/)[0]).filter(Boolean)) {
        if (!have.has(name)) broken.push(`${file.slice(APP.length + 1)}: ${name} <- ${m[2]}`);
      }
    }
  }
  assert.deepEqual(broken, []);
});

test("a view that calls parseTs still imports it", () => {
  const src = readFileSync(join(APP, "views", "agentes.js"), "utf8");
  if (/\bparseTs\s*\(/.test(src)) {
    assert.match(src, /import\s*\{[^}]*\bparseTs\b[^}]*\}\s*from\s*["']\.\.\/lib\/format\.js["']/);
  }
});
