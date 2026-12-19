// Cliente mínimo da API do z-cockpit para as páginas web (casca, revisão, configuração).
// Publicado em /cockpit/lib/cockpit-api.js. Sem dependências.
//
// Uso (módulo):
//   import { api, me, mountSession } from "/cockpit/lib/cockpit-api.js";
//   const projetos = await api("projects");                       // GET
//   await api("projects/z-cockpit", { method: "PATCH", body: { next_action: "..." } });
//   mountSession(document.querySelector("#sessao"));              // "entrar" ou "hil · sair"
//
// Regras:
// - Envia o cookie de sessão (credentials: same-origin). O servidor checa a Origem; nada a fazer aqui.
// - 401 em escrita: leva ao login com ?next= (volta para esta página depois de entrar).
// - 403: levanta ApiError com a mensagem do servidor (qual ação/escopo falta).
// - Nunca guarda senha nem token no navegador.

const BASE = "/cockpit/api/";
const LOGIN = "/cockpit/login/";

export class ApiError extends Error {
  constructor(status, detail, data = null) {
    super(typeof detail === "string" ? detail : JSON.stringify(detail));
    this.status = status;
    this.detail = detail;
    this.data = data;
  }
}

export function loginUrl() {
  return LOGIN + "?next=" + encodeURIComponent(location.pathname + location.search + location.hash);
}

export async function api(path, { method = "GET", body, redirectOn401 = true } = {}) {
  const opts = { method, credentials: "same-origin", headers: { Accept: "application/json" } };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(BASE + String(path).replace(/^\/+/, ""), opts);
  let data = null;
  try { data = await res.json(); } catch (_) { /* corpo vazio */ }
  if (res.ok) return data;
  if (res.status === 401 && method !== "GET" && redirectOn401) {
    location.assign(loginUrl());
  }
  throw new ApiError(res.status, data && data.detail !== undefined ? data.detail : res.statusText, data);
}

export async function me() {
  try {
    const data = await api("auth/me", { redirectOn401: false });
    return data.principal || null;
  } catch (e) {
    if (e.status === 401) return null;
    throw e;
  }
}

export async function logout() {
  try { await api("auth/logout", { method: "POST", redirectOn401: false }); } catch (_) { /* já sem sessão */ }
}

// Mostra "entrar" (sem sessão) ou "<usuário> · sair" no elemento dado.
export async function mountSession(el) {
  if (!el) return null;
  const who = await me().catch(() => null);
  el.textContent = "";
  if (!who) {
    const a = document.createElement("a");
    a.href = loginUrl();
    a.textContent = "entrar";
    el.append(a);
    return null;
  }
  const name = document.createElement("span");
  name.textContent = (who.display || who.id) + " · ";
  const out = document.createElement("a");
  out.href = "#";
  out.textContent = "sair";
  out.addEventListener("click", async (ev) => {
    ev.preventDefault();
    await logout();
    mountSession(el);
  });
  el.append(name, out);
  return who;
}
