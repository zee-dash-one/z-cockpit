import { test } from 'node:test';
import assert from 'node:assert/strict';
import { lint } from '../tools/lint.mjs';
import { build } from '../build.mjs';
import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

test('prefix flags .btn and accepts .z-btn and decimals like .5', () => {
  const out = lint('.btn{} .z-btn{} a{opacity:.5}');
  assert.equal(out.length, 1);
  assert.equal(out[0].rule, 'prefix');
  assert.equal(out[0].selector, '.btn');
});

test('prefix ignores dots inside @media preludes and values', () => {
  assert.deepEqual(lint('@media (min-width: 40.5em) { .z-a { width: 1.5rem } }'), []);
});

test('spacing flags a raw px padding in components scope', () => {
  const bad = lint('.z-x{padding:18px}', { scope: 'components' });
  assert.equal(bad.length, 1);
  assert.equal(bad[0].rule, 'spacing');
  assert.deepEqual(lint('.z-x{padding: var(--z-space-4)}', { scope: 'components' }), []);
  assert.deepEqual(lint('.z-x{margin: 0 auto; gap: calc(var(--z-space-2) * 2)}', { scope: 'components' }), []);
});

test('spacing is not enforced in tokens scope', () => {
  assert.deepEqual(lint(':root{--z-space-1: 4px} .z-x{padding: 4px}', { scope: 'tokens' }), []);
});

test('built dist passes lint and carries the documented tokens', async () => {
  const dist = await mkdtemp(join(tmpdir(), 'zui-dist-'));
  const { css } = await build({ dist });
  assert.deepEqual(lint(css), []);
  for (const t of ['--z-fail: #d93526', '--z-dur-fast: 400ms', '--z-space-5: 20px', '--z-inset: var(--z-space-5)']) {
    assert.ok(css.includes(t), `missing ${t}`);
  }
});

test('spacing catches percentages, unknown units and uppercase', () => {
  for (const v of ['10%', '10% auto', '2dvh', '1cqi', '3PX', '1lh']) {
    assert.equal(lint(`.z-x{padding:${v}}`, { scope: 'components' }).length, 1, v);
  }
});

test('spacing checks declarations under a nested at-rule', () => {
  assert.equal(lint('.z-a{ @media (min-width: 1px) { padding: 18px } }', { scope: 'components' }).length, 1);
});

test('spacing rejects raw fallbacks and non-zui variables', () => {
  assert.equal(lint('.z-x{padding: var(--z-x, 18px)}', { scope: 'components' }).length, 1);
  assert.equal(lint('.z-x{padding: var(--my-pad)}', { scope: 'components' }).length, 1);
  assert.deepEqual(lint('.z-x{gap: var(--z-gap, var(--z-space-5))}', { scope: 'components' }), []);
});

test('spacing checks --z-gap declarations and grid-gap', () => {
  assert.equal(lint('.z-x{--z-gap: 18px}', { scope: 'utilities' }).length, 1);
  assert.deepEqual(lint('.z-x{--z-gap: var(--z-space-4)}', { scope: 'utilities' }), []);
  assert.equal(lint('.z-x{grid-gap: 18px}', { scope: 'components' }).length, 1);
});

test('color flags #fff, rgba() and a gradient with rgba in components', () => {
  for (const decl of ['color: #fff', 'background: rgba(0, 0, 0, .5)', 'background: linear-gradient(90deg, rgba(0,0,0,.2), var(--z-bg))', 'color: hsl(10 20% 30%)']) {
    const out = lint(`.z-x{${decl}}`, { scope: 'components' });
    assert.equal(out.length, 1, decl);
    assert.equal(out[0].rule, 'color');
  }
  assert.deepEqual(lint('.z-x{color: var(--z-accent)}', { scope: 'components' }), []);
  assert.deepEqual(lint('.z-x{background: color-mix(in srgb, var(--z-accent) 50%, transparent)}', { scope: 'components' }), []);
  assert.deepEqual(lint('.z-x{border-color: currentColor}', { scope: 'components' }), []);
});

test('color is not enforced in tokens scope', () => {
  assert.deepEqual(lint(':root{--z-fail: #d93526}', { scope: 'tokens' }), []);
});

test('motion flags a loose time in transition and animation', () => {
  for (const decl of ['transition: opacity 200ms', 'transition-duration: .2s', 'animation: spin 1s linear', 'animation-duration: 300ms']) {
    const out = lint(`.z-x{${decl}}`, { scope: 'components' });
    assert.equal(out.length, 1, decl);
    assert.equal(out[0].rule, 'motion');
  }
  assert.deepEqual(lint('.z-x{transition: opacity var(--z-dur-fast) var(--z-ease)}', { scope: 'components' }), []);
  assert.deepEqual(lint('.z-x{transition: none; animation-duration: 0s; transition-duration: 0ms}', { scope: 'components' }), []);
});

test('color flags a URL-encoded hex inside url() but not a fragment or a plain url', () => {
  const bad = ".z-x{background: url(\"data:image/svg+xml,%3Csvg stroke='%239a97ad'%3E%3C/svg%3E\") center / 16px no-repeat}";
  const out = lint(bad, { scope: 'components' });
  assert.equal(out.length, 1);
  assert.equal(out[0].rule, 'color');
  assert.deepEqual(lint('.z-x{mask-image: url("data:image/svg+xml,%3Csvg stroke=\'black\'%3E%3C/svg%3E")}', { scope: 'components' }), []);
  assert.deepEqual(lint('.z-x{fill: url(#grad)}', { scope: 'components' }), []);
});
