import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document } from './dom.mjs';
import * as alert from '../src/js/alert.js';

function build(n = 3) {
  const alerts = Array.from({ length: n }, (_, i) => {
    const btn = el('button', { type: 'button', 'data-z': 'alert', 'data-z-dismiss': '', hidden: '', id: `d${i}` });
    return { a: el('div', { class: 'z-panel z-panel--tone z-alert', role: 'status' }, [el('strong', {}, [`a${i}`]), btn]), btn };
  });
  const box = el('div', { class: 'z-stack' }, alerts.map((x) => x.a));
  root([box]);
  for (const x of alerts) alert.init(x.btn);
  return { box, alerts };
}
const click = (n) => n.dispatchEvent({ type: 'click' });

test('init shows the dismiss button (it is hidden without JS)', () => {
  const { alerts } = build(1);
  assert.equal(alerts[0].btn.hidden, false);
});

test('dismissing hides the alert (hidden) and moves focus to the next focusable of the container', () => {
  const { alerts } = build();
  alerts[0].btn.focus();
  click(alerts[0].btn);
  assert.equal(alerts[0].a.hasAttribute('hidden'), true);
  assert.equal(alerts[1].a.hasAttribute('hidden'), false);
  assert.equal(document.activeElement, alerts[1].btn);
});

test('dismissing the last alert moves focus back to the previous visible one', () => {
  const { alerts } = build();
  click(alerts[1].btn);
  alerts[2].btn.focus();
  click(alerts[2].btn);
  assert.equal(document.activeElement, alerts[0].btn);
});

test('dismissing the only alert leaves nothing to focus and does not throw', () => {
  const { alerts } = build(1);
  alerts[0].btn.focus();
  click(alerts[0].btn);
  assert.equal(alerts[0].a.hasAttribute('hidden'), true);
});

test('dismissing fires z-alert-dismiss on the alert', () => {
  const { alerts } = build(2);
  let hit = null;
  alerts[0].a.addEventListener('z-alert-dismiss', (e) => { hit = e.target; });
  click(alerts[0].btn);
  assert.equal(hit, alerts[0].a);
});

test('destroy removes the listener and hides the button again', () => {
  const { alerts } = build(1);
  alert.destroy(alerts[0].btn);
  click(alerts[0].btn);
  assert.equal(alerts[0].a.hasAttribute('hidden'), false);
  assert.equal(alerts[0].btn.hidden, true);
});
