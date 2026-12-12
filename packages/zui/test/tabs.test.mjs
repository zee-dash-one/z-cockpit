import { test } from 'node:test';
import assert from 'node:assert/strict';
import { el, root, document } from './dom.mjs';
import * as tabs from '../src/js/tabs.js';

function build({ selected } = {}) {
  const names = ['geral', 'detalhes', 'agentes'];
  const buttons = names.map((n, i) => el('button', {
    class: 'z-tabs__tab', role: 'tab', id: `t-${n}`, 'aria-controls': `p-${n}`, 'aria-selected': String(selected ? selected === n : i === 0),
  }, [n]));
  const list = el('div', { class: 'z-tabs', role: 'tablist', 'data-z': 'tabs' }, buttons);
  const panels = names.map((n) => el('section', { class: 'z-tabs__panel', role: 'tabpanel', id: `p-${n}`, 'aria-labelledby': `t-${n}` }, [n]));
  root([list, ...panels]);
  const key = (n, k) => n.dispatchEvent({ type: 'keydown', key: k });
  return { list, buttons, panels, key };
}
const shown = (panels) => panels.filter((p) => !p.hidden).map((p) => p.id);

test('without init every panel is visible and no tab is a tab stop', () => {
  const { buttons, panels } = build();
  assert.deepEqual(shown(panels), ['p-geral', 'p-detalhes', 'p-agentes']);
  assert.ok(buttons.every((b) => !b.hasAttribute('tabindex')));
});

test('init shows the selected tab panel only and makes it the single tab stop', () => {
  const { list, buttons, panels } = build({ selected: 'detalhes' });
  tabs.init(list);
  assert.deepEqual(shown(panels), ['p-detalhes']);
  assert.deepEqual(buttons.map((b) => b.tabIndex), [-1, 0, -1]);
});

test('ArrowRight/Left move with wrap-around, Home/End jump; focus follows and the tab activates', () => {
  const { list, buttons, key } = build();
  tabs.init(list);
  buttons[0].focus();
  key(buttons[0], 'ArrowRight');
  assert.equal(document.activeElement, buttons[1]);
  assert.equal(buttons[1].getAttribute('aria-selected'), 'true');
  key(buttons[1], 'ArrowRight');
  key(buttons[2], 'ArrowRight');
  assert.equal(document.activeElement, buttons[0], 'wraps from the last to the first');
  key(buttons[0], 'ArrowLeft');
  assert.equal(document.activeElement, buttons[2], 'wraps from the first to the last');
  key(buttons[2], 'Home');
  assert.equal(document.activeElement, buttons[0]);
  key(buttons[0], 'End');
  assert.equal(document.activeElement, buttons[2]);
});

test('activating a tab shows the panel of aria-controls and hides the others', () => {
  const { list, buttons, panels, key } = build();
  tabs.init(list);
  buttons[0].focus();
  key(buttons[0], 'ArrowRight');
  assert.deepEqual(shown(panels), ['p-detalhes']);
  assert.deepEqual(buttons.map((b) => b.getAttribute('aria-selected')), ['false', 'true', 'false']);
  assert.deepEqual(buttons.map((b) => b.tabIndex), [-1, 0, -1]);
  buttons[2].dispatchEvent({ type: 'click' });
  assert.deepEqual(shown(panels), ['p-agentes']);
});

test('a tablist inside a panel is not driven by the keys of the outer one', () => {
  const { list, buttons, panels, key } = build();
  const inner = el('div', { role: 'tablist' }, [el('button', { role: 'tab', 'aria-selected': 'true' }, ['x'])]);
  panels[0].append(inner);
  tabs.init(list);
  key(inner.children[0], 'ArrowRight');
  assert.deepEqual(shown(panels), ['p-geral']);
  assert.equal(buttons[0].getAttribute('aria-selected'), 'true');
});

test('destroy removes the listeners and restores the visible, untabbed markup', () => {
  const { list, buttons, panels, key } = build();
  tabs.init(list);
  tabs.destroy(list);
  assert.deepEqual(shown(panels), ['p-geral', 'p-detalhes', 'p-agentes']);
  assert.ok(buttons.every((b) => !b.hasAttribute('tabindex')));
  buttons[0].focus();
  key(buttons[0], 'ArrowRight');
  assert.equal(document.activeElement, buttons[0], 'the key does nothing once destroyed');
});
