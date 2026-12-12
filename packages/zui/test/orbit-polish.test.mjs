// Visual polish asked by Hil on 03/12/2026: list count, core box, full-text tip, item meter, anchor point, wire weight.
import { test, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { el, root } from './dom.mjs';
import * as orbit from '../src/js/orbit.js';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..', 'src');
const css = async () => (await readFile(join(SRC, 'components', 'orbit.css'), 'utf8')).replace(/\/\*(?!\s*@)[\s\S]*?\*\//g, '');
const rule = (src, sel) => (src.match(new RegExp(`(?:^|\\})\\s*${sel.replace(/[.[\]"=>():-]/g, '\\$&')}\\s*\\{([^}]*)\\}`)) || [])[1] || '';

const DATA = {
  selected: 'a',
  items: [
    { id: 'a', name: 'Alpha', active: true, progress: 68, status: { label: 'Estágio', value: 'Em movimento', state: 'ok' },
      groups: [{ label: 'Operacional', value: 100, unit: '%' }], action: { label: 'definir melhoria no checkout' } },
    { id: 'b', name: 'Beta', active: true, progress: 42 },
    { id: 'c', name: 'Gamma', active: true, progress: 61 },
    { id: 'x', name: 'X', active: false, updated: '2026-10-14' },
    { id: 'y', name: 'Y', active: false, updated: '2026-02-10' },
  ],
};
const made = [];
function host(data) {
  const h = el('div', { class: 'z-orbit', 'data-z': 'orbit', 'data-z-seed': 's' }, [el('script', { class: 'z-orbit__data', type: 'application/json' }, [JSON.stringify(data)])]);
  root([h]);
  made.push(h);
  orbit.init(h);
  return h;
}
afterEach(() => { for (const h of made.splice(0)) orbit.destroy(h); });

test('the list count is actives over all the projects kept (3/X)', () => {
  assert.match(host(DATA).querySelector('.z-orbit__head-title').textContent, /\(3\/5\)$/);
  assert.match(host({ items: [] }).querySelector('.z-orbit__head-title').textContent, /\(0\/0\)$/);
});

test('the core content lives in a body box that keeps one place and never leaves the circle', async () => {
  const h = host(DATA);
  const body = h.querySelector('.z-orbit__core > .z-orbit__body');
  assert.ok(body, 'core has a body');
  assert.ok(body.querySelector('.z-orbit__title') && body.querySelector('.z-orbit__action'), 'the text and the action are inside it');
  const src = await css();
  // padding in % of the width = the square inscribed in the circle: (1 - 1/sqrt 2) / 2
  assert.match(rule(src, '.z-orbit__core'), /padding:\s*var\(--z-orbit-inscribed\)/);
  assert.match(src, /--z-orbit-inscribed:\s*14\.65%/);
  const b = rule(src, '.z-orbit__body');
  assert.match(b, /justify-content:\s*flex-start/, 'anchored at the top: switching items never starts lower');
  assert.match(b, /overflow:\s*hidden/);
  assert.match(rule(src, '.z-orbit__title'), /white-space:\s*nowrap/);
  assert.match(rule(src, '.z-orbit__title'), /text-overflow:\s*ellipsis/);
});

test('cut texts carry data-z-tip and a hover shows the whole text in the tip', () => {
  const h = host(DATA);
  for (const sel of ['.z-orbit__kicker', '.z-orbit__title', '.z-orbit__status strong', '.z-orbit__action > span', '.z-meter__label', '.z-orbit__name']) {
    assert.ok(h.querySelector(sel)?.hasAttribute('data-z-tip'), `${sel} has data-z-tip`);
  }
  const tip = h.querySelector('.z-orbit__tip');
  assert.equal(tip.getAttribute('role'), 'tooltip');
  assert.ok(tip.hasAttribute('hidden'));
  const span = h.querySelector('.z-orbit__action > span');
  span.scrollWidth = 300; span.clientWidth = 120; // cut
  span.dispatchEvent({ type: 'pointerover' });
  assert.ok(!tip.hasAttribute('hidden'));
  assert.equal(tip.textContent, 'definir melhoria no checkout');
  span.dispatchEvent({ type: 'pointerout' });
  assert.ok(tip.hasAttribute('hidden'));
  const title = h.querySelector('.z-orbit__title');
  title.scrollWidth = 100; title.clientWidth = 100; // fits: no tip
  title.dispatchEvent({ type: 'pointerover' });
  assert.ok(tip.hasAttribute('hidden'));
});

test('the tip also opens on keyboard focus of the action', () => {
  const h = host(DATA);
  const span = h.querySelector('.z-orbit__action > span');
  span.scrollWidth = 300; span.clientWidth = 120;
  h.querySelector('.z-orbit__action').dispatchEvent({ type: 'focusin' });
  assert.ok(!h.querySelector('.z-orbit__tip').hasAttribute('hidden'));
});

test('the item meter is ten thin lines set by css, near the top-right corner', async () => {
  const h = host(DATA);
  const meter = h.querySelector('.z-orbit__item .z-orbit__meter');
  assert.ok(!(meter.getAttribute('style') ?? '').includes('--z-meter-segments') && !meter.style['--z-meter-segments'], 'no inline segment count');
  const m = rule(await css(), '.z-orbit__item .z-orbit__meter');
  assert.match(m, /--z-meter-segments:\s*10/);
  assert.match(m, /align-self:\s*start/);
  assert.match(rule(await css(), '.z-orbit__summary'), /align-self:\s*end/);
});

test('the convergence point sits inside the core edge', () => {
  const h = host(DATA);
  const track = h.querySelector('.z-orbit__ring--outer .z-orbit__track');
  const cx = Number(track.getAttribute('cx'));
  const rOuter = Number(track.getAttribute('r'));
  const rCore = rOuter - 40; // INSET.core - INSET.outer
  const px = Number(h.querySelector('.z-orbit__point').getAttribute('cx'));
  assert.ok(px < cx + rCore - 4, `point ${px} is inside the core edge ${cx + rCore}`);
});

test('the active wire is one hair wider; the list icon follows the top-left chamfer', async () => {
  const src = await css();
  assert.match(src, /\.z-orbit__wire\[data-active\][^{]*\{[^}]*stroke-width:\s*calc\(var\(--z-hair\) \* 2\)/);
  assert.match(src, /@shape:[^*]*\.z-orbit__icon/);
  assert.match(rule(src, '.z-orbit__icon'), /clip-path:\s*polygon\(var\(--z-pts-tl\)/);
});
