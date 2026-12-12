import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const DOCS = join(dirname(fileURLToPath(import.meta.url)), '..', 'docs');

test('docs ship the orbit demo', () => {
  const data = JSON.parse(readFileSync(join(DOCS, 'orbit-demo.json'), 'utf8'));
  const active = data.items.filter((i) => i.active);
  const inactive = data.items.filter((i) => !i.active);
  assert.ok(active.length >= 3);
  assert.ok(inactive.length >= 2 && inactive.every((i) => i.updated));
  assert.ok(new Set(inactive.map((i) => i.updated)).size >= 2, 'different updated dates');
  assert.ok(data.infra.length >= 4);
  assert.ok(data.infra.some((r) => r.value >= 60 && r.value < 90), 'one warn');
  assert.ok(data.infra.some((r) => r.value >= 90), 'one fail');
  const html = readFileSync(join(DOCS, 'index.html'), 'utf8');
  assert.ok(html.includes('data-z="orbit"'));
  assert.ok(html.includes('orbit-demo.json'));
  assert.ok(html.includes('data-orbit-simulate'));
});
