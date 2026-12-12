import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root } from './dom.mjs';
import * as range from '../src/js/range.js';

function build({ value = '25', min = '0', max = '100', step = '1', describedby = true } = {}) {
  const attrs = { type: 'range', class: 'z-range', 'data-z': 'range', min, max, step, ...(describedby ? { 'aria-describedby': 'out' } : {}) };
  const r = el('input', attrs);
  r.value = value;
  const out = el('output', { id: 'out' });
  root([el('div', {}, [r, out])]);
  range.init(r);
  return { r, out };
}

test('init writes --z-fill with the fraction (value-min)/(max-min) and updates it on input', () => {
  const { r } = build({ value: '25', min: '0', max: '100' });
  assert.equal(r.style.props['--z-fill'], '0.25');
  r.value = '50';
  r.dispatchEvent({ type: 'input' });
  assert.equal(r.style.props['--z-fill'], '0.5');
  const s = build({ value: '-5', min: '-10', max: '10' });
  assert.equal(s.r.style.props['--z-fill'], '0.25');
});

test('the fill is 0 for an empty span and clamped to 0..1', () => {
  assert.equal(build({ value: '5', min: '5', max: '5' }).r.style.props['--z-fill'], '0');
  assert.equal(build({ value: '500', min: '0', max: '100' }).r.style.props['--z-fill'], '1');
});

test('the output named by aria-describedby shows the value', () => {
  const { r, out } = build({ value: '30' });
  assert.equal(out.value, '30');
  r.value = '40';
  r.dispatchEvent({ type: 'input' });
  assert.equal(out.value, '40');
});

test('init sets the tick count (capped at 12) and marks the input', () => {
  const a = build({ min: '0', max: '10', step: '1' });
  assert.equal(a.r.style.props['--z-ticks'], '10');
  assert.equal(a.r.hasAttribute('data-ticks'), true);
  const b = build({ min: '0', max: '100', step: '1' });
  assert.equal(b.r.style.props['--z-ticks'], '12');
});

test('destroy removes the custom properties, the marker and the listener', () => {
  const { r } = build();
  range.destroy(r);
  assert.equal(r.style.props['--z-fill'], undefined);
  assert.equal(r.style.props['--z-ticks'], undefined);
  assert.equal(r.hasAttribute('data-ticks'), false);
  r.value = '90';
  r.dispatchEvent({ type: 'input' });
  assert.equal(r.style.props['--z-fill'], undefined);
});

test('no output element is fine', () => {
  const { r } = build({ describedby: false });
  assert.equal(r.style.props['--z-fill'], '0.25');
});
