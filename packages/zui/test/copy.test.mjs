import { test, mock, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document } from './dom.mjs';
import * as copy from '../src/js/copy.js';

const realNavigator = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
function setNavigator(value) {
  Object.defineProperty(globalThis, 'navigator', { value, configurable: true, writable: true });
}
afterEach(() => {
  mock.timers.reset();
  if (realNavigator) Object.defineProperty(globalThis, 'navigator', realNavigator); else delete globalThis.navigator;
  delete document.execCommand;
});

function build({ status = true, label = true } = {}) {
  const attrs = { type: 'button', 'data-z': 'copy', 'data-z-copy': '#B6A4EC' };
  if (label) attrs['aria-label'] = 'Copiar #B6A4EC';
  if (status) attrs['data-z-copy-status'] = 'st';
  const btn = el('button', attrs, label ? [] : ['Copiar']);
  const live = el('p', { id: 'st', 'aria-live': 'polite' }, ['Clique para copiar.']);
  root([el('div', {}, [btn, live])]);
  copy.init(btn);
  return { btn, live };
}
const tick = () => new Promise((r) => setImmediate(r));

test('copies data-z-copy through navigator.clipboard', async () => {
  const written = [];
  setNavigator({ clipboard: { writeText: async (t) => { written.push(t); } } });
  const { btn, live } = build();
  btn.dispatchEvent({ type: 'click' });
  await tick();
  assert.deepEqual(written, ['#B6A4EC']);
  assert.match(live.textContent, /Copiado/);
});

test('without clipboard it falls back to execCommand and does not throw', async () => {
  setNavigator({});
  let used = 0;
  document.execCommand = (cmd) => { used += cmd === 'copy' ? 1 : 0; return true; };
  const { btn, live } = build();
  assert.doesNotThrow(() => btn.dispatchEvent({ type: 'click' }));
  await tick();
  assert.equal(used, 1);
  assert.match(live.textContent, /Copiado/);
});

test('when nothing can copy it says so, without throwing', async () => {
  setNavigator({ clipboard: { writeText: async () => { throw new Error('denied'); } } });
  document.execCommand = () => false;
  const { btn, live } = build();
  btn.dispatchEvent({ type: 'click' });
  await tick();
  assert.match(live.textContent, /Não foi possível/);
  assert.notEqual(btn.getAttribute('data-state'), 'copied');
});

test('announces "Copiado" in the status region and returns to the original text', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  setNavigator({ clipboard: { writeText: async () => {} } });
  const { btn, live } = build();
  btn.dispatchEvent({ type: 'click' });
  await tick();
  assert.match(live.textContent, /Copiado/);
  assert.equal(btn.getAttribute('data-state'), 'copied');
  mock.timers.tick(2000);
  assert.equal(live.textContent, 'Clique para copiar.');
  assert.equal(btn.hasAttribute('data-state'), false);
});

test('destroy removes the listener', async () => {
  const written = [];
  setNavigator({ clipboard: { writeText: async (t) => { written.push(t); } } });
  const { btn } = build();
  copy.destroy(btn);
  btn.dispatchEvent({ type: 'click' });
  await tick();
  assert.deepEqual(written, []);
});

test('without a status region it creates one polite live region, reuses it, and writes "Copiado: <value>" there', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  setNavigator({ clipboard: { writeText: async () => {} } });
  const { btn } = build({ status: false });
  const top = btn.getRootNode();
  btn.dispatchEvent({ type: 'click' });
  await tick();
  const live = top.querySelectorAll('[data-z-copy-live]');
  assert.equal(live.length, 1);
  assert.equal(live[0].getAttribute('aria-live'), 'polite');
  assert.equal(live[0].getAttribute('role'), 'status');
  assert.equal(live[0].textContent, 'Copiado: #B6A4EC');
  mock.timers.tick(2000);
  assert.equal(live[0].textContent, '');
  btn.dispatchEvent({ type: 'click' });
  await tick();
  assert.equal(top.querySelectorAll('[data-z-copy-live]').length, 1, 'reused');
});

test('init creates the shared live region before any click', () => {
  const { btn } = build({ status: false });
  const live = document.querySelector('[data-z-copy-live]') ?? btn.getRootNode().querySelector('[data-z-copy-live]');
  assert.ok(live, 'the live region exists after init');
  assert.equal(live.getAttribute('role'), 'status');
  assert.equal(live.textContent, '');
});

test('a status id that is not a valid selector does not throw', async () => {
  const btn = el('button', { type: 'button', 'data-z': 'copy', 'data-z-copy': 'x', 'data-z-copy-status': '1:a' });
  root([btn]);
  setNavigator({ clipboard: { writeText: async () => {} } });
  copy.init(btn);
  btn.dispatchEvent({ type: 'click' });
  await tick();
  assert.equal(btn.getAttribute('data-state'), 'copied');
});
