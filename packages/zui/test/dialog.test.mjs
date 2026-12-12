import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document } from './dom.mjs';
import * as dialog from '../src/js/dialog.js';

// A <dialog> stand-in: showModal/close like the real element (close sets returnValue and fires "close").
function build() {
  const closeBtn = el('button', { type: 'button', 'data-z-close': '', value: 'confirm' });
  closeBtn._value = 'confirm';
  const inner = el('p', {}, ['text']);
  const dlg = el('dialog', { id: 'dlg', class: 'z-dialog' }, [inner, closeBtn]);
  dlg.opened = 0;
  dlg.returnValue = 'stale';
  dlg.showModal = () => { dlg.opened++; dlg.setAttribute('open', ''); };
  dlg.close = (rv) => {
    if (!dlg.hasAttribute('open')) return;
    if (rv !== undefined) dlg.returnValue = rv;
    dlg.removeAttribute('open');
    dlg.dispatchEvent({ type: 'close', bubbles: false });
  };
  dlg._rect = { top: 100, bottom: 300, left: 100, right: 400, width: 300, height: 200 };
  const trigger = el('button', { type: 'button', 'data-z': 'dialog', 'data-z-target': 'dlg' });
  root([trigger, dlg]);
  dialog.init(trigger);
  return { trigger, dlg, inner, closeBtn };
}
const click = (n, extra = {}) => n.dispatchEvent({ type: 'click', ...extra });

test('clicking the trigger calls showModal on the target', () => {
  const { trigger, dlg } = build();
  click(trigger);
  assert.equal(dlg.opened, 1);
  assert.equal(dlg.returnValue, '');
});

test('a click on the backdrop (target is the dialog, outside its content rect) closes it', () => {
  const { trigger, dlg } = build();
  click(trigger);
  dlg.dispatchEvent({ type: 'pointerdown', target: dlg });
  click(dlg, { target: dlg, clientX: 50, clientY: 200 });
  assert.equal(dlg.hasAttribute('open'), false);
  assert.equal(dlg.returnValue, 'cancel');
});

test('a click on the dialog itself inside its rect (its padding) or on a child does not close it', () => {
  const { trigger, dlg, inner } = build();
  click(trigger);
  click(dlg, { target: dlg, clientX: 200, clientY: 200 });
  click(inner, { clientX: 50, clientY: 50 });
  assert.equal(dlg.hasAttribute('open'), true);
});

test('on close, focus goes back to the trigger', () => {
  const { trigger, dlg, closeBtn } = build();
  click(trigger);
  closeBtn.focus();
  dlg.close('cancel');
  assert.equal(document.activeElement, trigger);
});

test('data-z-close closes with the returnValue of the button', () => {
  const { trigger, dlg, closeBtn } = build();
  click(trigger);
  click(closeBtn);
  assert.equal(dlg.hasAttribute('open'), false);
  assert.equal(dlg.returnValue, 'confirm');
});

test('reopening does not bind the dialog twice', () => {
  const { trigger, dlg } = build();
  click(trigger);
  dlg.close('cancel');
  click(trigger);
  assert.equal(dlg.listeners.get('click').size, 1);
});

test('a missing target is ignored and destroy removes the click handler', () => {
  const trigger = el('button', { 'data-z': 'dialog', 'data-z-target': 'nope' });
  root([trigger]);
  dialog.init(trigger);
  assert.doesNotThrow(() => click(trigger));
  dialog.destroy(trigger);
  assert.equal(trigger.listeners.get('click').size, 0);
});

test('a drag that starts inside the dialog and ends on the backdrop does not close it', () => {
  const { trigger, dlg, inner } = build();
  click(trigger);
  dlg.dispatchEvent({ type: 'pointerdown', target: inner });
  click(dlg, { target: dlg, clientX: 50, clientY: 200 });
  assert.equal(dlg.hasAttribute('open'), true);
  dlg.dispatchEvent({ type: 'pointerdown', target: dlg });
  click(dlg, { target: dlg, clientX: 50, clientY: 200 });
  assert.equal(dlg.hasAttribute('open'), false);
});
