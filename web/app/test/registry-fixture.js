// The registry as GET api/executors answers it, for the tests of screens that read the shared agent lists. Importing this
// file fills them (the app does the same at boot, from the API). Keep in step with server/executors.py TYPES.
import { applyExecutors } from "../lib/executors.js";

const T = (id, label, extra = {}) => ({ id, label, efforts: [], suggestions: [], on_request: false, provider: label, quota_prefixes: [], ask_first: false, ...extra });
export const TYPES = [
  T("claude", "Claude", { provider: "Anthropic" }), T("codex", "Codex", { provider: "OpenAI" }), T("gemini", "Gemini", { provider: "Google" }),
  T("opencode", "OpenCode", { provider: "OpenCode", ask_first: true }), T("agy", "Antigravity", { provider: "Google Antigravity" }),
  T("malice", "MALICE", { on_request: true, provider: "Hermes", quota_prefixes: ["openrouter-"] }), T("grok", "Grok Build", { on_request: true, provider: "Grok Build (Cursor)" }),
];
export const NAMES = { claude: "Claude", codex: "Codex", gemini: "Gemini", opencode: "OpenCode", agy: "Antigravity", malice: "MALICE", grok: "Grok Build" };
export const EXECUTORS = TYPES.map((t, i) => ({ slug: t.id, name: NAMES[t.id], type: t.id, model: null, effort: null, enabled: true, position: i + 1 }));

export const useRegistry = (list = EXECUTORS, types = TYPES) => applyExecutors(list, types);
useRegistry();
