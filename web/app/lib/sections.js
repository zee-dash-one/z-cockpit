// Tabs (sections) per screen: the 2nd hash segment that names a page inside a screen (#/portfolio/<slug>/<aba>, #/agentes/<aba>).
import { INFRA_SECTION_IDS, INFRA_SECTION_ALIASES } from "./pulse.js";

export const SECTIONS = {
  infra: INFRA_SECTION_IDS,
  portfolio: ["tarefas", "saude", "bancos", "segredos", "memoria", "prds"],
  agentes: ["fila", "execucoes", "propostas", "acessos", "skills"],
  conhecimento: ["incidentes", "eventos"],
  tarefas: ["complexas", "recorrentes", "prompts"],
  rotinas: ["pipe"],
  notificacoes: ["canais", "regras", "catalogo"],
  "9router": ["combos", "provedores", "modelos", "radar", "top3"],
};
/** Old anchors that now live inside another tab. */
export const SECTION_ALIASES = INFRA_SECTION_ALIASES;

/** The section id for a screen and a raw hash segment ("Rede" -> "rede", "servicos" -> "host"), or null. */
export function sectionFor(name, raw) {
  const list = Object.hasOwn(SECTIONS, name) ? SECTIONS[name] : null;
  if (!list) return null;
  const id = String(raw || "").toLowerCase();
  const sec = SECTION_ALIASES[id] || id;
  return list.includes(sec) ? sec : null;
}
