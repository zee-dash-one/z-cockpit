import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile, mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..', 'src');
const strip = (css) => css.replace(/\/\*[\s\S]*?\*\//g, '');
const source = async (name) => strip(await readFile(join(SRC, 'components', `${name}.css`), 'utf8'));

async function distCss() {
  const { build } = await import('../build.mjs');
  const dir = await mkdtemp(join(tmpdir(), 'zui-fb-'));
  return (await build({ dist: dir })).css;
}

test('.z-meter shows its segments without JS: CSS from --z-value, state from data-state', async () => {
  const src = await source('meter');
  assert.ok(/\.z-meter__bar[^{]*\{[^}]*var\(--z-value[,)]/.test(src), 'the fill reads --z-value');
  assert.ok(!/<i|\bdocument\b/.test(src));
  for (const s of ['ok', 'warn', 'fail']) assert.ok(src.includes(`.z-meter[data-state="${s}"]`), `missing state ${s}`);
  for (const g of ['✓', '△', '×']) assert.ok(src.includes(g), `missing symbol ${g}`);
  assert.ok(src.includes('60%') && src.includes('85%'), 'limits at 60% and 85%');
});

test('.z-steps--chevrons draws its arrows with the shape engine (--z-pts-)', async () => {
  const src = await source('steps');
  assert.ok(/\.z-steps--chevrons[^{]*\{[^}]*var\(--z-pts-/.test(src), 'chevrons use --z-pts-*');
  const css = await distCss();
  const shape = css.slice(css.indexOf('@layer zui.shape {'), css.indexOf('@layer zui.components {'));
  assert.ok(/\.z-steps--chevrons \.z-steps__label[^{]*\{[^}]*--z-pts-tl/.test(shape), 'the chevron label gets the engine points');
  assert.ok(!shape.includes('.z-steps__dot'), 'the step dot never takes the corner shape');
});

test('.z-steps--chevrons packs the arrows by content with a small fixed gap', async () => {
  const src = await source('steps');
  const item = (src.match(/\.z-steps--chevrons \.z-steps__item\s*\{([^}]*)\}/) || [])[1] || '';
  assert.ok(/flex:\s*0 0 auto/.test(item), 'arrows do not stretch to equal widths');
  assert.ok(/margin-left:\s*calc\(var\(--z-steps-arrow\) \* -1 \+ var\(--z-steps-gap\)\)/.test(item), 'overlap = arrow minus the gap');
  assert.ok(/--z-steps-gap:\s*var\(--z-space-2\)/.test(src), 'the gap is a token');
});

test('.z-steps__dot is always a circle drawn like the timeline marker', async () => {
  const src = await source('steps');
  const rule = (sel) => (src.match(new RegExp(`${sel.replace(/[.[\]"=>()]/g, '\\$&')}\\s*\\{([^}]*)\\}`)) || [])[1] || '';
  const dot = rule('.z-steps__dot');
  assert.ok(/border-radius:\s*50%/.test(dot), 'round dot');
  assert.ok(/border:\s*calc\(var\(--z-hair\) \* 2\) solid color-mix\(in srgb, var\(--z-focus\) 50%, transparent\)/.test(dot), 'timeline ring');
  assert.ok(!/clip-path/.test(src.split('.z-steps--chevrons')[0]), 'no clip on the dot');
  assert.ok(src.includes('var(--z-marker-ring)') && src.includes('var(--z-marker-core)'), 'done uses the marker ring and core');
  assert.ok(/data-state="current"\][^{]*\.z-steps__dot[^{]*\{[^}]*border-color:\s*var\(--z-cold-white\)/.test(src), 'current has the cold-white ring');
});

test('.z-alert sits on z-panel--tone, has the four tones and no state class', async () => {
  const src = await source('alert');
  assert.ok(src.includes('.z-alert.z-panel--tone'), 'the alert rules out-rank the panel ones (alert.css loads first)');
  // ok, warn, fail and accent come from the panel tone; the alert adds info
  const panel = await source('panel');
  for (const t of ['ok', 'warn', 'fail', 'accent']) assert.ok(panel.includes(`.z-panel--tone[data-tone="${t}"]`), `panel lost tone ${t}`);
  assert.ok(src.includes('[data-tone="info"]'), 'missing tone info');
  for (const part of ['.z-alert__icon', '.z-alert__body', '.z-alert__title', '.z-alert__text', '.z-alert__actions']) assert.ok(src.includes(part), `missing ${part}`);
  assert.ok(!/\.is-|\.z-alert--leaving/.test(src));
});

test('.z-chip has status variants with a symbol next to the colour, and the small size', async () => {
  const src = await source('chip');
  for (const sel of ['.z-chip--ok', '.z-chip--warn', '.z-chip--fail', '.z-chip--info', '.z-chip--sm', '.z-chip__dot']) assert.ok(src.includes(sel), `missing ${sel}`);
  for (const g of ['✓', '△', '×']) assert.ok(src.includes(g), `missing symbol ${g}`);
});

test('z-progress, z-gauge and z-swatch enter the build', async () => {
  const css = await distCss();
  for (const sel of ['.z-progress', '.z-gauge__fill', '.z-gauge[data-tone', '.z-swatch__chip', '.z-swatch--tile', '.z-swatch-list']) assert.ok(css.includes(sel), `missing ${sel}`);
  assert.ok(/\.z-gauge__fill[^{]*\{[^}]*var\(--z-value\)/.test(css));
});

test('the swatch chip enters the shape and ring engines', async () => {
  const css = await distCss();
  const shape = css.slice(css.indexOf('@layer zui.shape {'), css.indexOf('@layer zui.components {'));
  assert.ok(/\.z-swatch__chip[^{]*\{[^}]*--z-clip:/.test(shape));
  assert.ok(/\.z-swatch__chip[^{]*\{[^}]*--z-ring-1:/.test(shape));
});

test('a hidden z-btn really is hidden (display:inline-flex would beat the UA [hidden] rule)', async () => {
  const css = await distCss();
  assert.ok(/\.z-btn\[hidden\]\s*\{[^}]*display:\s*none/.test(css));
});
