// Configuração: links to the pages that edit things, and the effective signal ruler (read only).
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { panel, blockError, empty, link } from "../lib/ui.js";
import { status } from "../lib/status-ui.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.slowMs };

const SIGNAL = { quota: "Cota de agentes", commit: "Último commit", backup: "Backup", cert: "Certificado", uptime: "Uptime", deploy: "Deploy", database: "Banco de dados", secrets_rotation: "Rotação de segredos", disk: "Disco" };
const FIELD = {
  warn_pct: "aviso a partir de", danger_pct: "perigo a partir de", warn_days: "aviso a partir de", danger_days: "perigo a partir de", warn_days_left: "aviso, dias restantes", danger_days_left: "perigo, dias restantes",
  warn_failures: "aviso (falhas seguidas)", danger_failures: "perigo (falhas seguidas)", warn_days_without: "aviso, dias sem deploy", warn_budget_pct: "aviso, % do orçamento", danger_budget_pct: "perigo, % do orçamento",
  wal_warn_mb: "WAL alto (MB)", freelist_warn_pct: "fragmentação (%)", quick_check_small_days: "check de banco pequeno (dias)", quick_check_large_days: "check de banco grande (dias)", quick_check_large_mb: "banco grande a partir de (MB)", skip_check_above_mb: "pular check acima de (MB)",
};

export default {
  title: "Configuração",

  load() { return loadAll({ thresholds: () => api("settings/thresholds") }); },

  render(r) {
    return h("div", { class: "app-screen" },
      h("div", { class: "app-cols" },
        panel({ title: "Faixas dos sinais" }, h("p", null, "Quem define o que é aviso e perigo é você. A régua é única e vale para o RAG dos projetos e para a tela Infra. As cores de Quotas e Agentes seguem estas faixas."),
          link("/cockpit/config/", "Editar faixas", { class: "z-btn z-btn--primary" })),
        panel({ title: "Revisão" }, h("p", null, "Revisar o que o cockpit mostra e confirmar o que está certo."), link("/cockpit/revisao/", "Abrir a revisão", { class: "z-btn" }))),
      rulerPanel(r.thresholds));
  },
};

function rulerPanel(res) {
  if (!res.ok) return panel({ title: "Faixas efetivas" }, blockError("Faixas indisponíveis", res.error));
  const { effective = {}, units = {} } = res.data;
  // The GET has no sampled_at: the reading time is the arrival time in this browser.
  const read = res.data.sampled_at || new Date().toISOString();
  const cards = Object.entries(effective).map(([sig, vals]) => {
    const enabled = vals.enabled !== false;
    const rows = Object.entries(vals).filter(([k]) => k !== "enabled");
    const body = !enabled ? h("p", null, "desligado")
      : !rows.some(([, v]) => v !== null && v !== undefined) ? h("p", null, "sem faixa configurada")
        : rows.map(([k, v]) => h("div", { class: "z-stack" },
          h("span", null, FIELD[k] || k),
          h("strong", null, v === null || v === undefined ? "sem faixa" : `${v} ${units[sig]?.[k] || ""}`.trim())));
    return panel({ title: SIGNAL[sig] || sig }, body);
  });
  return h("div", { class: "z-stack z-gap-3" },
    h("div", { class: "app-head" }, h("h2", null, "Faixas efetivas"), h("span", { class: "app-sub" }, "somente leitura aqui"), status({ kind: "ok", at: read, live: true })),
    cards.length ? h("div", { class: "app-grid-cards" }, cards) : empty("Sem faixas."));
}
