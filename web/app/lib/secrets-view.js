// Segredos do projeto (zvault, fase 3): metadata only, grouped by environment; reveal of dev/homol to the clipboard.
// Rules (z-vault/.docs/cofre.md, .docs/seguranca.md):
// - the page never shows, stores or logs a value: a revealed value goes straight to the clipboard and is cleared after
//   `clipboard_ttl_s`; it never enters the DOM, sessionStorage/localStorage or the console. No clipboard = error, no fallback.
// - prod is never revealed in the browser: the row shows the `zvault get` command for the terminal.
// - there is no rotation control here (rotation is only `zvault rotate` in the terminal).
// - one status per row (icon + colour + words, status-ui.js); "rotação vencida" is that status, not a chip.
import { h } from "./dom.js";
import { panel, empty, blockError, alertBox, button, confirmDialog } from "./ui.js";
import { status } from "./status-ui.js";
import { agoText } from "./format.js";
import { errorMessage } from "./errors.js";

export const ENVS = ["dev", "homol", "prod"];
export const ENV_LABEL = { dev: "dev", homol: "homol", prod: "prod" };
const SENS_WORD = { secret: "segredo", config: "configuração", public: "público" };

/** Items grouped by environment, in dev → homol → prod order; empty environments are left out. */
export function groupByEnv(items) {
  const out = [];
  for (const env of ENVS) {
    const list = (items || []).filter((i) => i.env === env);
    if (list.length) out.push({ env, label: ENV_LABEL[env], items: list });
  }
  return out;
}

/** One status per secret: { kind, words }. Never "ok" unless present with a green level. */
export function secretState(item) {
  if (!item || item.present === null || item.present === undefined) return { kind: "unknown", words: "sem dado" };
  if (item.present === false) return item.required ? { kind: "fail", words: "ausente no cofre" } : { kind: "unknown", words: "fora do cofre" };
  if (item.rotation && item.rotation.overdue) return { kind: "fail", words: "rotação vencida" };
  if (item.level === "red") return { kind: "fail", words: "atenção" };
  if (item.level === "yellow") return { kind: "warn", words: "rotação perto do prazo" };
  if (item.level === "green") return { kind: "ok", words: "em dia" };
  return { kind: "unknown", words: "sem dado" };
}

/** Vault status (GET /api/projects/{slug}/secrets .vault, or /api/infra .cofre) -> { kind, words }. Locked is a warning, never green. */
export function vaultState(v) {
  if (!v) return { kind: "unknown", words: "sem dado" };
  if (v.state === "na") return { kind: "na", words: "cofre não configurado" };
  if (v.state === "failed") return { kind: "fail", words: "falha ao ler o cofre" };
  if (v.state === "stale") return { kind: "stale", words: "desatualizado" };
  if (v.state !== "ok") return { kind: "unknown", words: "sem dado" };
  if (v.vault === "locked") return { kind: "warn", words: "cofre trancado" };
  if (v.vault === "open") return { kind: "ok", words: "cofre destrancado" };
  return { kind: "unknown", words: "sem dado" };
}

/** What the row offers: "cli" (prod), "direct" (dev), "confirm" (homol) or "none" (no permission or not present). */
export function revealMode(item, canReveal) {
  if (!item) return "none";
  if (item.env === "prod" || item.reveal === "cli") return "cli";
  if (!canReveal || item.present !== true) return "none";
  return item.env === "homol" || item.reveal === "confirm" ? "confirm" : "direct";
}

/** Facts of a row, as plain text: sensitivity, value age, last use, deadline, required. */
export function secretFacts(item, now = Date.now()) {
  const parts = [SENS_WORD[item.sensitivity] || item.sensitivity || "segredo"];
  if (item.present) {
    parts.push(item.last_rotated_at ? `valor trocado ${agoText(item.last_rotated_at, now)}` : "troca do valor sem data");
    parts.push(item.last_used_at ? `último uso ${agoText(item.last_used_at, now)}` : "nunca usado");
    if (item.rotate_days && item.sensitivity === "secret") parts.push(`prazo de rotação ${item.rotate_days} dias`);
  }
  if (item.required) parts.push("obrigatória (.env.example)");
  return parts.join(" · ");
}

/**
 * Copies `value` to the clipboard and schedules clearing it after `ttlS`. Returns true when copied.
 * Never writes the value anywhere else; with no clipboard API it throws (no DOM fallback).
 */
export async function copyWithExpiry(value, { clipboard, ttlS = 30, setTimer = setTimeout } = {}) {
  if (!clipboard || typeof clipboard.writeText !== "function") throw new Error("área de transferência indisponível neste navegador; use `zvault get` no terminal");
  await clipboard.writeText(value);
  setTimer(() => { clipboard.writeText("").catch(() => {}); }, Math.max(1, ttlS) * 1000);
  return true;
}

/**
 * Reveal flow: POST .../reveal, then copy to the clipboard. Returns a message for the status line (never the value).
 * deps: { api, clipboard, confirm, setTimer } (injectable for tests).
 */
export async function revealToClipboard(slug, item, deps) {
  const mode = revealMode(item, true);
  if (mode === "cli" || mode === "none") return { ok: false, message: "este segredo não é revelado no navegador" };
  let body;
  if (mode === "confirm") {
    const ok = await deps.confirm({ title: `Revelar ${item.key} de homol`, typed: item.key, confirmLabel: "Copiar valor",
      body: "O valor vai para a área de transferência e some depois de alguns segundos. O acesso fica registrado." });
    if (!ok) return { ok: false, message: "cancelado" };
    body = { confirm: item.key };
  }
  const res = await deps.api(`projects/${encodeURIComponent(slug)}/secrets/${encodeURIComponent(item.id)}/reveal`, { method: "POST", body });
  const ttl = (res && res.clipboard_ttl_s) || 30;
  try {
    await copyWithExpiry(res.value, { clipboard: deps.clipboard, ttlS: ttl, setTimer: deps.setTimer });
  } finally {
    if (res) res.value = undefined;
  }
  return { ok: true, message: `${item.env}/${item.key} copiado; a área de transferência é limpa em ${ttl} s` };
}

function rowAction(slug, item, canReveal, deps, statusLine) {
  const mode = revealMode(item, canReveal);
  if (mode === "cli") return h("span", { class: "app-sub" }, "só no terminal: ", h("code", { class: "app-mono" }, item.cli || `zvault get ${slug} ${item.env} ${item.key}`));
  if (mode === "none") return null;
  const btn = button("Copiar valor", { onclick: async () => {
    btn.disabled = true;
    statusLine.replaceChildren();
    try {
      const r = await revealToClipboard(slug, item, deps);
      statusLine.replaceChildren(h("span", { class: "app-sub" }, r.message));
    } catch (err) {
      statusLine.replaceChildren(alertBox("fail", "Não revelou", errorMessage(err)));
    } finally {
      btn.disabled = false;
    }
  } });
  btn.setAttribute("aria-label", `Copiar o valor de ${item.env}/${item.key}`);
  return btn;
}

/**
 * Panel of the "Segredos" tab. `res` is the loadAll block of GET /api/projects/{slug}/secrets.
 * deps: { api, clipboard, confirm, setTimer } (defaults: cockpit api, navigator.clipboard, confirmDialog).
 */
export function secretsPanel(res, slug, deps = {}) {
  if (!res || !res.ok) return panel({ title: "Segredos" }, blockError("Segredos indisponíveis", res && res.error));
  const d = res.data || {};
  const items = d.items || [];
  const vs = vaultState(d.vault);
  const meta = status({ kind: vs.kind, words: vs.words, ageS: d.vault ? d.vault.age_s : null, at: d.vault ? d.vault.observed_at : null });
  const statusLine = h("div", { class: "z-stack z-gap-2", role: "status" });
  const full = {
    clipboard: deps.clipboard !== undefined ? deps.clipboard : (globalThis.navigator && globalThis.navigator.clipboard),
    confirm: deps.confirm || confirmDialog, api: deps.api, setTimer: deps.setTimer,
  };
  const notes = [];
  if (d.vault && d.vault.vault === "locked") notes.push(alertBox("warn", "Cofre trancado", "Os dados abaixo são da última leitura com o cofre aberto. Para destrancar: zvault unlock no terminal."));
  if (d.vault && d.vault.state === "na") notes.push(alertBox("info", "Cofre não configurado", "O cockpit ainda não tem o consumer_token do zvault; nada aqui é observado. Passo a passo em Infra & Quotas › Cofre (#/infra/cofre)."));
  if (d.vault && d.vault.state === "failed") notes.push(alertBox("fail", "Falha ao ler o cofre", d.vault.reason || "sem detalhe"));
  const groups = groupByEnv(items);
  const groupEl = (g) => h("section", { class: "z-stack z-gap-2", "aria-labelledby": `sec-${g.env}` },
    h("h3", { id: `sec-${g.env}` }, g.env === "prod" ? "prod (só no terminal)" : g.env === "homol" ? "homol (com confirmação)" : "dev"),
    h("ul", { class: "app-items" }, g.items.map((i) => {
      const st = secretState(i);
      return h("li", { "data-secret": `${i.env}/${i.key}` },
        h("div", { class: "app-row" }, h("span", { class: "app-grow app-break app-mono" }, i.key), status({ kind: st.kind, words: st.words, showAge: false }), rowAction(slug, i, d.can_reveal, full, statusLine)),
        h("span", { class: "app-sub" }, secretFacts(i)),
        i.level === "red" || i.level === "yellow" ? h("span", { class: "app-sub" }, i.reason) : null);
    })));
  const access = (d.access || []).slice(0, 10);
  return [
    panel({ title: "Segredos", meta },
      ...notes,
      h("p", { class: "app-sub" }, d.can_reveal ? "Valores de dev e homol vão para a área de transferência (homol pede o nome da chave). prod sai só pelo terminal."
        : `Sem revelar aqui${d.reveal_refusal ? `: ${d.reveal_refusal}` : ""}. Rotação só no terminal (zvault rotate).`),
      statusLine,
      groups.length ? groups.map(groupEl) : empty("Nenhum segredo deste projeto no cofre.")),
    panel({ title: "Acessos recentes", meta: String(access.length) },
      access.length ? h("ul", { class: "app-items" }, access.map((a) => h("li", null,
        h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, `${a.env}/${a.key}`), status({ kind: a.result === "ok" ? "ok" : a.result === "denied" ? "warn" : "fail", words: a.result === "ok" ? "revelado" : a.result === "denied" ? "recusado" : "erro", showAge: false })),
        h("span", { class: "app-sub" }, `${a.actor} · ${agoText(a.ts)}`)))) : empty("Nenhum acesso registrado.")),
  ];
}

/** Infra & Quotas "Cofre" tab: vault state, counts and the items that need attention (no values, no actions). */
export function cofrePanel(c) {
  if (!c) return panel({ title: "Cofre" }, empty("sem dado"));
  const vs = vaultState(c);
  const n = c.counts || {};
  const attention = c.attention || [];
  return panel({ title: "Cofre", meta: status({ kind: vs.kind, words: vs.words, ageS: c.age_s, at: c.observed_at }) },
    h("p", { class: "app-sub" }, c.reason || ""),
    h("div", { class: "app-stats" },
      ...[["Segredos presentes", n.present], ["Obrigatórias ausentes", n.missing_required, "fail"], ["Rotação vencida", n.overdue, "fail"], ["Perto do prazo", n.near_due, "warn"]]
        .map(([label, v, tone]) => h("div", { class: "app-stat", "data-tone": v && tone ? tone : undefined }, h("span", { class: "app-stat__label" }, label), h("strong", { class: "app-stat__value app-num" }, typeof v === "number" ? String(v) : "sem dado")))),
    attention.length ? h("ul", { class: "app-items" }, attention.map((a) => h("li", null,
      h("div", { class: "app-row" }, h("a", { class: "app-link app-grow", href: `#/portfolio/${encodeURIComponent(a.project)}/segredos` }, `${a.project} · ${a.env}/${a.key}`),
        status({ kind: a.level === "red" ? "fail" : "warn", words: /rotação vencida/.test(a.reason || "") ? "rotação vencida" : a.level === "red" ? "atenção" : "perto do prazo", showAge: false })),
      h("span", { class: "app-sub" }, a.reason || ""))))
      : empty(vs.kind === "ok" ? "Nenhuma pendência de rotação ou chave ausente." : "Nada a listar."),
    h("p", { class: "app-sub" }, "Rotação só no terminal (zvault rotate). O cockpit guarda só metadados, nunca o valor."));
}

// ---------------------------------------------------------------- guide (how to create and register the vault)

const RUN = "cd /opt/z-vault && sudo -u zvault /usr/bin/python3 -m zvault";
export const VAULT_GUIDE = [
  { title: "Antes de começar", text: "Todo comando que pede senha precisa de um terminal de verdade (janela de terminal ou SSH). Não funciona pelo ! do Claude Code nem por script: o cofre recusa senha sem terminal, de propósito. Nunca cole a senha em chat, arquivo ou comando; guarde-a no gerenciador de senhas. Sem ela não há recuperação.", cmds: [] },
  { title: "1. Criar o cofre (uma vez)", text: "Como melchior. A pasta /opt/data/z-vault não pode existir antes. Senha com no mínimo 12 caracteres, digitada duas vezes.", cmds: ["cd /data/git/z-one/z-vault && /usr/bin/python3 -m zvault init"] },
  { title: "2. Instalar o broker (uma vez)", text: "Cria o usuário zvault, copia o código e liga o serviço, que sobe trancado. Depois disso o cofre é do usuário zvault e todo comando com senha roda como ele.", cmds: [
    "sudo useradd --system --no-create-home --shell /usr/sbin/nologin --gid zcockpit zvault",
    "sudo mkdir -p /opt/z-vault && git -C /data/git/z-one/z-vault archive HEAD zvault | sudo tar -x -C /opt/z-vault && sudo chown -R root:root /opt/z-vault",
    "sudo chown -R zvault:zcockpit /opt/data/z-vault && sudo chmod 0700 /opt/data/z-vault",
    "sudo install -m 0644 /data/git/z-one/z-vault/deploy/zvault-broker.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now zvault-broker"] },
  { title: "3. Destrancar (sempre que o broker reiniciar ou passar 15 min parado)", text: "O broker tranca sozinho por ociosidade. Confira com status; para trancar na hora, use lock.", cmds: [`${RUN} unlock`, `${RUN} status`] },
  { title: "4. Ligar o cockpit (uma vez)", text: "Gera o token de leitura e entrega ao cockpit. Não use /tmp: a pasta precisa ser do usuário zvault e fechada. Não abra o arquivo do token.", cmds: [
    "sudo install -d -o zvault -g zcockpit -m 0700 /var/tmp/zvault-ct",
    `${RUN} consumer-token --out /var/tmp/zvault-ct/ct`,
    "sudo install -o zcockpit -g zcockpit -m 0400 /var/tmp/zvault-ct/ct /etc/z-cockpit/zvault.token && sudo shred -u /var/tmp/zvault-ct/ct && sudo rmdir /var/tmp/zvault-ct",
    "echo 'COCKPIT_ZVAULT_TOKEN_FILE=/etc/z-cockpit/zvault.token' | sudo tee -a /etc/z-cockpit/cockpit.env && sudo systemctl restart z-cockpit.service"] },
  { title: "5. Guardar segredos (dia a dia)", text: "namespace = projeto, env = dev, homol ou prod, key = nome da variável. O valor é pedido por digitação. O cockpit só lê metadados; rotação é só no terminal.", cmds: [`${RUN} set z-cockpit prod API_KEY --sensitivity secret --rotate-days 90`, `${RUN} list`, `${RUN} rotate z-cockpit prod API_KEY`] },
  { title: "Problemas comuns", text: "\"stdin não é um terminal\": rodou fora de um terminal. \"diretório de destino precisa ser seu e fechado\": --out em /tmp. Cofre voltou a \"trancado\": auto-lock, rode unlock. \"Cofre não configurado\": falta o token ou a variável do passo 4. Trocar a senha: zvault passwd e depois refazer o passo 4. Guia completo: .docs/tutorial.md no repositório z-vault.", cmds: [] },
];

/** Collapsible step-by-step guide to create and register the vault. Static text only (no data from the API). */
export function vaultGuidePanel() {
  const step = (s) => h("details", { class: "app-kn-group" },
    h("summary", { class: "app-kn-head" }, h("strong", null, s.title)),
    h("div", { class: "z-stack z-gap-2 app-guide-body" },
      h("p", { class: "app-sub" }, s.text),
      s.cmds.map((c) => h("pre", { class: "app-mono app-cmd" }, c))));
  return panel({ title: "Como criar e registrar o cofre", meta: "tutorial" }, VAULT_GUIDE.map(step));
}
