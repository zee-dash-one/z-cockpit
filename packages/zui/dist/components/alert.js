// alert: the dismiss button of a z-alert. <button data-z="alert" data-z-dismiss hidden> inside the alert.
// Click hides the alert (the hidden attribute, no state class), moves focus to the next focusable control of the
// container (the previous one when it was the last), and fires "z-alert-dismiss" on the alert so a page can react.
// The button ships with [hidden] so that without JS no dead control shows up; init reveals it, destroy hides it again.
// The alert itself needs no script: it is a z-panel with role="status" or role="alert".
const FOCUSABLE = 'button, a[href], input, select, textarea, [tabindex]';
const handlers = new WeakMap(); // button -> click handler

const usable = (n) => !n.hasAttribute('disabled') && n.getAttribute('tabindex') !== '-1' && !n.closest('[hidden]');

function dismiss(btn) {
  const alert = btn.closest('.z-alert');
  if (!alert) return;
  const box = alert.parentNode;
  const all = box ? Array.from(box.querySelectorAll(FOCUSABLE)) : [];
  const at = all.indexOf(btn);
  alert.setAttribute('hidden', '');
  const live = all.filter(usable);
  const next = all.slice(at + 1).find(usable) ?? live[live.length - 1];
  if (next) next.focus();
  alert.dispatchEvent(new CustomEvent('z-alert-dismiss', { bubbles: true }));
}

export function init(btn) {
  if (handlers.has(btn)) return;
  const onClick = () => dismiss(btn);
  handlers.set(btn, onClick);
  btn.addEventListener('click', onClick);
  btn.hidden = false;
  btn.removeAttribute('hidden');
}

export function destroy(btn) {
  const onClick = handlers.get(btn);
  if (onClick) btn.removeEventListener('click', onClick);
  handlers.delete(btn);
  btn.hidden = true;
  btn.setAttribute('hidden', '');
}
