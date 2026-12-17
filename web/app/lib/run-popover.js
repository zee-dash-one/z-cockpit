// Floating submenu to dispatch a task: agent + level (junior/padrao/senior) + Executar / Cancelar.
// Replaces the full-screen modal so the user keeps screen context. API text enters only through h().
import { h } from "./dom.js";
import { button, nextId } from "./ui.js";
import { errorMessage } from "./errors.js";
import { DISPATCH_TIERS, DEFAULT_TIER, normalizeTier } from "./assign-ui.js";

let activeClose = null;

function describeTier(tiersByAgent, agent, tier) {
  const cfg = tiersByAgent && tiersByAgent[agent] && tiersByAgent[agent][tier];
  if (!cfg) return "modelo e esforço padrão";
  const parts = [cfg.model || null, cfg.effort ? `esforço ${cfg.effort}` : null].filter(Boolean);
  return parts.length ? parts.join(" · ") : "modelo e esforço padrão";
}

function positionPopover(el, anchor) {
  if (!anchor || typeof anchor.getBoundingClientRect !== "function" || typeof window === "undefined") return;
  const r = anchor.getBoundingClientRect();
  const vw = window.innerWidth || 1024;
  const vh = window.innerHeight || 768;
  const w = el.offsetWidth || 260;
  const hgt = el.offsetHeight || 190;
  const right = Math.max(8, Math.min(vw - w - 8, vw - r.right));
  el.style.right = `${right}px`;
  el.style.left = "auto";
  if (r.bottom + 6 + hgt > vh && r.top - 6 - hgt > 0) {
    el.style.top = "auto";
    el.style.bottom = `${vh - r.top + 6}px`;
  } else {
    el.style.bottom = "auto";
    el.style.top = `${Math.max(8, r.bottom + 6)}px`;
  }
}

/**
 * Opens a compact floating popover anchored near `anchor`.
 * Closes on Cancelar, Escape, outside click, or successful submit.
 */
export function openRunPopover({ title = "Executar", agents = [], agent = "", tier = DEFAULT_TIER, tiersByAgent = {}, anchor = null, onSubmit }) {
  if (activeClose) activeClose();
  const aid = nextId("runp-a");
  const tid = nextId("runp-t");
  const initialAgent = agents.includes(agent) ? agent : (agents[0] || "");
  const initialTier = normalizeTier(tier);

  const agentSel = h("select", { id: aid, name: "agent" }, agents.map((a) => h("option", { value: a }, a)));
  agentSel.value = initialAgent;
  const tierSel = h("select", { id: tid, name: "tier" }, DISPATCH_TIERS.map((t) => h("option", { value: t.value }, t.label)));
  tierSel.value = initialTier;

  const hint = h("p", { class: "app-sub app-run-popover__hint" }, describeTier(tiersByAgent, agentSel.value, tierSel.value));
  const errBox = h("p", { class: "app-run-popover__error", role: "alert" });
  const syncHint = () => { hint.textContent = describeTier(tiersByAgent, agentSel.value, tierSel.value); };
  agentSel.addEventListener("change", syncHint);
  tierSel.addEventListener("change", syncHint);

  let closed = false;
  const onDocClick = (e) => {
    if (closed) return;
    if (el.contains && e && e.target && (el.contains(e.target) || (anchor && anchor.contains && anchor.contains(e.target)))) return;
    close();
  };
  const onKey = (e) => {
    if (!closed && e && e.key === "Escape") {
      e.stopPropagation?.();
      close();
      anchor?.focus?.();
    }
  };
  function close() {
    if (closed) return;
    closed = true;
    if (activeClose === close) activeClose = null;
    if (typeof document !== "undefined") {
      document.removeEventListener?.("mousedown", onDocClick, true);
      document.removeEventListener?.("keydown", onKey, true);
    }
    if (el.parentNode) el.parentNode.removeChild(el);
  }
  activeClose = close;

  const cancelBtn = button("Cancelar", { onclick: () => { close(); anchor?.focus?.(); } });
  const runBtn = button("Executar", {
    kind: "primary",
    onclick: async () => {
      if (!agentSel.value) { errBox.textContent = "Escolha o agente."; return; }
      errBox.textContent = "";
      runBtn.disabled = true;
      cancelBtn.disabled = true;
      try {
        await onSubmit({ agent: agentSel.value, tier: tierSel.value });
        close();
      } catch (err) {
        runBtn.disabled = false;
        cancelBtn.disabled = false;
        errBox.textContent = `Não foi possível executar: ${errorMessage(err)}`;
      }
    },
  });

  const el = h("div", { class: "app-run-popover", role: "dialog", "aria-label": title },
    h("strong", { class: "app-run-popover__title" }, title),
    h("label", { class: "z-field__label", for: aid }, "Agente"),
    h("span", { class: "z-input z-select" }, agentSel),
    h("label", { class: "z-field__label", for: tid }, "Nível"),
    h("span", { class: "z-input z-select" }, tierSel),
    hint,
    errBox,
    h("div", { class: "app-actions app-run-popover__actions" }, cancelBtn, runBtn));

  document.body.appendChild(el);
  positionPopover(el, anchor);
  if (typeof document !== "undefined") {
    document.addEventListener?.("mousedown", onDocClick, true);
    document.addEventListener?.("keydown", onKey, true);
  }
  agentSel.focus?.();
  return el;
}
