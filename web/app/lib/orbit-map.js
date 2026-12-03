// Maps the real API payloads to the JSON of the z-orbit component (.docs/zui-orbit.md). Pure: no DOM, no fetch.
// Rule: never invent data. A field with no source is left out, and the orbit draws decoration instead.
import { stageLabel, toIso } from "./format.js";
import { clean } from "./dom.js";

const STATE_OF = { green: "ok", yellow: "warn", red: "fail" };

/** Counts known signals of one RAG axis: { good, known }. "unknown" signals are not counted at all. */
export function axisCounts(axis) {
  const signals = axis && axis.signals && typeof axis.signals === "object" ? Object.values(axis.signals) : [];
  let good = 0, known = 0;
  for (const s of signals) {
    if (!s || s.level === "unknown") continue;
    known += 1;
    if (s.level === "green") good += 1;
  }
  return { good, known };
}

/** One group of the orbit core from an axis ("x/y" of known signals that are green), or null when no signal is known. */
export function axisGroup(label, axis) {
  const { good, known } = axisCounts(axis);
  return known > 0 ? { label, unit: "x/y", value: good, max: known } : null;
}

function activeItem(p) {
  const detail = p.rag_detail || {};
  const op = axisCounts(detail.operation);
  const mo = axisCounts(detail.momentum);
  const groups = [axisGroup("Operação", detail.operation), axisGroup("Momentum", detail.momentum)].filter(Boolean);
  const summary = [op.known ? `op ${op.good}/${op.known}` : null, mo.known ? `mom ${mo.good}/${mo.known}` : null].filter(Boolean).join(" | ");
  const item = {
    id: p.slug,
    name: clean(p.name || p.slug),
    icon: "box",
    active: true,
    status: { label: "Estágio", value: stageLabel(p.stage), state: STATE_OF[p.rag] || null },
    action: { label: p.next_action ? clean(p.next_action) : "definir próxima ação", href: `#/portfolio/${encodeURIComponent(p.slug)}` },
  };
  if (groups.length) item.groups = groups;
  if (summary) item.summary = summary;
  return item; // no `progress`: the API has no percentage of completion, and the orbit must not get an invented one
}

function lastActivity(p) {
  const commit = p.rag_detail && p.rag_detail.momentum && p.rag_detail.momentum.signals && p.rag_detail.momentum.signals.commit;
  return toIso(commit && commit.value && commit.value.last_commit_at) || toIso(p.updated_at) || undefined;
}

function inactiveItem(p) {
  const item = { id: p.slug, name: clean(p.name || p.slug), active: false };
  const updated = lastActivity(p);
  if (updated) item.updated = updated;
  return item;
}

const isPct = (n) => typeof n === "number" && Number.isFinite(n);

/** Infra rings from /api/infra: CPU, memory and every disk the host reports. Empty when the host sample is unusable. */
export function infraBars(infra) {
  const host = infra && infra.host;
  if (!host || host.state !== "ok" || host.stale) return [];
  const bars = [];
  if (isPct(host.cpu_percent)) bars.push({ id: "cpu", label: "CPU", value: host.cpu_percent });
  if (isPct(host.mem_percent)) bars.push({ id: "mem", label: "Memória", value: host.mem_percent });
  for (const [name, d] of Object.entries(host.disks || {})) {
    if (d && isPct(d.percent)) bars.push({ id: `disk-${name}`, label: `Disco ${name}`, value: d.percent });
  }
  return bars;
}

/**
 * Builds the orbit JSON.
 * @param {{ today?: object, projects?: object[], infra?: object, selected?: string|null }} src
 * Active projects come from `today.active` (falling back to the active ones in `projects`); the others in `projects`
 * that are not archived are the inactive ones.
 */
export function toOrbit({ today, projects, infra, selected } = {}) {
  const all = Array.isArray(projects) ? projects : [];
  const activeList = today && Array.isArray(today.active) ? today.active : all.filter((p) => p.is_active);
  const activeSlugs = new Set(activeList.map((p) => p.slug));
  const inactive = all.filter((p) => !activeSlugs.has(p.slug) && p.stage !== "arquivado");
  const items = [...activeList.map(activeItem), ...inactive.map(inactiveItem)];
  const ids = activeList.map((p) => p.slug);
  const data = {
    title: "Projeto (foco)",
    listTitle: "Projetos ativos",
    items,
  };
  if (selected && ids.includes(selected)) data.selected = selected;
  else if (ids.length) data.selected = ids[0];
  const bars = infraBars(infra);
  if (bars.length) data.infra = bars;
  return data;
}
