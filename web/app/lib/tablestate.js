// Keeps the state of zui tables (search text, sort, page size, page) across a re-render. Tables carry data-table-id.
// Restoring replays what the user did through the table's own controls, so zui.js stays the only owner of the behaviour.

export function captureTables(root) {
  const state = new Map();
  for (const panel of root.querySelectorAll("[data-table-id]")) {
    const id = panel.getAttribute("data-table-id");
    if (!id) continue;
    const ths = [...panel.querySelectorAll("thead th")];
    const sorted = ths.findIndex((th) => ["ascending", "descending"].includes(th.getAttribute("aria-sort")));
    const current = panel.querySelector('.z-pagination [aria-current="page"]');
    state.set(id, {
      q: panel.querySelector('input[type="search"]')?.value || "",
      size: panel.querySelector("[data-z-size-select]")?.value || "",
      sortIndex: sorted,
      sortDir: sorted >= 0 ? ths[sorted].getAttribute("aria-sort") : "",
      page: current ? current.getAttribute("data-go") : "",
    });
  }
  return state;
}

export function restoreTables(root, state) {
  if (!state || !state.size) return;
  for (const panel of root.querySelectorAll("[data-table-id]")) {
    const s = state.get(panel.getAttribute("data-table-id"));
    if (!s) continue;
    const search = panel.querySelector('input[type="search"]');
    if (search && s.q) { search.value = s.q; search.dispatchEvent(new Event("input", { bubbles: true })); }
    const size = panel.querySelector("[data-z-size-select]");
    if (size && s.size && size.value !== s.size) { size.value = s.size; size.dispatchEvent(new Event("change", { bubbles: true })); }
    if (s.sortIndex >= 0) {
      const btn = panel.querySelectorAll("thead th")[s.sortIndex]?.querySelector(".z-table__sort");
      if (btn) { btn.click(); if (s.sortDir === "descending") btn.click(); }
    }
    if (s.page && s.page !== "1") panel.querySelector(`.z-pagination [data-go="${CSS.escape(s.page)}"]`)?.click();
  }
}
