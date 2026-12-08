// Registry of runnable agents (GET api/executors). It updates the lists the screens already share, in place;
// if the API cannot be read, the factory list stays.
import { SCREEN_AGENTS, DISABLED, CARD_INFO } from "./agents-view.js";
import { ASK_AGENTS } from "./agent-ask.js";
import { AGENT_PROVIDER } from "./smart-search.js";

export const EXECUTOR_DEFAULTS = [
  ["claude", "Claude"], ["codex", "Codex"], ["gemini", "Gemini"], ["opencode", "OpenCode"], ["agy", "Antigravity"],
  ["malice", "MALICE"], ["grok", "Grok Build"],
].map(([slug, name], i) => ({ slug, name, type: slug, model: null, effort: null, enabled: true, position: i + 1 }));

const ASK_FACTORY = ASK_AGENTS.map((a) => ({ ...a }));
const PROVIDER_FACTORY = { ...AGENT_PROVIDER };

export const setupText = (x) => ([x.model, x.effort ? `esforço ${x.effort}` : null].filter(Boolean).join(" · ") || "modelo e esforço padrão");

export function applyExecutors(list, types = []) {
  const factory = list === EXECUTOR_DEFAULTS;
  SCREEN_AGENTS.splice(0, SCREEN_AGENTS.length, ...list.map((x) => x.slug));
  DISABLED.clear();
  CARD_INFO.clear();
  for (const x of list) {
    if (!x.enabled) DISABLED.add(x.slug);
    if (!factory) CARD_INFO.set(x.slug, { name: x.name, setup: setupText(x) });
    const type = types.find((t) => t.id === x.type);
    if (PROVIDER_FACTORY[x.slug]) AGENT_PROVIDER[x.slug] = PROVIDER_FACTORY[x.slug];
    else if (type) AGENT_PROVIDER[x.slug] = type.label;
  }
  const on = list.filter((x) => x.enabled);
  const ordered = [...on.filter((x) => x.slug === "opencode"), ...on.filter((x) => x.slug !== "opencode")];
  ASK_AGENTS.splice(0, ASK_AGENTS.length, ...(factory ? ASK_FACTORY : ordered.map((x) => ({ value: x.slug, label: x.name }))));
}

/** Reads the registry and applies it. Returns {executors, types}, or null when it could not be read. */
export async function loadExecutors(api) {
  try {
    const data = await api("executors");
    if (!data || !Array.isArray(data.executors) || !data.executors.length) return null;
    applyExecutors(data.executors, data.types || []);
    return data;
  } catch (_) {
    return null;
  }
}

export const configValues = (x) => ({ name: x.name, model: x.model || "", effort: x.effort || "", enabled: !!x.enabled, position: String(x.position ?? 0) });

export function configBody(v) {
  const body = { name: v.name.trim(), model: (v.model || "").trim(), effort: v.effort || "", enabled: !!v.enabled };
  const position = Number(v.position);
  if (String(v.position).trim() !== "" && Number.isInteger(position)) body.position = position;
  return body;
}
