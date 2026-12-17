// Registry of runnable agents (GET api/executors): the ONE source of the agent lists of every screen (.docs/fonte-unica.md).
// The shared lists (agents-view.js, agent-ask.js, smart-search.js, pulse.js) start empty and are filled here, in place.
// If the API cannot be read they stay empty and the screens say so; no factory list is kept.
import { SCREEN_AGENTS, EXEC_AGENTS, ON_REQUEST_AGENTS, DISABLED, CARD_INFO, AGENT_TIERS } from "./agents-view.js";
import { ASK_AGENTS } from "./agent-ask.js";
import { AGENT_PROVIDER } from "./smart-search.js";
import { QUOTA_PREFIXES } from "./pulse.js";

export const setupText = (x) => ([x.model, x.effort ? `esforço ${x.effort}` : null].filter(Boolean).join(" · ") || "modelo e esforço padrão");

/** Fills every shared list from the registry's answer: list = executors, types = what each type is (on_request, provider, quota_prefixes). */
export function applyExecutors(list, types = []) {
  const typeOf = (x) => types.find((t) => t.id === x.type) || {};
  SCREEN_AGENTS.splice(0, SCREEN_AGENTS.length, ...list.map((x) => x.slug));
  ON_REQUEST_AGENTS.splice(0, ON_REQUEST_AGENTS.length, ...list.filter((x) => typeOf(x).on_request).map((x) => x.slug));
  EXEC_AGENTS.splice(0, EXEC_AGENTS.length, ...list.filter((x) => !typeOf(x).on_request).map((x) => x.slug));
  DISABLED.clear();
  CARD_INFO.clear();
  AGENT_TIERS.clear();
  for (const k of Object.keys(AGENT_PROVIDER)) delete AGENT_PROVIDER[k];
  QUOTA_PREFIXES.clear();
  for (const x of list) {
    const type = typeOf(x);
    if (!x.enabled) DISABLED.add(x.slug);
    CARD_INFO.set(x.slug, { name: x.name, setup: setupText(x) });
    if (x.tiers) AGENT_TIERS.set(x.slug, x.tiers);
    if (type.provider) AGENT_PROVIDER[x.slug] = type.provider;
    for (const prefix of type.quota_prefixes || []) QUOTA_PREFIXES.set(prefix, x.slug);
  }
  const on = list.filter((x) => x.enabled);
  const first = on.filter((x) => typeOf(x).ask_first);   // the cheapest agent leads the "Pedir a um agente" list
  const ordered = [...first, ...on.filter((x) => !first.includes(x))];
  ASK_AGENTS.splice(0, ASK_AGENTS.length, ...ordered.map((x) => ({ value: x.slug, label: x.name })));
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

export const configValues = (x) => {
  const t = x.tiers || {};
  return {
    name: x.name, model: x.model || "", effort: x.effort || "",
    junior_model: (t.junior && t.junior.model) || "", junior_effort: (t.junior && t.junior.effort) || "",
    padrao_model: (t.padrao && t.padrao.model) || "", padrao_effort: (t.padrao && t.padrao.effort) || "",
    senior_model: (t.senior && t.senior.model) || "", senior_effort: (t.senior && t.senior.effort) || "",
    enabled: !!x.enabled, position: String(x.position ?? 0),
  };
};

export function configBody(v) {
  const body = { name: v.name.trim(), model: (v.model || "").trim(), effort: v.effort || "", enabled: !!v.enabled };
  const tiers = {};
  for (const k of ["junior", "padrao", "senior"]) {
    const m = (v[`${k}_model`] || "").trim();
    const e = v[`${k}_effort`] || "";
    if (m || e) tiers[k] = { model: m || null, effort: e || null };
  }
  if (Object.keys(tiers).length || "junior_model" in v || "padrao_model" in v || "senior_model" in v) body.tiers = tiers;
  const position = Number(v.position);
  if (String(v.position).trim() !== "" && Number.isInteger(position)) body.position = position;
  return body;
}
