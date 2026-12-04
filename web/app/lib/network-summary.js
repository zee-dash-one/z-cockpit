// Network card numbers (pure): what the "Rede (geral)" card shows from GET /api/network. Missing data is "sem dado", never zero.
const isNum = (v) => typeof v === "number" && Number.isFinite(v);

/** -> { total, responding, avgMs, slowest: {label, ms}|null, failures, ageS, why: string[] } over the enabled probe targets.
 * `why` lists the reasons to show the explanatory paragraph (empty when everything is fine and fresh). */
export function networkSummary(n) {
  const all = (n && n.targets) || [];
  const on = all.filter((t) => t && t.enabled !== false);
  const ok = on.filter((t) => t.sample && t.sample.ok === true);
  const lat = ok.filter((t) => isNum(t.sample.latency_ms));
  const slow = lat.reduce((a, t) => (!a || t.sample.latency_ms > a.ms ? { label: t.label || t.host || `alvo ${t.id}`, ms: t.sample.latency_ms } : a), null);
  const failures = on.reduce((a, t) => a + (isNum(t.consecutive_failures) ? t.consecutive_failures : 0), 0);
  const why = [];
  if (!on.length) why.push("sem alvos cadastrados");
  if (n && (n.stale || n.state === "stale")) why.push("dado antigo");
  if (n && n.state && n.state !== "ok" && n.state !== "stale" && on.length) why.push("sem dado confiável");
  if (n && n.level && n.level !== "green" && n.level !== "unknown" && n.state === "ok") why.push("algo fora da faixa");
  if (on.length && ok.length < on.length) why.push("alvo sem resposta");
  return { total: on.length, responding: ok.length, avgMs: lat.length ? Math.round(lat.reduce((a, t) => a + t.sample.latency_ms, 0) / lat.length) : null, slowest: slow, failures, ageS: n && isNum(n.age_s) ? n.age_s : null, why };
}

/** Rows for the card: [label, text]. */
export function networkRows(sum) {
  return [
    ["Alvos respondendo", sum.total ? `${sum.responding} de ${sum.total}` : "sem dado"],
    ["Latência média", sum.avgMs === null ? "sem dado" : `${sum.avgMs} ms`],
    ["Mais lento", sum.slowest ? `${sum.slowest.label} (${sum.slowest.ms} ms)` : "sem dado"],
    ["Falhas seguidas", sum.total ? String(sum.failures) : "sem dado"],
  ];
}
