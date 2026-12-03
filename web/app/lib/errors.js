// Turns API failures into the sentence shown in a z-alert (pure).

function detailText(detail) {
  if (detail === null || detail === undefined) return "";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => (d && typeof d === "object" ? [d.field || (Array.isArray(d.loc) ? d.loc.slice(1).join(".") : ""), d.message || d.msg].filter(Boolean).join(": ") : String(d)))
      .filter(Boolean)
      .join("; ");
  }
  try { return JSON.stringify(detail); } catch (_) { return String(detail); }
}

/** A readable message for an ApiError (status, message) or any Error. */
export function errorMessage(err) {
  if (!err) return "erro desconhecido";
  const status = err.status;
  const msg = detailText(err.detail !== undefined ? err.detail : err.message) || err.message || "erro desconhecido";
  if (status === 401) return "sessão necessária: entre para fazer esta alteração.";
  if (status === 403) return `sem permissão: ${msg}`;
  if (status === 404) return `não encontrado: ${msg}`;
  if (status === 409) return `conflito: ${msg}`;
  if (status === 422) return `valor recusado: ${msg}`;
  if (status === 429) return `muitas tentativas: ${msg}`;
  if (status >= 500) return `erro do servidor (${status}): ${msg}`;
  if (status) return `${msg} (${status})`;
  return msg;
}

/** Runs named loaders in parallel; one failure does not sink the others. -> { name: { ok, data, error } } */
export async function loadAll(loaders) {
  const names = Object.keys(loaders);
  const settled = await Promise.allSettled(names.map((n) => Promise.resolve().then(loaders[n])));
  const out = {};
  names.forEach((n, i) => {
    const s = settled[i];
    out[n] = s.status === "fulfilled" ? { ok: true, data: s.value, error: null } : { ok: false, data: null, error: s.reason };
  });
  return out;
}

/** Stable text of loaded data for change detection: volatile ages and sample times do not count. */
export function fingerprint(value) {
  const volatile = new Set(["sampled_at", "age_s", "oldest_pending_age_s", "uptime_s"]);
  return JSON.stringify(value, (k, v) => (volatile.has(k) ? undefined : v instanceof Error ? String(v) : v));
}
