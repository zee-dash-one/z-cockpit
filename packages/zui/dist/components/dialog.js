// dialog: the trigger of a modal <dialog class="z-dialog">. <button data-z="dialog" data-z-target="id"> opens the dialog
// with that id through showModal() (the browser traps focus and closes it on Esc). The dialog is wired the first time it
// opens: a click on the backdrop (the click lands on the <dialog> itself, outside its box) and a [data-z-close] button
// close it (the button's value becomes the returnValue; the backdrop closes with "cancel"), and when it closes focus goes
// back to the trigger that opened it. Buttons of a <form method="dialog"> need no script to close it.
// Without JS the trigger does nothing; the docs show the same dialog as an open, non-modal preview.
const triggers = new WeakMap(); // trigger -> click handler
const opener = new WeakMap();   // dialog -> the trigger that opened it last
const wired = new WeakMap();    // dialog -> { onClick, onClose, onDown }
const pressed = new WeakMap();  // dialog -> target of the last pointerdown

function targetOf(trigger) {
  const id = trigger.getAttribute('data-z-target');
  if (!id) return null;
  const doc = trigger.ownerDocument;
  return doc?.getElementById?.(id) ?? trigger.getRootNode?.()?.querySelector?.(`#${id}`) ?? null;
}

function wire(dlg) {
  if (wired.has(dlg)) return;
  const onClick = (e) => {
    const closer = e.target?.closest?.('[data-z-close]');
    if (closer && dlg.contains(closer)) {
      dlg.close(closer.value ?? '');
      return;
    }
    if (e.target !== dlg || pressed.get(dlg) !== dlg) return; // a drag that began inside must not close it
    const r = dlg.getBoundingClientRect();
    const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
    if (!inside) dlg.close('cancel');
  };
  const onClose = () => opener.get(dlg)?.focus();
  const onDown = (e) => pressed.set(dlg, e.target);
  dlg.addEventListener('pointerdown', onDown);
  dlg.addEventListener('click', onClick);
  dlg.addEventListener('close', onClose);
  wired.set(dlg, { onClick, onClose, onDown });
}

export function init(trigger) {
  if (triggers.has(trigger)) return;
  const onClick = () => {
    const dlg = targetOf(trigger);
    if (!dlg || typeof dlg.showModal !== 'function') return;
    wire(dlg);
    opener.set(dlg, trigger);
    dlg.returnValue = '';
    dlg.showModal();
  };
  triggers.set(trigger, onClick);
  trigger.addEventListener('click', onClick);
}

export function destroy(trigger) {
  const onClick = triggers.get(trigger);
  if (onClick) trigger.removeEventListener('click', onClick);
  triggers.delete(trigger);
  const dlg = targetOf(trigger);
  const w = dlg && wired.get(dlg);
  if (w) {
    dlg.removeEventListener('pointerdown', w.onDown);
    dlg.removeEventListener('click', w.onClick);
    dlg.removeEventListener('close', w.onClose);
    wired.delete(dlg);
  }
}
