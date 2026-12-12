// copy: a button that copies the text of data-z-copy. <button data-z="copy" data-z-copy="#B6A4EC">.
// Uses navigator.clipboard; without it (or when it refuses) falls back to a hidden textarea and execCommand("copy"),
// and when that fails too it says so. It never throws.
// Feedback: "Copiado: <text>" goes to the live region named by data-z-copy-status (an id) and returns to its original text
// after a moment. Without one, a visually hidden polite live region ([data-z-copy-live], role="status") is created once per
// document, shared by all copy buttons and left in place by destroy; it is cleared after the moment. The button's own label
// never changes. While the feedback shows the button carries data-state="copied".
const SHOW_MS = 1400;
const state = new WeakMap(); // button -> { onClick, timer, restore }

function fallbackCopy(text, btn) {
  const doc = btn.ownerDocument ?? globalThis.document;
  const area = doc.createElement('textarea');
  try {
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.opacity = '0';
    (doc.body ?? btn.parentNode).appendChild(area);
    area.select?.();
    return Boolean(doc.execCommand?.('copy'));
  } catch {
    return false;
  } finally {
    area.remove();
  }
}

async function write(text, btn) {
  const clip = globalThis.navigator?.clipboard;
  if (clip?.writeText) {
    try {
      await clip.writeText(text);
      return true;
    } catch {
      /* denied or insecure context: try the fallback */
    }
  }
  return fallbackCopy(text, btn);
}

const HIDDEN = 'position:absolute;width:1px;height:1px;margin:-1px;padding:0;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0';

/** The shared polite live region of the document: created on first use, reused by every copy button, kept after destroy. */
function sharedLive(btn) {
  const top = btn.getRootNode?.() ?? btn.ownerDocument;
  let live = top.querySelector('[data-z-copy-live]');
  if (!live) {
    const doc = btn.ownerDocument ?? globalThis.document;
    live = doc.createElement('span');
    live.setAttribute('data-z-copy-live', '');
    live.setAttribute('role', 'status');
    live.setAttribute('aria-live', 'polite');
    live.setAttribute('style', HIDDEN);
    (doc.body ?? top).appendChild(live);
  }
  return live;
}

/** Puts `message` in the live region (the one named by data-z-copy-status, else the shared one); returns the function that puts the previous text back. */
function announce(btn, message) {
  const id = btn.getAttribute('data-z-copy-status');
  const root = btn.getRootNode?.();
  const named = id ? (root?.getElementById?.(id) ?? root?.querySelector?.(`#${globalThis.CSS?.escape ? CSS.escape(id) : id}`)) : null;
  const live = named ?? sharedLive(btn);
  const before = id && live.id === id ? live.textContent : '';
  live.textContent = message;
  return () => { live.textContent = before; };
}

export function init(btn) {
  if (state.has(btn)) return;
  sharedLive(btn); // in the tree before the first message, or screen readers may not announce it
  const st = { onClick: null, timer: null, restore: null };
  const settle = () => {
    clearTimeout(st.timer);
    st.restore?.();
    st.restore = null;
    btn.removeAttribute('data-state');
  };
  st.settle = settle;
  st.onClick = async () => {
    const text = btn.getAttribute('data-z-copy') ?? '';
    const ok = await write(text, btn);
    settle();
    if (ok) {
      btn.setAttribute('data-state', 'copied');
      st.restore = announce(btn, `Copiado: ${text}`);
    } else {
      st.restore = announce(btn, `Não foi possível copiar ${text}. Selecione o valor e copie manualmente.`);
    }
    st.timer = setTimeout(settle, SHOW_MS);
  };
  state.set(btn, st);
  btn.addEventListener('click', st.onClick);
}

export function destroy(btn) {
  const st = state.get(btn);
  if (!st) return;
  btn.removeEventListener('click', st.onClick);
  st.settle();
  state.delete(btn);
}
