// The document editor as a full-screen window: a <dialog class="z-docedit"> around docShell(). Used by the task editor and by
// every generic form (crud.js). Closing with unsaved changes asks first; Esc follows the same rule. See doc-shell.js for options.
import { docShell } from "./doc-shell.js";
import { h } from "./dom.js";

/**
 * docWindow({ ...docShell options, isDirty, confirmClose, onClose }) -> { dlg, body (the main column), shell, selectTab, close, setPrimary, setAsk, requestClose }
 */
export function docWindow({ isDirty = () => false, confirmClose = null, onClose = () => {}, ...shellOpts } = {}) {
  const dlg = h("dialog", { class: "z-docedit" });
  let closing = false;
  async function requestClose() {
    if (closing) return;
    if (isDirty() && confirmClose) {
      closing = true;
      const ok = await confirmClose();
      closing = false;
      if (!ok) return;
    }
    close();
  }
  function close() { if (dlg.open) dlg.close(); else dlg.remove(); }
  const shell = docShell({ ...shellOpts, host: dlg, onCloseClick: () => requestClose() });
  dlg.setAttribute("aria-labelledby", shell.titleId);
  dlg.addEventListener("cancel", (e) => { e.preventDefault(); requestClose(); }); // Esc
  dlg.addEventListener("close", () => { dlg.remove(); onClose(); });
  document.body.appendChild(dlg);
  if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
  return { dlg, body: shell.main, shell, selectTab: shell.selectTab, close, setPrimary: shell.setPrimary, setAsk: shell.setAsk, requestClose };
}
