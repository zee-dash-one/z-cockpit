import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..', 'src');
const orbitPath = join(SRC, 'components', 'orbit.css');
const orbit = () => readFileSync(orbitPath, 'utf8');
const meter = () => readFileSync(join(SRC, 'components', 'meter.css'), 'utf8');

/** Declarations of the first rule whose selector list contains `selector` exactly. */
function rule(css, selector) {
  const code = css.replace(/\/\*[\s\S]*?\*\//g, '');
  for (const m of code.matchAll(/(?<=^|[;{}])\s*([^;{}@][^;{}]*)\{([^{}]*)\}/g)) {
    if (m[1].split(',').map((s) => s.trim()).includes(selector)) return m[2];
  }
  return null;
}

test('orbit.css exists, is named z-orbit and lists the item in @shape', () => {
  assert.ok(existsSync(orbitPath), 'src/components/orbit.css is missing');
  const css = orbit();
  const shaped = [...css.matchAll(/\/\*\s*@shape:\s*([\s\S]*?)\*\//g)].flatMap((m) => m[1].split(',').map((s) => s.trim()));
  assert.ok(shaped.includes('.z-orbit__item'), `@shape has ${shaped}`);
  const code = css.replace(/\/\*[\s\S]*?\*\//g, '');
  for (const m of code.matchAll(/\.(z-[\w-]+)/g)) {
    assert.ok(m[1].startsWith('z-orbit') || m[1].startsWith('z-meter') || m[1].startsWith('z-btn'), `class ${m[1]}`);
  }
});

test('the core is a circle and the media is clipped round', () => {
  const css = orbit();
  const core = rule(css, '.z-orbit__core');
  assert.match(core, /border-radius:\s*50%/);
  assert.match(core, /overflow:\s*hidden/);
  assert.match(rule(css, '.z-orbit__media'), /object-fit:\s*cover/);
  assert.match(rule(css, '.z-orbit__media'), /border-radius:\s*50%/);
  assert.match(rule(css, '.z-orbit__scrim'), /background:[^;]*gradient\(/);
});

test('the selected item glows inside like a pressed button', () => {
  const css = orbit();
  const base = rule(css, '.z-orbit__item');
  assert.match(base, /--_inner:[^;]*inset 0 0 calc\(var\(--z-glow\)/);
  assert.match(base, /transition:[^;]*--z-glow var\(--z-glow-out\)/);
  const on = rule(css, '.z-orbit__item[aria-checked="true"]');
  assert.match(on, /--z-glow:\s*1\b/);
  assert.match(on, /transition:[^;]*--z-glow var\(--z-glow-in\)/);
  assert.match(css, /::after\s*\{[^}]*box-shadow:\s*var\(--_inner\)/);
});

test('infra bar colors come from state', () => {
  const css = orbit();
  assert.match(rule(css, '.z-orbit__bar[data-state="warn"]'), /var\(--z-warn\)/);
  assert.match(rule(css, '.z-orbit__bar[data-state="fail"]'), /var\(--z-fail\)/);
});

test('below the minimum width the list stacks and wires hide', () => {
  const css = orbit();
  const token = css.match(/--z-orbit-stack:\s*(\d+)px/);
  assert.ok(token, '--z-orbit-stack is not defined in px');
  const q = css.match(/@container\s*\(width\s*<\s*(\d+)px\)\s*\{([\s\S]*?\})\s*\}/);
  assert.ok(q, 'no @container (width < Npx) block');
  assert.equal(q[1], token[1], 'the query must use the same width as --z-orbit-stack');
  assert.match(q[2], /\.z-orbit__ring--wires\s*\{[^}]*display:\s*none/);
});

test('the host is a size container and the svg covers it', () => {
  const css = orbit();
  assert.match(rule(css, '.z-orbit'), /container-type:\s*inline-size/);
  const svg = rule(css, '.z-orbit__svg');
  assert.match(svg, /position:\s*absolute/);
  assert.match(svg, /pointer-events:\s*none/);
});

test('meter segments are configurable and the inline variant exists', () => {
  const css = meter().replace(/\/\*[\s\S]*?\*\//g, '');
  assert.ok(css.includes('var(--z-meter-segments, 30)'), 'meter.css does not read --z-meter-segments');
  assert.doesNotMatch(css, /[*/]\s*30\b/, 'a literal 30 is left in the segment math');
  assert.match(css, /\.z-meter--inline\b/);
});

test('the host readout is visually hidden and the item summary is visible', () => {
  const css = orbit();
  const readout = rule(css, '.z-orbit__readout');
  assert.ok(readout, '.z-orbit__readout has no rule');
  assert.match(readout, /position:\s*absolute/);
  assert.match(readout, /clip-path:\s*inset\(50%\)/);
  assert.match(readout, /width:\s*var\(--z-hair\)/);
  const summary = rule(css, '.z-orbit__summary');
  assert.ok(summary, '.z-orbit__summary has no rule');
  assert.doesNotMatch(summary, /clip-path|position:\s*absolute/);
  assert.match(summary, /grid-area:\s*summary/);
  assert.equal(rule(css, '.z-orbit__item .z-orbit__summary'), null, 'no override hack is left');
});

test('the item meter beats the inline meter by specificity, not by bundle order', () => {
  assert.ok(rule(orbit(), '.z-orbit__item .z-orbit__meter'));
  assert.equal(rule(orbit(), '.z-orbit__meter'), null);
});

test('inline meters keep the state ink and opacities come from tokens', () => {
  assert.match(meter(), /\.z-meter--inline:not\(\[data-state\]\) \.z-meter__state/);
  const code = orbit().replace(/\/\*[\s\S]*?\*\//g, '');
  assert.doesNotMatch(code, /opacity:\s*\.\d/);
});

test('the docs example carries a host readout with the real data', () => {
  const html = readFileSync(join(SRC, '..', 'docs', 'index.html'), 'utf8');
  assert.match(html, /<div class="z-orbit__readout">[^]*?UZStore[^]*?<\/div>/);
  assert.doesNotMatch(html, /<div class="z-orbit__summary"/);
});
