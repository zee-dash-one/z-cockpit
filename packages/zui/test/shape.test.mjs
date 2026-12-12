import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { cornerFactors, points, shapeCss } from '../tools/shape.mjs';
import { build } from '../build.mjs';

const near = (a, b) => Math.abs(a - b) < 1e-3;

test('the middle point of a round corner sits on the arc', () => {
  const f = cornerFactors(2);
  assert.ok(near(f.lx + f.dx, 0.2929));
  assert.ok(near(f.ly + f.dy, 0.2929));
});

test('a chamfer corner keeps its points on the chord', () => {
  for (let i = 0; i <= 4; i++) {
    const f = cornerFactors(i);
    assert.ok(near(f.lx + f.ly, 1));
  }
});

test('points returns 20 points; the first TL point is (offset, offset + size)', () => {
  const size = 'var(--z-e)';
  const p = points({ tl: size, tr: size, br: size, bl: size }, '0px');
  assert.equal(p.length, 20);
  assert.ok(p[0].startsWith('calc(0px + var(--z-e) * (0)) calc(0px + var(--z-e) * (1))'), p[0]);
  assert.ok(p[5].startsWith('calc(100% - 0px - var(--z-e) * (1'), p[5]);
});

test('shapeCss declares the clip tokens on the marked selectors', () => {
  const css = shapeCss(['.z-shape'], ['.z-ring']);
  assert.ok(css.includes('.z-shape {'));
  assert.ok(css.includes('--z-clip: polygon('));
  assert.ok(css.includes('--z-clip-fill: polygon('));
  assert.ok(css.includes('--z-pts-tl:'));
  assert.ok(css.includes('.z-ring {'));
  assert.ok(css.includes('--z-ring-1: polygon(evenodd,'));
  assert.ok(css.includes('--z-ring-2: polygon(evenodd,'));
});

test('build collects @shape and @ring markers into the shape layer', async () => {
  const root = await mkdtemp(join(tmpdir(), 'zui-'));
  await mkdir(join(root, 'src', 'components'), { recursive: true });
  await writeFile(join(root, 'src', 'components', 'demo.css'),
    '/* @shape: .z-demo, .z-demo::before */\n/* @ring: .z-demo::before */\n.z-demo { --z-corner: 4px; clip-path: var(--z-clip); }\n');
  const { css } = await build({ src: join(root, 'src'), dist: join(root, 'dist') });
  const layer = css.slice(css.indexOf('@layer zui.shape {'));
  assert.ok(css.includes('@layer zui.shape {'), 'shape layer missing');
  assert.ok(layer.includes('.z-demo, .z-demo::before {'));
  assert.ok(layer.includes('--z-ring-1'));
});
