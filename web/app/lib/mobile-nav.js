// Collapsible mobile navigation drawer (<= 900px). Keeps desktop sidebar untouched.
export function initMobileNav(side, toggle, nav) {
  if (!side || !toggle || !nav) return { close() {}, open() {}, toggle() {} };
  const setOpen = (open) => {
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    toggle.setAttribute("aria-label", open ? "Fechar menu de navegação" : "Abrir menu de navegação");
    if (open) side.setAttribute("data-nav-open", "true");
    else side.removeAttribute("data-nav-open");
  };
  const close = () => setOpen(false);
  const open = () => setOpen(true);
  const flip = () => setOpen(toggle.getAttribute("aria-expanded") !== "true");

  toggle.addEventListener("click", flip);
  nav.addEventListener("click", (e) => {
    const target = e && e.target;
    if (target && typeof target.closest === "function" && target.closest("a")) close();
  });
  side.addEventListener("keydown", (e) => {
    if (e && e.key === "Escape" && toggle.getAttribute("aria-expanded") === "true") {
      close();
      if (typeof toggle.focus === "function") toggle.focus();
    }
  });
  setOpen(false);
  return { close, open, toggle: flip };
}
