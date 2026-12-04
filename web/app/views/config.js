// Configuração: links to the pages that edit things, and the effective signal ruler (read only).
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { panel, chip, blockError, empty, link } from "../lib/ui.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.slowMs };

const SIGNAL = { quota: "Cota de agentes", commit: "Último commit", backup: "Backup", cert: "Certificado", uptime: "Uptime", deploy: "Deploy", database: "Banco de dados", secrets_rotation: "Rotação de segredos" };
const FIELD = {
  warn_pct: "aviso a partir de (%)", danger_pct: "perigo acima de (%)", warn_days: "aviso (dias)", danger_days: "perigo (dias)", warn_days_left: "aviso, dias restantes", danger_days_left: "perigo, dias restantes",
  warn_failures: "aviso (falhas seguidas)", danger_failures: "perigo (falhas seguidas)", warn_days_without: "aviso, dias sem deploy", warn_budget_pct: "aviso, % do orçamento", danger_budget_pct: "perigo, % do orçamento",
  wal_warn_mb: "WAL alto (MB)", freelist_warn_pct: "fragmentação (%)", quick_check_small_days: "check de banco pequeno (dias)", quick_check_large_days: "check de banco grande (dias)", quick_check_large_mb: "banco grande a partir de (MB)", skip_check_above_mb: "pular check acima de (MB)",
};

export default {
  title: "Configuração",

  load() { return loadAll({ thresholds: () => api("settings/thresholds") }); },

  render(r) {
    return h("div", { class: "app-screen" },
      h("div", { class: "app-cols" },
        panel({ title: "Faixas dos sinais" }, h("p", null, "Quem define o que é aviso e perigo é você. A régua é única e vale para o RAG dos projetos e para a tela Infra."),
          h("a", { class: "z-btn z-btn--primary", href: "/cockpit/config/" }, "Editar as faixas")),
        panel({ title: "Revisão" }, h("p", null, "Revisar o que o cockpit mostra e confirmar o que está certo."), h("a", { class: "z-btn", href: "/cockpit/revisao/" }, "Abrir a revisão"))),
      rulerPanel(r.thresholds));
  },
};

function rulerPanel(res) {
  if (!res.ok) return panel({ title: "Faixas efetivas" }, blockError("Faixas indisponíveis", res.error));
  const { effective = {}, overrides = {} } = res.data;
  const cards = Object.entries(effective).map(([sig, vals]) => panel({ title: SIGNAL[sig] || sig, meta: vals.enabled === false ? chip("neutral", "desligado") : chip("info", "ligado") },
    h("dl", { class: "app-signals" }, Object.entries(vals).filter(([k]) => k !== "enabled").flatMap(([k, v]) => [
      h("dt", null, FIELD[k] || k), h("dd", null, String(v), overrides[sig] && k in overrides[sig] ? " (alterado)" : ""),
    ]))));
  return h("div", { class: "z-stack z-gap-3" }, h("div", { class: "app-head" }, h("h2", null, "Faixas efetivas"), h("span", { class: "app-sub" }, "somente leitura aqui")),
    cards.length ? h("div", { class: "app-cols" }, cards) : empty("Sem faixas."));
}
