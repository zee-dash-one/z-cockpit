import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root } from './dom.mjs';
import * as reveal from '../src/js/reveal.js';

function build() {
  const input = Object.assign(el('input', { type: 'password' }), { type: 'password' });
  const btn = Object.assign(el('button', { class: 'z-input__reveal', 'data-z': 'reveal', 'aria-label': 'Mostrar senha', 'aria-pressed': 'false', hidden: '' }), { hidden: true });
  const wrap = el('span', { class: 'z-input' }, [input, btn]);
  root([wrap]);
  return { input, btn };
}

test('clicking toggles the sibling input type and aria-pressed', () => {
  const { input, btn } = build();
  reveal.init(btn);
  btn.dispatchEvent({ type: 'click' });
  assert.equal(input.type, 'text');
  assert.equal(btn.getAttribute('aria-pressed'), 'true');
  assert.equal(btn.getAttribute('aria-label'), 'Ocultar senha');
  btn.dispatchEvent({ type: 'click' });
  assert.equal(input.type, 'password');
  assert.equal(btn.getAttribute('aria-pressed'), 'false');
  assert.equal(btn.getAttribute('aria-label'), 'Mostrar senha');
});

test('init shows the button (it is hidden without JS)', () => {
  const { btn } = build();
  assert.equal(btn.hidden, true);
  reveal.init(btn);
  assert.equal(btn.hidden, false);
  assert.equal(btn.hasAttribute('hidden'), false);
});

test('destroy removes the listener and hides the button again', () => {
  const { input, btn } = build();
  reveal.init(btn);
  reveal.destroy(btn);
  btn.dispatchEvent({ type: 'click' });
  assert.equal(input.type, 'password');
  assert.equal(btn.getAttribute('aria-pressed'), 'false');
  assert.equal(btn.hidden, true);
});
