// CPU and memory "live" (pure): the API sampler's 5 s average (GET /api/infra/live) wins when it exists and is fresh;
// otherwise the collector's value is used and labelled as the short-window one. Never a zero for missing data.
export const LIVE_SUB = "média de 5 s";
export const COLLECTOR_SUB = "média 1 min do coletor / janela curta";

const isNum = (v) => typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 100;

/** `block` = loadAll block of /api/infra/live; `field` = "cpu" | "mem". -> percent or null (only when state is ok). */
export function livePercent(block, field) {
  const d = block && block.ok ? block.data : null;
  const v = d && d[field];
  return d && d[`${field}_state`] === "ok" && v && isNum(v.percent) ? v.percent : null;
}

/** Value to show: { pct, live, sub } where live=false means the collector value (or null pct when neither exists). */
export function pickMetric(block, field, collectorPct, liveSub = LIVE_SUB) {
  const l = livePercent(block, field);
  if (l !== null) return { pct: l, live: true, sub: liveSub };
  return { pct: isNum(collectorPct) ? collectorPct : null, live: false, sub: COLLECTOR_SUB };
}
