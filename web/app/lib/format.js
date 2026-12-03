// Pure formatting helpers (no DOM). Texts are Portuguese; code is English.

/** "58 s", "4 min", "3 h", "2 d": a compact age from seconds. null/NaN gives "sem dado". */
export function ageText(seconds) {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return "sem dado";
  if (seconds < 90) return `${Math.round(seconds)} s`;
  if (seconds < 90 * 60) return `${Math.round(seconds / 60)} min`;
  if (seconds < 36 * 3600) return `${Math.round(seconds / 3600)} h`;
  return `${Math.round(seconds / 86400)} d`;
}

/** Parses the API timestamps ("2026-12-03T14:39:50Z" or SQLite "2026-12-01 23:16:53", both UTC) to epoch ms, or null. */
export function parseTs(value) {
  if (typeof value !== "string" || value === "") return null;
  const iso = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?$/.test(value) ? value.replace(" ", "T") + "Z" : value;
  const t = Date.parse(iso);
  return Number.isNaN(t) ? null : t;
}

/** The same value as an ISO string with Z (for the orbit `updated`), or null. */
export function toIso(value) {
  const t = parseTs(value);
  return t === null ? null : new Date(t).toISOString();
}

/** Age in seconds of a timestamp relative to `now` (ms), or null. */
export function ageSince(value, now = Date.now()) {
  const t = parseTs(value);
  return t === null ? null : Math.max(0, (now - t) / 1000);
}

/** "há 3 h" from a timestamp; "sem dado" when it cannot be read. */
export function agoText(value, now = Date.now()) {
  const s = ageSince(value, now);
  return s === null ? "sem dado" : `há ${ageText(s)}`;
}

/** Bytes as "0 B", "1,5 KB", "3,2 MB", "1,10 GB" (decimal comma, 1024 base). null gives "sem dado". */
export function sizeText(bytes) {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes < 0) return "sem dado";
  if (bytes < 1024) return `${Math.round(bytes)} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let v = bytes / 1024;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i += 1; }
  const digits = v >= 100 ? 0 : v >= 10 ? 1 : 2;
  return `${v.toFixed(digits).replace(".", ",")} ${units[i]}`;
}

/** 41 -> "41%", 3.14 -> "3,1%"; null gives "sem dado". */
export function pctText(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "sem dado";
  const r = Math.round(value * 10) / 10;
  return `${String(r).replace(".", ",")}%`;
}

/** "03/12/2026 14:39" in the browser's local time, from an API timestamp. "" when unreadable. */
export function dateTimeText(value) {
  const t = parseTs(value);
  if (t === null) return "";
  const d = new Date(t);
  const p = (n) => String(n).padStart(2, "0");
  return `${p(d.getDate())}/${p(d.getMonth() + 1)}/${d.getFullYear()} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** Duration in seconds between two timestamps as "48 s" / "3 min", or "" when either is missing. */
export function durationText(from, to) {
  const a = parseTs(from);
  const b = parseTs(to);
  if (a === null || b === null || b < a) return "";
  return ageText((b - a) / 1000);
}

/** A big count as "1,5 mi" / "359,8 mil" / "53" for token numbers. */
export function compactNumber(n) {
  if (typeof n !== "number" || !Number.isFinite(n)) return "sem dado";
  const f = (v) => v.toFixed(v >= 100 ? 0 : 1).replace(".", ",").replace(/,0$/, "");
  if (Math.abs(n) >= 1e6) return `${f(n / 1e6)} mi`;
  if (Math.abs(n) >= 1e3) return `${f(n / 1e3)} mil`;
  return String(Math.round(n));
}

const LEVEL = {
  green: { tone: "ok", word: "ok", meter: "ok" },
  yellow: { tone: "warn", word: "atenção", meter: "warn" },
  red: { tone: "fail", word: "crítico", meter: "fail" },
  unknown: { tone: "neutral", word: "sem dado", meter: null },
};

/** RAG level (green|yellow|red|unknown) -> { tone, word, meter } for chips and meters. Unknown values read as unknown. */
export function levelInfo(level) {
  return LEVEL[level] || LEVEL.unknown;
}

const STAGES = { ideia: "Ideia", prototipo: "Protótipo", mvp: "MVP", beta: "Beta", producao: "Produção", manutencao: "Manutenção", arquivado: "Arquivado" };
export const stageLabel = (s) => STAGES[s] || (typeof s === "string" && s ? s : "sem estágio");

/** Worst of a list of levels (red > yellow > green; unknown only when nothing else is known). */
export function worstLevel(levels) {
  const rank = { red: 3, yellow: 2, green: 1, unknown: 0 };
  let best = "unknown";
  for (const l of levels) if ((rank[l] ?? 0) > rank[best]) best = l;
  return best;
}

/** Meter state ("ok"|"warn"|"fail"|null) from a percentage and a threshold pair {warn, danger}; null without thresholds. */
export function stateFromThresholds(pct, th) {
  if (typeof pct !== "number" || !Number.isFinite(pct) || !th || th.enabled === false) return null;
  const warn = th.warn_pct, danger = th.danger_pct;
  if (typeof danger === "number" && pct > danger) return "fail";
  if (typeof warn === "number" && pct >= warn) return "warn";
  return "ok";
}
