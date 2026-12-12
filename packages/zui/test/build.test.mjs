import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { build, LAYERS } from '../build.mjs';

const LAYER_LINE = '@layer zui.tokens, zui.base, zui.layout, zui.shape, zui.components, zui.utilities;';

async function fixture(files) {
  const root = await mkdtemp(join(tmpdir(), 'zui-'));
  const src = join(root, 'src');
  for (const [rel, body] of Object.entries(files)) {
    const p = join(src, rel);
    await mkdir(join(p, '..'), { recursive: true });
    await writeFile(p, body);
  }
  return { src, dist: join(root, 'dist') };
}

test('LAYERS keeps the documented order', () => {
  assert.deepEqual(LAYERS, ['tokens', 'base', 'layout', 'shape', 'components', 'utilities']);
});

test('build writes dist/zui.css starting with the layer statement', async () => {
  const dirs = await fixture({ 'tokens/space.css': ':root { --z-space-1: 4px; }\n' });
  await build(dirs);
  const css = await readFile(join(dirs.dist, 'zui.css'), 'utf8');
  const first = css.split('\n').find((l) => l.trim() !== '');
  assert.equal(first, LAYER_LINE);
});

test('each src file lands once, inside its folder layer, with its origin', async () => {
  const body = ':root { --z-space-1: 4px; }';
  const dirs = await fixture({ 'tokens/space.css': body + '\n' });
  const { css } = await build(dirs);
  const at = css.indexOf('@layer zui.tokens {');
  assert.ok(at >= 0, 'tokens layer block missing');
  const block = css.slice(at);
  assert.ok(block.includes('/* src/tokens/space.css */'));
  assert.ok(block.includes(body));
  assert.equal(css.split(body).length - 1, 1);
});

test('missing folders do not break the build', async () => {
  const dirs = await fixture({ 'tokens/a.css': ':root{}\n' });
  await assert.doesNotReject(build(dirs));
});

test('fonts are emitted apart from zui.css, with the font files', async () => {
  const dist = await mkdtemp(join(tmpdir(), 'zui-dist-'));
  const { css } = await build({ dist });
  const fonts = await readFile(join(dist, 'zui-fonts.css'), 'utf8');
  assert.ok(fonts.includes('@font-face'));
  assert.ok(!css.includes('@font-face'));
  await assert.doesNotReject(readFile(join(dist, 'fonts', 'plex-mono-400.woff2')));
  await assert.doesNotReject(readFile(join(dist, 'fonts', 'OFL-SpaceGrotesk.txt')));
});

test('grid has 12 columns, spans 1 to 12 and breakpoint spans', async () => {
  const dist = await mkdtemp(join(tmpdir(), 'zui-dist-'));
  const { css } = await build({ dist });
  assert.ok(css.includes('repeat(12, minmax(0, 1fr))'));
  for (let n = 1; n <= 12; n++) assert.ok(css.includes(`.z-col-${n} {`), `.z-col-${n}`);
  for (const c of ['.z-col-sm-12', '.z-col-md-6', '.z-col-lg-4', '.z-grid--auto', '.z-stack', '.z-cluster', '.z-container', '.z-gap-5']) {
    assert.ok(css.includes(c), c);
  }
});

test('grid breakpoints are 640, 960 and 1280px, mobile first', async () => {
  const dist = await mkdtemp(join(tmpdir(), 'zui-dist-'));
  const { css } = await build({ dist });
  for (const w of [640, 960, 1280]) assert.ok(css.includes(`@media (min-width: ${w}px)`), `${w}px`);
});

test('js goes to dist: zui.js at the root, the rest under components/', async () => {
  const dist = await mkdtemp(join(tmpdir(), 'zui-dist-'));
  await build({ dist });
  const runtime = await readFile(join(dist, 'zui.js'), 'utf8');
  assert.ok(runtime.includes('./components/${name}.js'), 'default loader must resolve components/<name>.js');
  assert.ok(!runtime.includes('shape-switch'), 'no fixed import of shape-switch');
  await assert.doesNotReject(readFile(join(dist, 'components', 'shape-switch.js')));
});

test('reduced motion zeroes the durations that every transition uses', async () => {
  const dist = await mkdtemp(join(tmpdir(), 'zui-dist-'));
  const { css } = await build({ dist });
  const m = css.match(/@media \(prefers-reduced-motion: reduce\)\s*\{\s*:root\s*\{([^}]*)\}/);
  assert.ok(m, 'reduced-motion block missing');
  for (const t of ['--z-dur-fast: 0ms', '--z-dur-med: 0ms', '--z-dur-slow: 0ms']) assert.ok(m[1].includes(t), t);
  assert.ok(css.includes('--z-k-tl var(--z-dur-fast) var(--z-ease)'), 'shape transition must use the token');
});

test('--z-gap does not inherit, so a nested layout keeps its own default', async () => {
  const dist = await mkdtemp(join(tmpdir(), 'zui-dist-'));
  const { css } = await build({ dist });
  assert.match(css, /@property --z-gap\s*\{[^}]*inherits:\s*false/);
});

test('12-track column gap is capped so 11 gaps never exceed the grid width', async () => {
  const dist = await mkdtemp(join(tmpdir(), 'zui-dist-'));
  const { css } = await build({ dist });
  assert.ok(css.includes('column-gap: min(var(--z-gap, var(--z-space-5)), var(--z-gap-cap))'),'grid uses the cap');
  assert.ok(css.includes('--z-gap-cap: calc(100% / 24)'));
});

test('zui-docs.css comes separately, in @layer zui.docs', async () => {
  const dirs = await fixture({
    'tokens/space.css': ':root { --z-space-1: 4px; }\n',
    'docs/states.css': '.z-btn.is-hover { opacity: 1; }\n',
  });
  const { css } = await build(dirs);
  const docs = await readFile(join(dirs.dist, 'zui-docs.css'), 'utf8');
  assert.ok(docs.includes('@layer zui.docs {'));
  assert.ok(docs.includes('.z-btn.is-hover'));
  assert.ok(!css.includes('zui.docs {'));
  assert.ok(!css.includes('is-hover'));
});

test('typographic roles exist', async () => {
  const dist = await mkdtemp(join(tmpdir(), 'zui-dist-'));
  const { css } = await build({ dist });
  const rule = (sel) => css.match(new RegExp(`\\${sel}\\s*\\{([^}]*)\\}`))?.[1] ?? '';
  assert.ok(rule('.z-text-display'));
  assert.ok(/font-variant-numeric:\s*tabular-nums/.test(rule('.z-text-metric')));
});
