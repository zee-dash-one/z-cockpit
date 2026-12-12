// reveal: the eye button of a password field. Toggles the type of the sibling input between password and text.
// The button ships with [hidden] so that without JS no dead control shows up; init reveals it.
const handlers = new WeakMap(); // button -> click handler

function field(btn) {
  return btn.closest('.z-input')?.querySelector('input') ?? btn.parent?.querySelector?.('input') ?? null;
}

export function init(btn) {
  const input = field(btn);
  if (!input) return;
  const onClick = () => {
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    btn.setAttribute('aria-pressed', String(show));
    btn.setAttribute('aria-label', show ? 'Ocultar senha' : 'Mostrar senha');
  };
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
