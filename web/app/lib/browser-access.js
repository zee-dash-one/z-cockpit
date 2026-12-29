import { clean, h } from "./dom.js";

const ENDPOINT = "/cockpit/api/browser-access";
const LOGIN = "/cockpit/login/?next=/cockpit/app/%23/infra/rede";
const ELEMENT = "cockpit-browser-access";
const POLL_MS = 30_000;
const PENDING_MS = 3_000;
const labels = { open: "Aberto", closed: "Fechado", unavailable: "Indisponível" };
const styles = `
  :host { display: block; min-width: 0; }
  section {
    box-sizing: border-box;
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: .75rem 1rem;
    padding: .875rem 1rem;
    border: 1px solid var(--z-border-subtle, #384458);
    border-radius: var(--z-radius, 8px);
    color: var(--z-text, #f1f5f9);
    background: var(--z-surface, #151e2c);
    overflow-wrap: anywhere;
    font: 400 .875rem/1.4 system-ui, sans-serif;
  }
  h2, p { margin: 0; }
  h2 { font-size: 1rem; }
  .context { color: var(--z-text-2, #b9c6d9); }
  .status { display: flex; align-items: baseline; flex-wrap: wrap; gap: .25rem .625rem; }
  .state { font-weight: 650; }
  time { font-variant-numeric: tabular-nums; }
  .note { flex-basis: 100%; color: var(--z-text-2, #b9c6d9); }
  button, a {
    box-sizing: border-box;
    min-height: 44px;
    padding: .5rem .75rem;
    border-radius: 6px;
    font: inherit;
    font-weight: 650;
  }
  button {
    border: 1px solid currentColor;
    color: inherit;
    background: transparent;
    cursor: pointer;
  }
  button[data-action="close"] { color: var(--z-warn, #ffd28e); }
  button:hover:not(:disabled) { background: var(--z-surface-hover, #293648); }
  button:disabled { opacity: .65; cursor: default; }
  a { display: inline-flex; align-items: center; color: var(--z-text, #f1f5f9); }
  :focus-visible { outline: 2px solid currentColor; outline-offset: 3px; }
  [hidden] { display: none !important; }
`;

function setText(node, value) {
  if (node.textContent !== value) node.textContent = value;
}

function createPanel(element) {
  const title = h("h2", { id: "access-title" }, "Acesso local");
  const status = h("span", { class: "state", role: "status" }, "Verificando acesso…");
  const countdown = h("time", { role: "timer", "aria-label": "Tempo restante", hidden: true });
  const note = h("p", { class: "note", role: "status", hidden: true });
  const action = h("button", { type: "button", hidden: true });
  const login = h("a", { href: LOGIN, target: "_blank", rel: "noopener noreferrer", hidden: true }, "Entrar no cockpit");
  element.attachShadow({ mode: "open", delegatesFocus: true }).append(
    h("style", null, styles),
    h("section", { "aria-labelledby": "access-title" },
      h("div", null, title, h("p", { class: "context" }, "Firefox → Preparo Urbano")),
      h("div", { class: "status" }, status, countdown),
      action, login, note)
  );

  let access = null;
  let deadline = 0;
  let active = false;
  let signedOut = false;
  let changing = false;
  let read = null;
  let poll = null;
  let tick = null;
  let feedback = "";
  let readError = false;
  const visible = () => document.visibilityState === "visible";

  function renderTime() {
    const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
    setText(countdown, [Math.floor(remaining / 60), remaining % 60]
      .map((part) => String(part).padStart(2, "0")).join(":"));
  }

  function render() {
    const state = access?.state;
    const open = state === "open";
    const pending = access?.pending;
    login.hidden = !signedOut;
    action.hidden = signedOut || (!open && state !== "closed");
    action.disabled = changing || Boolean(pending);
    action.setAttribute("data-action", open ? "close" : "open");
    setText(action, open ? "Fechar agora" : "Liberar por 1 hora");
    countdown.hidden = signedOut || !open;
    if (open) renderTime();
    setText(status, signedOut ? "Sessão necessária" : labels[state] || "Verificando acesso…");
    const transition = pending === "open" ? "Liberando acesso…" : pending === "close" ? "Fechando acesso…" : "";
    const message = signedOut ? "Entre em outra aba e volte para atualizar o acesso."
      : transition || (readError ? "Não foi possível atualizar o estado do acesso." : feedback || clean(access?.error));
    setText(note, message);
    note.hidden = !message;
  }

  function stopTimers() {
    clearTimeout(poll);
    clearInterval(tick);
  }

  function schedule() {
    stopTimers();
    if (!active || !visible() || signedOut) return;
    const wait = access?.pending ? PENDING_MS : POLL_MS;
    const remaining = deadline - Date.now();
    poll = setTimeout(refresh, access?.state === "open" && remaining > 0 ? Math.min(wait, remaining) : wait);
    if (access?.state === "open") tick = setInterval(renderTime, 1_000);
  }

  async function refresh() {
    if (!active || !visible() || changing || read) return;
    const request = new AbortController();
    read = request;
    try {
      const response = await fetch(ENDPOINT, {
        method: "GET", credentials: "same-origin", cache: "no-store", signal: request.signal,
      });
      const next = response.ok ? await response.json() : null;
      if (request.signal.aborted) return;
      signedOut = response.status === 401;
      readError = false;
      if (signedOut) {
        access = null;
      } else if (next && Object.hasOwn(labels, next.state)) {
        access = next;
        deadline = Date.now() + Math.max(0, next.remaining_seconds || 0) * 1_000;
      } else {
        readFailed();
      }
    } catch {
      if (!request.signal.aborted) readFailed();
    } finally {
      if (read === request) {
        read = null;
        render();
        schedule();
      }
    }
  }

  function readFailed() {
    if (access?.state !== "open") access = { state: "unavailable" };
    readError = true;
  }

  action.addEventListener("click", async () => {
    if (action.hidden || action.disabled) return;
    read?.abort();
    read = null;
    changing = true;
    feedback = "";
    render();
    const requested = access.state === "open" ? "close" : "open";
    try {
      const response = await fetch(ENDPOINT, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: requested }),
      });
      if (response.status === 202) access = { ...access, pending: requested };
      else if (response.status === 401) signedOut = true;
      else if (response.status === 409) feedback = "O acesso foi alterado em outra sessão.";
      else if (response.status === 503) feedback = "O controle de acesso está indisponível.";
      else feedback = "Não foi possível alterar o acesso.";
    } catch {
      feedback = "Não foi possível confirmar a alteração.";
    } finally {
      changing = false;
      render();
      await refresh();
    }
  });

  function visibilityChanged() {
    if (visible()) refresh();
    else {
      stopTimers();
      read?.abort();
      read = null;
    }
  }

  render();
  return {
    connect() {
      if (active) return;
      active = true;
      document.addEventListener("visibilitychange", visibilityChanged);
      window.addEventListener("focus", refresh);
      refresh();
    },
    disconnect() {
      // A soft Cockpit refresh can move this node into another wrapper in the same turn.
      queueMicrotask(() => {
        if (element.isConnected) return;
        active = false;
        stopTimers();
        read?.abort();
        read = null;
        document.removeEventListener("visibilitychange", visibilityChanged);
        window.removeEventListener("focus", refresh);
      });
    },
  };
}

export function browserAccess() {
  if (!customElements.get(ELEMENT)) {
    customElements.define(ELEMENT, class extends HTMLElement {
      #panel = createPanel(this);

      connectedCallback() { this.#panel.connect(); }
      disconnectedCallback() { this.#panel.disconnect(); }
    });
  }
  return document.createElement(ELEMENT);
}
