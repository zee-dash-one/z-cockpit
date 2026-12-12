// stepper: <span class="z-input z-stepper"><input type="number" data-z="stepper"></span>
// Puts a minus before and a plus after the input (the input must be the only child of the host). The input stays a
// type=number (numeric keyboard, validation, arrow keys). Holding a button repeats; Shift steps by 10x, on the buttons
// (read at the press) and on ArrowUp/ArrowDown. The input fires input on each step and change when the gesture ends.
// destroy() removes the buttons and every listener.
import { make } from './_listbox.js';

const BIG = 10;
const DELAY = 420; // ms before a held button starts repeating
const EVERY = 70;  // ms between repeats
const bound = new WeakMap(); // input -> teardown function

const num = (v) => {
  const n = parseFloat(v);
  return Number.isFinite(n) ? n : NaN;
};

const decimals = (n) => {
  const s = String(n);
  const i = s.indexOf('.');
  return i < 0 ? 0 : s.length - i - 1;
};

/** Moves the value by dir * step * mult inside [min, max]. Returns false when nothing changed. */
function bump(input, dir, mult) {
  const step = num(input.getAttribute('step')) > 0 ? num(input.getAttribute('step')) : 1;
  const min = num(input.getAttribute('min'));
  const max = num(input.getAttribute('max'));
  const raw = num(input.value);
  const from = Number.isNaN(raw) ? 0 : raw;
  let next = from + dir * step * mult;
  next = Number(next.toFixed(Math.max(decimals(step), decimals(from))));
  if (!Number.isNaN(min)) next = Math.max(next, min);
  if (!Number.isNaN(max)) next = Math.min(next, max);
  if (next === raw) return false;
  input.value = String(next);
  input.dispatchEvent(new Event('input', { bubbles: true }));
  return true;
}

export function init(input) {
  if (bound.has(input)) return;
  const doc = input.ownerDocument;
  const host = input.parentNode;
  const minus = make(doc, 'button', 'z-stepper__btn z-stepper__btn--minus');
  const plus = make(doc, 'button', 'z-stepper__btn z-stepper__btn--plus');
  for (const [btn, label] of [[minus, 'Diminuir'], [plus, 'Aumentar']]) {
    btn.setAttribute('type', 'button');
    btn.setAttribute('aria-label', label);
    btn.tabIndex = -1;
  }
  host.insertBefore(minus, input);
  host.appendChild(plus);

  const off = () => input.disabled || input.hasAttribute('readonly');
  const refresh = () => {
    const v = num(input.value);
    const min = num(input.getAttribute('min'));
    const max = num(input.getAttribute('max'));
    minus.disabled = off() || (!Number.isNaN(v) && !Number.isNaN(min) && v <= min);
    plus.disabled = off() || (!Number.isNaN(v) && !Number.isNaN(max) && v >= max);
  };
  const changed = () => input.dispatchEvent(new Event('change', { bubbles: true }));

  const listeners = []; // [target, type, fn]
  const on = (target, type, fn) => {
    target.addEventListener(type, fn);
    listeners.push([target, type, fn]);
  };
  let timers = null; // { delay, repeat } of the button being held
  const stop = () => {
    if (!timers) return;
    clearTimeout(timers.delay);
    clearInterval(timers.repeat);
    const moved = timers.moved;
    timers = null;
    if (moved) changed();
  };

  const hold = (btn, dir) => {
    on(btn, 'pointerdown', (e) => {
      if (btn.disabled || e.button > 0) return;
      e.preventDefault();
      input.focus();
      const mult = e.shiftKey ? BIG : 1;
      stop();
      timers = { moved: bump(input, dir, mult), delay: null, repeat: null };
      refresh();
      timers.delay = setTimeout(() => {
        timers.repeat = setInterval(() => {
          if (!bump(input, dir, mult)) return stop();
          timers.moved = true;
          refresh();
          if (btn.disabled) stop();
        }, EVERY);
      }, DELAY);
    });
    for (const t of ['pointerup', 'pointerleave', 'pointercancel']) on(btn, t, stop);
    // a click that came from the keyboard or assistive tech has no pointer press before it (detail 0)
    on(btn, 'click', (e) => {
      if (e.detail || btn.disabled) return;
      if (bump(input, dir, e.shiftKey ? BIG : 1)) changed();
      refresh();
    });
  };
  hold(minus, -1);
  hold(plus, 1);

  on(input, 'keydown', (e) => {
    if ((e.key !== 'ArrowUp' && e.key !== 'ArrowDown') || off()) return;
    e.preventDefault();
    if (bump(input, e.key === 'ArrowUp' ? 1 : -1, e.shiftKey ? BIG : 1)) changed();
    refresh();
  });
  on(input, 'input', refresh);
  on(input, 'change', refresh);
  refresh();

  bound.set(input, () => {
    stop();
    for (const [target, type, fn] of listeners) target.removeEventListener(type, fn);
    minus.remove();
    plus.remove();
  });
}

export function destroy(input) {
  bound.get(input)?.();
  bound.delete(input);
}
