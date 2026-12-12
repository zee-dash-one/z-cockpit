import { test, mock } from 'node:test';
import assert from 'node:assert/strict';
import { el, root } from './dom.mjs';
import * as stepper from '../src/js/stepper.js';

function build({ value = '5', min = '0', max = '10', step = '1', disabled = false } = {}) {
  const attrs = { type: 'number', 'data-z': 'stepper', min, max, step, ...(disabled ? { disabled: '' } : {}) };
  const input = el('input', attrs);
  input.value = value;
  const host = el('span', { class: 'z-input z-stepper' }, [input]);
  root([host]);
  const log = [];
  input.addEventListener('input', () => log.push('input'));
  input.addEventListener('change', () => log.push('change'));
  stepper.init(input);
  const minus = host.querySelector('.z-stepper__btn--minus');
  const plus = host.querySelector('.z-stepper__btn--plus');
  const down = (btn, extra = {}) => btn.dispatchEvent({ type: 'pointerdown', button: 0, ...extra });
  const up = (btn) => btn.dispatchEvent({ type: 'pointerup' });
  const key = (k, extra = {}) => input.dispatchEvent({ type: 'keydown', key: k, ...extra });
  return { input, host, minus, plus, log, down, up, key };
}

test('init puts a minus before and a plus after the input, labelled and out of the tab order', () => {
  const { host, input, minus, plus } = build();
  assert.deepEqual(host.children.map((c) => c.tagName), ['button', 'input', 'button']);
  assert.equal(host.children[0], minus);
  assert.equal(host.children[2], plus);
  assert.equal(minus.getAttribute('aria-label'), 'Diminuir');
  assert.equal(plus.getAttribute('aria-label'), 'Aumentar');
  assert.equal(minus.getAttribute('type'), 'button');
  assert.equal(minus.tabIndex, -1);
  assert.equal(input.value, '5');
});

test('+ adds step and respects max', () => {
  const { input, plus, down, up } = build({ value: '9', step: '2', max: '10' });
  down(plus);
  up(plus);
  assert.equal(input.value, '10', 'clamped to max, not 11');
  assert.equal(plus.disabled, true, 'plus is disabled at max');
  down(plus);
  up(plus);
  assert.equal(input.value, '10');
});

test('- subtracts step and respects min', () => {
  const { input, minus, down, up } = build({ value: '1', step: '1', min: '0' });
  down(minus);
  up(minus);
  assert.equal(input.value, '0');
  assert.equal(minus.disabled, true);
});

test('Shift+ArrowUp adds 10x step; ArrowDown subtracts; the default action is prevented', () => {
  const { input, key } = build({ value: '0', min: '-100', max: '100', step: '2' });
  key('ArrowUp', { shiftKey: true });
  assert.equal(input.value, '20');
  key('ArrowDown');
  assert.equal(input.value, '18');
  key('ArrowDown', { shiftKey: true });
  assert.equal(input.value, '-2');
  const ev = { type: 'keydown', key: 'ArrowUp' };
  assert.equal(input.dispatchEvent(ev), false);
});

test('the input fires input and change (a click, a key press)', () => {
  const { plus, log, down, up, key } = build();
  down(plus);
  assert.deepEqual(log, ['input'], 'input fires on press');
  up(plus);
  assert.deepEqual(log, ['input', 'change'], 'change fires on release');
  log.length = 0;
  key('ArrowUp');
  assert.deepEqual(log, ['input', 'change']);
});

test('no event fires when the value cannot move', () => {
  const { log, key } = build({ value: '10' });
  key('ArrowUp');
  assert.deepEqual(log, []);
});

test('an activation without a pointer (keyboard or assistive tech click) steps too', () => {
  const { input, plus, minus, log } = build({ value: '5' });
  plus.dispatchEvent({ type: 'click', detail: 0 });
  assert.equal(input.value, '6');
  assert.deepEqual(log, ['input', 'change']);
  minus.dispatchEvent({ type: 'click', detail: 1 });
  assert.equal(input.value, '6', 'a pointer click was already handled by pointerdown');
});

test('holding repeats after a delay; Shift at the press steps by 10x; one change on release', () => {
  mock.timers.enable({ apis: ['setTimeout', 'setInterval'] });
  try {
    const { input, plus, log, down, up } = build({ value: '0', max: '1000' });
    down(plus, { shiftKey: true });
    assert.equal(input.value, '10');
    mock.timers.tick(419);
    assert.equal(input.value, '10', 'still waiting for the repeat delay');
    mock.timers.tick(1); // the delay elapses and the repeat starts
    mock.timers.tick(70 * 2);
    assert.equal(input.value, '30', 'two repeats at x10');
    up(plus);
    mock.timers.tick(1000);
    assert.equal(input.value, '30', 'released: no more steps');
    assert.equal(log.filter((l) => l === 'change').length, 1);
  } finally {
    mock.timers.reset();
  }
});

test('decimal steps do not drift', () => {
  const { input, key } = build({ value: '0.2', step: '0.1', min: '0', max: '1' });
  key('ArrowUp');
  assert.equal(input.value, '0.3');
});

test('an empty value steps from zero', () => {
  const { input, key } = build({ value: '', min: '-5' });
  key('ArrowUp');
  assert.equal(input.value, '1');
});

test('disabled and read-only inputs keep both buttons disabled and ignore keys', () => {
  const a = build({ disabled: true });
  assert.equal(a.minus.disabled, true);
  assert.equal(a.plus.disabled, true);
  const b = build();
  b.input.setAttribute('readonly', '');
  b.key('ArrowUp');
  assert.equal(b.input.value, '5');
});

test('typing a value refreshes which button is disabled', () => {
  const { input, plus } = build({ value: '5' });
  input.value = '10';
  input.dispatchEvent({ type: 'input' });
  assert.equal(plus.disabled, true);
  input.value = '3';
  input.dispatchEvent({ type: 'change' });
  assert.equal(plus.disabled, false);
});

test('destroy removes the buttons and the listeners', () => {
  const { host, input, key } = build();
  stepper.destroy(input);
  assert.deepEqual(host.children.map((c) => c.tagName), ['input']);
  key('ArrowUp');
  assert.equal(input.value, '5');
  stepper.init(input);
  assert.equal(host.children.length, 3, 'can be initialised again');
});

test('init twice does not add a second pair of buttons', () => {
  const { host, input } = build();
  stepper.init(input);
  assert.equal(host.children.length, 3);
});
