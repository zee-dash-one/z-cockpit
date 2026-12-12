import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdir, readFile, mkdtemp, writeFile } from 'node:fs/promises';
import { readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..', 'src');

function stripComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, '');
}

function markerList(text, name) {
  const out = [];
  for (const m of text.matchAll(new RegExp(`/\\*\\s*@${name}:\\s*([\\s\\S]*?)\\*/`, 'g'))) {
    out.push(...m[1].split(',').map((s) => s.trim()).filter(Boolean));
  }
  return out;
}

/** Contract of one component file; returns the list of violations. */
function checkComponent(file, text) {
  const errors = [];
  const stem = file.replace(/\.css$/, '');
  const code = stripComments(text);
  if (/var\(--z-(clip|clip-fill|pts-)/.test(code)) {
    const own = new RegExp(`\\.z-${stem}(?![\\w-])|\\.z-${stem}(__|--)`);
    if (!markerList(text, 'shape').some((s) => own.test(s))) {
      errors.push(`${file}: uses the shape engine without an @shape marker for its own selector`);
    }
  }
  if (/var\(--z-ring-/.test(code) && !markerList(text, 'ring').length) {
    errors.push(`${file}: uses var(--z-ring-*) without an @ring marker`);
  }
  // prelude of each rule: text before "{" after the last ";", "{" or "}"
  for (const m of code.matchAll(/(?:^|[;{}])\s*([^;{}@][^;{}]*)\{/g)) {
    // each selector of the list is judged by its last compound: ".z-field .z-input" belongs to the last block
    for (const sel of m[1].replace(/\([^()]*\)/g, '').split(',')) {
      const last = sel.trim().split(/[\s>+~]+/).pop();
      for (const c of last.matchAll(/\.(z-[\w-]+)/g)) {
        const cls = c[1];
        if (cls.includes('__') || cls.slice(2).includes('--')) continue;
        if (cls !== `z-${stem}` && !cls.startsWith(`z-${stem}-`)) errors.push(`${file}: block .${cls} does not start with z-${stem}`);
      }
    }
  }
  if (/\.is-[\w-]+/.test(code)) errors.push(`${file}: state class is-* outside src/docs`);
  return errors;
}

async function check(dir) {
  const errors = [];
  let names = [];
  try {
    names = (await readdir(dir)).filter((f) => f.endsWith('.css'));
  } catch (err) {
    if (err.code !== 'ENOENT') throw err;
  }
  for (const f of names) errors.push(...checkComponent(f, await readFile(join(dir, f), 'utf8')));
  return errors;
}

test('every src/components/*.css follows the contract', async () => {
  assert.deepEqual(await check(join(SRC, 'components')), []);
});

test('a fixture that uses var(--z-clip) without a marker fails', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'zui-comp-'));
  await writeFile(join(dir, 'btn.css'), '.z-btn { clip-path: var(--z-clip); }\n');
  const errors = await check(dir);
  assert.equal(errors.length, 1);
  assert.match(errors[0], /@shape/);
});

test('fixtures with a marker, a wrong prefix, an is-* class or a missing @ring are judged', () => {
  const ok = checkComponent('btn.css', '/* @shape: .z-btn */\n.z-btn { clip-path: var(--z-clip); } .z-btn__icon{} .z-btn--primary{} .z-btn-group{}');
  assert.deepEqual(ok, []);
  assert.equal(checkComponent('btn.css', '.z-chip { color: var(--z-text) }').length, 1);
  assert.equal(checkComponent('btn.css', '.z-btn.is-hover { color: var(--z-text) }').length, 1);
  assert.equal(checkComponent('btn.css', '.z-btn { box-shadow: var(--z-ring-1) }').length, 1);
});

test('the contract judges a cross-block selector by its last compound', () => {
  const ok = '.z-field[data-state="ok"] .z-input { color: var(--z-ok); } .z-field > .z-input:has(input:focus-visible) { color: var(--z-text); }';
  assert.deepEqual(checkComponent('input.css', ok), []);
  assert.equal(checkComponent('input.css', '.z-input .z-chip { color: var(--z-ok); }').length, 1);
});

async function distCss() {
  const { build } = await import('../build.mjs');
  const dir = await mkdtemp(join(tmpdir(), 'zui-dist-'));
  return (await build({ dist: dir })).css;
}

test('z-btn has the variants and sizes', async () => {
  const css = await distCss();
  for (const sel of ['.z-btn--primary', '.z-btn--ghost', '.z-btn--danger', '.z-btn--link', '.z-btn--cut', '.z-btn--sm', '.z-btn--lg', '.z-btn--icon', '.z-btn--block', '.z-btn-group']) {
    assert.ok(css.includes(sel), `missing ${sel}`);
  }
});

test('z-btn state comes from ARIA, never from a class', async () => {
  const css = await distCss();
  assert.ok(css.includes('.z-btn[aria-pressed="true"]'));
  assert.ok(css.includes('.z-btn[aria-busy="true"]'));
  assert.ok(!css.includes('.z-btn.is-'));
  assert.ok(!css.includes('.z-btn.active'));
});

test('a pressed z-btn is marked by an even inner glow, not a one-sided gradient', async () => {
  const src = (await readFile(join(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'components', 'btn.css'), 'utf8')).replace(/\/\*[\s\S]*?\*\//g, '');
  const pressed = (src.match(/\.z-btn\[aria-pressed="true"\]\s*\{([^}]*)\}/) || [])[1] || '';
  assert.ok(!/linear-gradient\(90deg/.test(pressed), 'no left-to-right gradient: it reads as a border on one side');
  assert.ok(/--z-glow:\s*1/.test(pressed) && /--z-glow var\(--z-glow-in\)/.test(pressed), 'glow comes in like the hover/focus glow');
  assert.ok(/\.z-btn\[aria-pressed\]\s*\{[^}]*--z-glow var\(--z-glow-out\)/.test(src), 'and fades out when released');
  assert.ok(/inset 0 0 calc\(var\(--z-glow\)/.test(src), 'the glow is an inset shadow scaled by --z-glow');
  assert.ok(/\.z-btn-group > \.z-btn\s*\{[^}]*box-shadow:\s*var\(--_inner/.test(src), 'in a group the segment itself carries it');
});

test('segments in a z-btn-group have no dividers and no border ring the glow cannot reach', async () => {
  const src = (await readFile(join(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'components', 'btn.css'), 'utf8')).replace(/\/\*[\s\S]*?\*\//g, '');
  assert.ok(!/\.z-btn-group > \.z-btn \+ \.z-btn/.test(src), 'no divider between segments');
  assert.ok(/\.z-btn-group > \.z-btn\s*\{[^}]*border:\s*0/.test(src), 'segments drop the transparent border');
});

test('z-btn enters the shape and ring engines', async () => {
  const css = await distCss();
  const shape = css.slice(css.indexOf('@layer zui.shape {'), css.indexOf('@layer zui.components {'));
  const blocks = shape.match(/[^{}]+\{[^{}]*--z-clip:[^}]*\}|[^{}]+\{[^{}]*--z-ring-1:[^}]*\}/g) ?? [];
  assert.equal(blocks.filter((b) => /\.z-btn(?![\w-])/.test(b.split('{')[0])).length, 2);
});

test('z-input and z-textarea react to focus, invalid, disabled and read-only through :has()', async () => {
  const css = await distCss();
  for (const [block, field] of [['.z-input', 'input'], ['.z-textarea', 'textarea']]) {
    for (const state of [`${field}:focus-visible`, `${field}[aria-invalid="true"]`, `${field}:disabled`, `${field}[readonly]`]) {
      assert.ok(css.includes(`${block}:has(${state})`), `missing ${block}:has(${state})`);
    }
  }
  assert.ok(css.includes('.z-field[data-state="ok"]'));
  assert.ok(css.includes('.z-field__label') && css.includes('.z-field__hint') && css.includes('.z-field__error'));
});

test('field hint is micro-sized and secondary-colored, like the shell .hint', async () => {
  const css = await distCss();
  const rule = css.match(/\.z-field__hint\s*\{[^}]*\}/)[0];
  assert.ok(rule.includes('font-size: var(--z-fs-micro)'), rule);
  assert.ok(rule.includes('color: var(--z-text-2)'), rule);
});

test('field tokens are defined and the input ring uses them', async () => {
  const css = await distCss();
  for (const t of ['--z-control-fill', '--z-control-line', '--z-control-line-hover', '--z-control-line-hot', '--z-control-line-fail', '--z-control-line-ok', '--z-control-line-flat', '--z-control-bg', '--z-control-border']) {
    assert.match(css, new RegExp(`${t}:`), `${t} not defined`);
  }
  assert.ok(css.includes('var(--z-control-line-fail)'));
});

test('z-input and z-textarea enter the shape and ring engines', async () => {
  const css = await distCss();
  const shape = css.slice(css.indexOf('@layer zui.shape {'), css.indexOf('@layer zui.components {'));
  const blocks = shape.match(/[^{}]+\{[^{}]*--z-clip:[^}]*\}|[^{}]+\{[^{}]*--z-ring-1:[^}]*\}/g) ?? [];
  for (const b of ['z-input', 'z-textarea']) {
    assert.equal(blocks.filter((x) => new RegExp(`\\.${b}(?![\\w-])`).test(x.split('{')[0])).length, 2, b);
  }
});

test('field lines fade through registered numbers and the pickers use masks, not colored URLs', async () => {
  const css = await distCss();
  assert.ok(css.includes('@property --z-line-hot') && css.includes('@property --z-line-hover'));
  assert.equal((css.match(/background: var\(--_f\), var\(--_h\), var\(--_line\)/g) ?? []).length, 2);
  assert.ok(css.includes('mask:') && css.includes('background: var(--z-control-icon)'));
  assert.ok(!/url\([^)]*%23/i.test(css));
  assert.ok(css.includes('min-height: calc(var(--z-space-12) * 2)'));
});

test('z-option: active takes the pick band, selected takes the band, both by attribute', async () => {
  const css = await distCss();
  assert.ok(css.includes('.z-option[data-active]') && css.includes('.z-option[aria-selected="true"]'));
  assert.ok(/\.z-option\[aria-selected="true"\] \{[^}]*var\(--z-band\)/.test(css));
  assert.ok(/\.z-option\[data-active\] \{[^}]*var\(--z-pick\)[^}]*var\(--z-pick-ink\)/.test(css));
  assert.ok(css.includes('.z-option[aria-disabled="true"]'));
  for (const sel of ['.z-option--check', '.z-option--grouped', '.z-option--enter', '.z-option-group', '.z-option__meta']) assert.ok(css.includes(sel), `missing ${sel}`);
  assert.ok(!/\.z-option\.is-|\.z-option\.active|\.z-option\[data-chosen/.test(css));
});

test('select, combobox and multiselect read their state through :has() on the host, not through classes', async () => {
  const css = await distCss();
  for (const needle of [
    '.z-select:has(select:focus-visible', '.z-select__trigger[aria-expanded="true"]', 'select[aria-invalid="true"]', '.z-select:has(select:disabled',
    '.z-multiselect:has(.z-multiselect__list:focus', '.z-multiselect__list[aria-disabled="true"]',
    '.z-combobox:has(> input[aria-expanded="true"])',
  ]) assert.ok(css.includes(needle), `missing ${needle}`);
  assert.ok(!/\.z-(select|combobox|multiselect)[\w_-]*\.(is-|open|active)/.test(css));
});

test('the popup panels are z-panels with their own colors, and lift their host above the fields that follow', async () => {
  const css = await distCss();
  const rule = (sel) => rulesWith(css, sel);
  for (const b of ['.z-select__panel', '.z-combobox__panel']) {
    assert.ok(/--z-panel-line: var\(--z-popup-line\)/.test(rule(b)) && /--z-panel-fill: var\(--z-popup-fill\)/.test(rule(b)), `${b} swaps the panel colors`);
    assert.ok(/--_corner:/.test(rule(b)), `${b} sets its corner`);
    assert.ok(!/clip-path: var\(--z-ring/.test(rule(b)), `${b} draws no ring of its own`);
  }
  for (const js of ['select', 'combobox']) {
    const src = readFileSync(join(SRC, 'js', `${js}.js`), 'utf8');
    assert.ok(src.includes(`'z-panel z-${js}__panel'`), `${js}.js builds the panel with z-panel`);
  }
  const shape = css.slice(css.indexOf('@layer zui.shape {'), css.indexOf('@layer zui.components {'));
  const blocks = shape.match(/[^{}]+\{[^{}]*--z-clip:[^}]*\}|[^{}]+\{[^{}]*--z-ring-1:[^}]*\}/g) ?? [];
  assert.ok(blocks.some((x) => x.split('{')[0].includes('.z-multiselect__list')));
  assert.ok(css.includes('z-index: var(--z-layer-popup)') && css.includes('--z-layer-popup: 30'));
  assert.ok(css.includes('.z-select__panel[data-placement="up"]'));
});

test('popup motion uses the duration tokens and the chevron is a mask over a token color', async () => {
  const css = await distCss();
  assert.ok(css.includes('animation: z-pop-in var(--z-dur-fast) var(--z-ease)'));
  assert.ok(css.includes('--z-glyph-chevron: url('));
  assert.ok(css.includes('mask: var(--z-glyph-chevron)'));
  assert.ok(!/url\([^)]*%23/i.test(css));
});

test('the native select behind select and multiselect stays in layout, visually hidden (required validation needs it)', async () => {
  const css = await distCss();
  assert.ok(/\.z-select > select\[data-z-native\][^{]*\{[^}]*opacity: 0[^}]*pointer-events: none/.test(css));
  assert.ok(!/select\[data-z-native\][^{]*\{[^}]*display: none/.test(css));
});

// ---- Task 5: marks and values ----

/** Every rule of the css whose selector list mentions `needle`, joined (selector + body). */
function rulesWith(css, needle) {
  return (css.match(/[^{}]+\{[^{}]*\}/g) ?? []).filter((r) => r.split('{')[0].includes(needle)).join('\n');
}

test('z-switch is an input[role="switch"] and reads checked and disabled from it', async () => {
  const css = await distCss();
  for (const needle of ['.z-switch > input[role="switch"]', '.z-switch > input[role="switch"]:checked', '.z-switch:has(> input[role="switch"]:disabled)', '.z-switch > input:focus-visible']) {
    assert.ok(css.includes(needle), `missing ${needle}`);
  }
});

test('check, radio and switch boxes stay round whatever the page shape is', async () => {
  const src = readFileSync(join(SRC, 'components', 'check.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
  const rule = (src.match(/\.z-check > input, \.z-radio > input, \.z-switch > input\s*\{([^}]*)\}/) || [])[1] || '';
  for (const k of ['tl', 'tr', 'br', 'bl']) assert.ok(new RegExp(`--z-k-${k}:\\s*1;`).test(rule), `--z-k-${k} pinned to 1`);
  assert.ok(/--z-corner-scale:\s*1;/.test(rule), 'square page shape does not flatten them');
});

test('z-check covers checked, indeterminate, disabled and focus-visible; z-radio covers checked, disabled and focus-visible', async () => {
  const css = await distCss();
  for (const s of [':checked', ':indeterminate', ':disabled', ':focus-visible']) assert.ok(css.includes(`.z-check > input${s}`), `z-check ${s}`);
  for (const s of [':checked', ':disabled', ':focus-visible']) assert.ok(css.includes(`.z-radio > input${s}`), `z-radio ${s}`);
  assert.ok(css.includes('.z-check:has(> input:indeterminate)'), 'the dash mark');
  assert.ok(!/\.z-(check|radio|switch)[^{]*\.(is-|checked|active)/.test(css));
});

test('check, radio and switch boxes enter the shape and ring engines', async () => {
  const css = await distCss();
  const shape = css.slice(css.indexOf('@layer zui.shape {'), css.indexOf('@layer zui.components {'));
  for (const b of ['.z-check > input', '.z-radio > input', '.z-switch > input']) {
    assert.ok(rulesWith(shape, b).includes('--z-clip:'), `${b} clip`);
    assert.ok(rulesWith(shape, b).includes('--z-ring-1:'), `${b} ring`);
  }
});

test('z-range exposes --z-fill and --z-ticks and styles both engines thumbs; z-stepper and z-color and z-file exist', async () => {
  const css = await distCss();
  for (const needle of ['var(--z-fill)', 'var(--z-ticks)', '.z-range::-webkit-slider-thumb', '.z-range::-moz-range-thumb', '.z-range::-moz-range-progress', '.z-stepper__btn--minus', '.z-stepper__btn--plus', '.z-color', '.z-file__btn', '.z-file__name']) {
    assert.ok(css.includes(needle), `missing ${needle}`);
  }
});

test('marks and glyphs are masks over token colors, with no color in a URL', async () => {
  const css = await distCss();
  assert.ok(css.includes('--z-glyph-check: url(') && css.includes('mask: var(--z-glyph-check)'));
  assert.ok(css.includes('mask: var(--z-glyph-upload)'));
  assert.ok(!/url\([^)]*%23/i.test(css));
});

// ---- Task 6: panel ----

test('z-panel has head, body, foot and the frame, tone and sm variants', async () => {
  const css = await distCss();
  for (const sel of ['.z-panel__head', '.z-panel__body', '.z-panel__foot', '.z-panel__title', '.z-panel__meta', '.z-panel--frame', '.z-panel--tone', '.z-panel--sm']) {
    assert.ok(css.includes(sel), `missing ${sel}`);
  }
  for (const tone of ['ok', 'warn', 'fail', 'accent']) assert.ok(css.includes(`.z-panel--tone[data-tone="${tone}"]`), `tone ${tone}`);
  assert.ok(css.includes('var(--z-panel-tone)'));
  assert.ok(/\.z-panel--sm \{[^}]*--z-corner: var\(--z-corner-panel-sm\)/.test(css));
  assert.match(css, /--z-corner-panel: 14px/);
  assert.match(css, /--z-corner-panel-sm: 8px/);
});

test('z-panel enters the shape and ring engines', async () => {
  const css = await distCss();
  const shape = css.slice(css.indexOf('@layer zui.shape {'), css.indexOf('@layer zui.components {'));
  const blocks = shape.match(/[^{}]+\{[^{}]*--z-clip:[^}]*\}|[^{}]+\{[^{}]*--z-ring-1:[^}]*\}/g) ?? [];
  assert.equal(blocks.filter((b) => /\.z-panel(?![\w-])/.test(b.split('{')[0])).length, 2);
});

test('a fieldset panel floats its legend as the head and keeps the gap to the first item as padding', async () => {
  const css = await distCss();
  assert.ok(/\.z-panel > legend\.z-panel__head \{[^}]*float: left/.test(css));
  assert.ok(/fieldset\.z-panel > legend \+ \* \{[^}]*clear: both[^}]*padding-top: var\(--z-space-4\)/.test(css));
  assert.ok(/\.z-panel__head \+ \.z-panel__body \{[^}]*padding-top: var\(--z-space-4\)/.test(css));
});

test('panel spacing comes from the inset token; dividers keep the inset on both sides', async () => {
  const css = await distCss();
  assert.ok(/\.z-panel__body \{[^}]*padding: var\(--z-inset\)/.test(css));
  assert.ok(/\.z-panel__head \{[^}]*var\(--z-inset\) 100% \/ calc\(100% - 2 \* var\(--z-inset\)\)/.test(css));
  assert.ok(/\.z-panel__foot \{[^}]*var\(--z-inset\) 0 \/ calc\(100% - 2 \* var\(--z-inset\)\)/.test(css));
});

test('the frame marks are gradients over tokens, not colored URLs', async () => {
  const css = await distCss();
  const frame = rulesWith(css, '.z-panel--frame');
  assert.ok(frame.includes('radial-gradient') && frame.includes('linear-gradient(to bottom right'));
  assert.ok(!/url\(/.test(frame));
});

// ---- Task 7: list ----

test('z-list has its seven variants and the item parts', async () => {
  const css = await distCss();
  for (const sel of ['.z-list--ordered', '.z-list--bullet', '.z-list--compact', '.z-list--actions', '.z-list--tree', '.z-list--timeline', '.z-list--kv',
    '.z-list__item', '.z-list__title', '.z-list__meta', '.z-list__actions', '.z-list__toggle', '.z-list__icon', '.z-list__marker']) {
    assert.ok(css.includes(sel), `missing ${sel}`);
  }
  for (const s of ['done', 'current', 'todo']) assert.ok(css.includes(`.z-list__marker`) && css.includes(`data-state="${s}"`), s);
});

test('the timeline marker is always circular: border-radius 50%, never the shape engine', async () => {
  const css = await distCss();
  const marker = rulesWith(css, '.z-list__marker');
  assert.ok(/border-radius: 50%/.test(marker));
  assert.ok(!/--z-clip|--z-ring|--z-pts-/.test(marker), 'no shape engine on the marker');
  const list = readFileSync(join(SRC, 'components', 'list.css'), 'utf8');
  assert.ok(!/@shape:[^*]*marker/.test(list), 'the marker is not in the @shape marker');
});

test('list state comes from ARIA and attributes; no state classes', async () => {
  const css = await distCss();
  for (const needle of ['.z-list__item[aria-selected="true"]', '.z-list--actions > .z-list__item[aria-current="true"]', '.z-list__item[aria-expanded="true"]', '.z-list--compact > .z-list__item[data-on]']) {
    assert.ok(css.includes(needle), `missing ${needle}`);
  }
  assert.ok(!/\.z-list[^{]*\.(is-|selected|active|open)/.test(css));
});

// ---- Task 8: navigation ----

function shapeBlocks(css) {
  const shape = css.slice(css.indexOf('@layer zui.shape {'), css.indexOf('@layer zui.components {'));
  return shape.match(/[^{}]+\{[^{}]*--z-clip:[^}]*\}|[^{}]+\{[^{}]*--z-ring-1:[^}]*\}/g) ?? [];
}

test('z-tabs has the list, tab and panel; the selected tab and the hidden panel read ARIA and attributes', async () => {
  const css = await distCss();
  for (const needle of ['.z-tabs__tab', '.z-tabs__panel', '.z-tabs__tab[aria-selected="true"]', '.z-tabs__tab:hover:not([aria-selected="true"])', '.z-tabs__tab:focus-visible']) {
    assert.ok(css.includes(needle), `missing ${needle}`);
  }
  assert.ok(/\.z-tabs__panel\[hidden\] \{[^}]*display: none/.test(css), 'a layout class on the panel cannot defeat hidden');
  assert.ok(!/\.z-tabs[^{]*\.(is-|active|selected)/.test(css));
});

test('the tab corners follow the shape: top corners from the engine points, no fixed radius', async () => {
  const css = await distCss();
  const tab = rulesWith(css, '.z-tabs__tab');
  assert.ok(/polygon\(var\(--z-pts-tl\), var\(--z-pts-tr\), 100% 100%, 0 100%\)/.test(tab));
  assert.ok(!/border-radius:\s*[1-9]/.test(tab));
  assert.ok(shapeBlocks(css).some((b) => b.split('{')[0].includes('.z-tabs__tab')));
});

test('z-pagination has the compact size, the item parts and enters the shape and ring engines', async () => {
  const css = await distCss();
  for (const sel of ['.z-pagination--sm', '.z-pagination__item', '.z-pagination__btn', '.z-pagination__gap', '.z-pagination__btn[aria-current="page"]', '.z-pagination__btn:disabled', '.z-pagination__btn:focus-visible']) {
    assert.ok(css.includes(sel), `missing ${sel}`);
  }
  const blocks = shapeBlocks(css);
  for (const b of ['.z-pagination', '.z-pagination__btn']) {
    assert.equal(blocks.filter((x) => new RegExp(`${b}(?![\w-])`).test(x.split('{')[0])).length, 2, b);
  }
  assert.ok(!/\.z-pagination[^{]*\.(is-|active|current)/.test(css));
});

test('z-accordion items are z-panels opened by the native details[open]; the chevron is a mask over a token color', async () => {
  const css = await distCss();
  for (const sel of ['.z-accordion__item[open]', '.z-accordion__head', '.z-accordion__body', '.z-accordion__head::-webkit-details-marker']) {
    assert.ok(css.includes(sel), `missing ${sel}`);
  }
  assert.ok(/\.z-accordion__head::before \{[^}]*mask: var\(--z-glyph-chevron\)/.test(css));
  assert.ok(/\.z-accordion__item\[open\] > \.z-accordion__head::before \{[^}]*rotate/.test(css));
  assert.ok(/\.z-accordion__item\[open\] \{[^}]*--_line:[^}]*--_fill:/.test(css), 'open swaps the panel ring and fill');
  assert.ok(shapeBlocks(css).some((b) => b.split('{')[0].includes('.z-accordion__head')));
  assert.ok(!/\.z-accordion[^{]*\.(is-|open|active)/.test(css));
});

test('z-table: number and check column rules out-rank the plain th/td rules, and the edge columns sit at the inset', async () => {
  const css = await distCss();
  assert.ok(/\.z-table th\.z-table__num, \.z-table td\.z-table__num \{[^}]*text-align: end/.test(css), 'numeric th/td need a 0,2,1 selector to beat .z-table th');
  assert.ok(/\.z-table th\.z-table__num \.z-table__sort \{[^}]*justify-content: flex-end/.test(css));
  assert.ok(/\.z-table th\.z-table__check, \.z-table td\.z-table__check \{[^}]*padding-inline-end: 0/.test(css));
  assert.ok(/\.z-table th:first-child, \.z-table td:first-child \{[^}]*padding-inline-start: var\(--z-inset\)/.test(css));
  assert.ok(/\.z-table th:last-child, \.z-table td:last-child \{[^}]*padding-inline-end: var\(--z-inset\)/.test(css));
});

test('secondary text uses --z-text-2 where the shell used --muted', async () => {
  const css = await distCss();
  const escape = (s) => s.replaceAll('.', '\\.');
  for (const sel of ['.z-input__icon', '.z-input__reveal', '.z-stepper__btn', '.z-tabs__tab', '.z-table__sort-icon', '.z-table__summary', '.z-table__pages', '.z-pagination__gap', '.z-combobox__empty', '.z-option__meta', '.z-option-group']) {
    const m = css.match(new RegExp(`(?:^|[}\\s,])${escape(sel)}\\s*\\{[^}]*\\}`));
    assert.ok(m, `no rule for ${sel}`);
    assert.ok(/--z-text-2/.test(m[0]) && !/--z-text-3/.test(m[0]), `${sel} should use --z-text-2: ${m[0]}`);
  }
});

test('forced colors restore a real outline on every component with a painted focus ring', async () => {
  const css = await readFile(join(SRC, 'base', 'forced-colors.css'), 'utf8');
  const block = css.slice(css.indexOf('@media (forced-colors: active)'));
  assert.ok(block.startsWith('@media (forced-colors: active)'));
  assert.match(block, /outline:[^;]*var\(--z-hair\)[^;]*solid (CanvasText|Highlight)/);
  for (const sel of ['.z-btn:focus-visible', '.z-input:has(input:focus-visible)', '.z-textarea:has(textarea:focus-visible)',
    '.z-select:has(', '.z-multiselect:has(', '.z-combobox:has(', '.z-check > input:focus-visible', '.z-tabs__tab:focus-visible',
    '.z-pagination__btn:focus-visible', '.z-range:focus-visible', '.z-list--tree .z-list__item:focus-visible']) {
    assert.ok(block.includes(sel), `forced-colors block covers ${sel}`);
  }
});
