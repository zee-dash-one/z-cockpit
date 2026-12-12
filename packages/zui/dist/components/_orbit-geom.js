// z-orbit geometry core: pure functions, no DOM.
// Angles are degrees, clockwise from 12 o'clock (0 = top, 90 = 3 o'clock).

const PREF_START = 180; // preferred zone: 180 clockwise through 0 to 90 ("left and top")
const PREF_LEN = 270; // the bottom-right quadrant [90, 180] is the one to avoid

/** FNV-1a hash of a string seeds a mulberry32 generator; floats in [0,1). */
export function rng(seed) {
  let h = 0x811c9dc5;
  const s = String(seed);
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  let t = h >>> 0;
  return () => {
    t = (t + 0x6d2b79f5) >>> 0;
    let x = t;
    x = Math.imul(x ^ (x >>> 15), x | 1);
    x ^= x + Math.imul(x ^ (x >>> 7), x | 61);
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}

const pt = (cx, cy, r, a) => {
  const rad = (a * Math.PI) / 180;
  return [cx + r * Math.sin(rad), cy - r * Math.cos(rad)];
};
const num = (n) => String(Math.round(n * 1e6) / 1e6);

/** Items that can be drawn: objects with a non-empty id. Anything else is skipped. */
const usable = (items) =>
  Array.isArray(items) ? items.filter((it) => it && typeof it === 'object' && it.id != null && it.id !== '') : [];

/** SVG path `d` for a clockwise arc from a0 to a1 (a1 > a0). */
export function arcPath(cx, cy, r, a0, a1) {
  const [x0, y0] = pt(cx, cy, r, a0);
  const [x1, y1] = pt(cx, cy, r, a1);
  const large = a1 - a0 > 180 ? 1 : 0;
  return `M ${num(x0)} ${num(y0)} A ${num(r)} ${num(r)} 0 ${large} 1 ${num(x1)} ${num(y1)}`;
}

/** Numeric strings coerced, clamped to 0-100 (+-Infinity too); NaN, blank or missing gives null. */
export function clampPct(v) {
  if (v === null || v === undefined || typeof v === 'boolean') return null;
  let n = NaN;
  if (typeof v === 'number') n = v;
  else if (typeof v === 'string') {
    const t = v.trim();
    if (t === '') return null;
    n = Number(t);
  }
  if (Number.isNaN(n)) return null;
  return Math.min(100, Math.max(0, n));
}

/**
 * Active projects on the left half [180, 360], anchored at the top and running
 * counter-clockwise in list order. L = A * (sum/300)^1.3, A = 180 - n*gap.
 * Minimums and gaps win over exact proportion.
 */
export function layoutActive(rawItems, { min = 4, gap = 6 } = {}) {
  const items = usable(rawItems);
  const n = items.length;
  if (!n) return [];
  const ps = items.map((it) => clampPct(it.progress) ?? 0);
  const sum = ps.reduce((a, b) => a + b, 0);
  const A = 180 - n * gap;
  const L = sum > 0 ? Math.max(0, A) * Math.pow(Math.min(sum / 300, 1), 1.3) : 0;
  let edge = 360 - gap / 2;
  return items.map((it, i) => {
    const len = sum > 0 ? Math.max(min, (L * ps[i]) / sum) : min;
    const bar = { id: it.id, a0: edge - len, a1: edge };
    edge -= len + gap;
    return bar;
  });
}

/** Fraction (0-1) of total bar length inside the preferred zone 180 -> 90 (outside the bottom-right quadrant). */
export function preferredShare(bars) {
  let all = 0;
  let inside = 0;
  for (const b of bars) {
    const s = ((b.a0 % 360) + 360) % 360;
    const e = s + (b.a1 < b.a0 ? b.a1 + 360 - b.a0 : b.a1 - b.a0);
    all += e - s;
    for (const off of [-360, 0, 360]) {
      const lo = Math.max(s, PREF_START + off);
      const hi = Math.min(e, PREF_START + PREF_LEN + off);
      if (hi > lo) inside += hi - lo;
    }
  }
  return all > 0 ? inside / all : 0;
}

// ---------------------------------------------------------------------------
// Inactive, infra and decorative layouts under the 70% rule (at most 30% of a
// ring's length in the bottom-right quadrant [90, 180]).
//
// - Inactive works in plain angles on [0, 180]: the top-right quadrant [0, 90]
//   is the preferred part and is filled longest bar first. Bars that spill
//   past 90 are shortened (down to the minimum) until the cap holds; if even
//   minimum bars cannot fit, gaps shrink (never below 2 degrees).
// - Infra works in t = angle - 180, so the preferred zone is t in [0, 270] and
//   the quadrant to avoid is [270, 360]. The ring is one cyclic sequence kept
//   in anchor order and its end is pulled back just enough to meet the cap.
// ---------------------------------------------------------------------------

const fromT = (t) => (t + PREF_START) % 360;
const seedOf = (seed, id) => `${seed}:${id}`;

/**
 * Move bars (sorted by anchor, each with desired start `s`) the least possible
 * so that neighbours are at least `gap` apart and all fit in [lo, hi]. This is
 * an isotonic regression (pool adjacent violators) on the gap-free offsets, so
 * a crowd is pushed apart evenly in both directions instead of all one way.
 */
function pack(group, lo, hi, gap) {
  const n = group.length;
  if (!n) return;
  const off = [];
  let acc = 0;
  for (const g of group) { off.push(acc); acc += g.len + gap; }
  const blocks = []; // {sum, count}
  for (let i = 0; i < n; i++) {
    blocks.push({ sum: group[i].s - off[i], count: 1 });
    while (blocks.length > 1) {
      const q = blocks[blocks.length - 1];
      const p = blocks[blocks.length - 2];
      if (p.sum / p.count <= q.sum / q.count) break;
      blocks.splice(-2, 2, { sum: p.sum + q.sum, count: p.count + q.count });
    }
  }
  const zMax = hi - group[n - 1].len - off[n - 1];
  let i = 0;
  for (const bl of blocks) {
    const z = Math.min(zMax, Math.max(lo, bl.sum / bl.count));
    for (let k = 0; k < bl.count; k++, i++) group[i].s = z + off[i];
  }
}

/**
 * Inactive half [0, 180]. items: {id, len, t, tz}. Returns Map id -> {a0, a1}.
 * Tries the requested gap first, then smaller ones down to 2 degrees.
 */
function placeHalf(all, gap, minLen, target = 0.71) {
  const sum = (g) => g.reduce((acc, x) => acc + x.len, 0);
  const attempt = (g, c) => {
    // c < 1 shrinks every bar toward the minimum (last resort for very long lists)
    const items = all.map((it) => ({ ...it, len: minLen + (it.len - minLen) * c }));
    const lo = g / 2;
    const restLo = 90 + g;
    const restHi = 180 - g / 2;
    const zone = [];
    const rest = [];
    let used = 0;
    for (const it of items.slice().sort((a, b) => b.len - a.len || a.i - b.i)) {
      const need = zone.length ? used + g + it.len : it.len;
      if (need <= 90 - lo + 1e-9) { zone.push({ ...it }); used = need; } else rest.push({ ...it });
    }
    if (rest.length) {
      const budget = (sum(zone) * (1 - target)) / target;
      const room = restHi - restLo - g * (rest.length - 1);
      const cap = Math.min(budget, room);
      const floor = rest.length * minLen;
      if (floor > cap + 1e-9) return null;
      const total = sum(rest);
      if (total > cap) {
        const k = total > floor ? (cap - floor) / (total - floor) : 0;
        for (const r of rest) r.len = minLen + (r.len - minLen) * k;
      }
    }
    const out = new Map();
    const lay = (group, a, b, anchor) => {
      group.sort((x, y) => anchor(x) - anchor(y) || x.i - y.i);
      for (const x of group) x.s = anchor(x) - x.len / 2;
      pack(group, a, b, g);
      for (const x of group) out.set(x.id, { a0: x.s, a1: x.s + x.len });
    };
    lay(zone, lo, 90, (x) => x.tz);
    lay(rest, restLo, restHi, (x) => Math.min(restHi, Math.max(restLo, x.t)));
    return out;
  };
  for (const c of [1, 0.5, 0]) {
    for (let g = gap; g >= Math.min(2, gap); g--) {
      const out = attempt(g, c);
      if (out) return out;
    }
  }
  // Beyond roughly 58 items nothing fits at the minimum: share the half evenly.
  const items = all;
  const n = items.length;
  const g = Math.min(2, 88 / n);
  const len = (176 - g * (n - 1)) / n;
  const out = new Map();
  items.slice().sort((a, b) => a.t - b.t || a.i - b.i).forEach((it, k) => {
    out.set(it.id, { a0: 2 + k * (len + g), a1: 2 + k * (len + g) + len });
  });
  return out;
}

/**
 * Full ring in t coordinates (bad quadrant = [270, 360]). Bars keep the cyclic
 * order of their anchors and are packed as one sequence from t = gap/2. If too
 * much length lands in the bad quadrant, the end of the ring is pulled back
 * (bisection on the upper bound) just far enough to reach `target`. Order is
 * never changed and positions move continuously. Returns a Map id -> start in t.
 */
function placeRing(items, { gap, target }) {
  const half = gap / 2;
  const bars = items.map((it, i) => ({ ...it, i })).sort((x, y) => x.t - y.t || x.i - y.i);
  const total = bars.reduce((acc, x) => acc + x.len, 0);
  const layout = (H) => {
    for (const x of bars) x.s = x.t - x.len / 2;
    pack(bars, half, H, gap);
    const out = bars.reduce((acc, x) => acc + Math.max(0, Math.min(x.s + x.len, 360) - Math.max(x.s, 270)), 0);
    return 1 - out / total;
  };
  const top = 360 - half;
  if (layout(top) < target) {
    let ok = half + total + (bars.length - 1) * gap; // tightest feasible bound
    let bad = top;
    if (layout(ok) >= target) {
      for (let k = 0; k < 40; k++) {
        const mid = (ok + bad) / 2;
        if (layout(mid) >= target) ok = mid; else bad = mid;
      }
    }
    layout(ok);
  }
  return new Map(bars.map((x) => [x.id, x.s]));
}

/** Parse an `updated` value to a timestamp, or NaN. */
const stamp = (v) => (typeof v === 'string' || typeof v === 'number' || v instanceof Date ? new Date(v).getTime() : NaN);

/**
 * Inactive projects on the right half [0, 180]. Length 1 (oldest `updated`)
 * to 9 (most recent), linear; one item or equal dates give 9; a missing or
 * invalid date counts as the oldest. Recent bars sit nearer 12 o'clock.
 */
export function layoutInactive(rawItems, seed, { min = 1, max = 9, gap = 6 } = {}) {
  const items = usable(rawItems);
  if (!items.length) return [];
  const times = items.map((it) => stamp(it.updated));
  const known = times.filter((t) => Number.isFinite(t));
  const lo = Math.min(...known);
  const hi = Math.max(...known);
  const span = hi - lo;
  const placed = items.map((it, i) => {
    let len;
    let rank = 1; // 0 = most recent, 1 = oldest
    if (!known.length || (span === 0 && Number.isFinite(times[i]))) { len = max; rank = 0; }
    else if (!Number.isFinite(times[i])) len = min;
    else { rank = 1 - (times[i] - lo) / span; len = min + (max - min) * (1 - rank); }
    const u = 0.5 * rng(seedOf(seed, it.id))() + 0.5 * rank;
    return { id: it.id, i, len, t: u * 180, tz: rng(seedOf(seed, `${it.id}:z`))() * 90 };
  });
  const placedMap = placeHalf(placed, gap, min);
  return placed.map((p) => ({ id: p.id, ...placedMap.get(p.id) }));
}

/** `< 60` ok, `60-89` warn, `>= 90` fail. */
export function infraState(v) {
  const n = clampPct(v) ?? 0;
  return n >= 90 ? 'fail' : n >= 60 ? 'warn' : 'ok';
}

/**
 * Infra resources over the full 360 degrees. Each slice is (360 - n*gap)/n and
 * the bar is value% of it (never under `min`). Bars keep their clockwise order
 * by anchor; a bar crossing 12 o'clock has a1 > 360.
 */
export function layoutInfra(rawItems, seed, { min = 4, gap = 6 } = {}) {
  const items = usable(rawItems);
  const n = items.length;
  if (!n) return [];
  const slice = (360 - n * gap) / n;
  const placed = items.map((it) => {
    const value = clampPct(it.value) ?? 0;
    const len = Math.max(min, (slice * value) / 100);
    const u = rng(seedOf(seed, it.id))();
    const t = u * 270; // anchors only in the preferred zone; overflow may still spill past 270
    return { id: it.id, len, t, value };
  });
  const starts = placeRing(placed, { gap, target: 0.71 });
  return placed.map((p) => {
    const a0 = fromT(starts.get(p.id));
    return { id: p.id, a0, a1: a0 + p.len, state: infraState(p.value) };
  });
}

/**
 * Decorative bars: 3-7 from the seed, ids decor-0..., following the geometry
 * of the ring they stand in for.
 */
export function layoutDecor(ring, seed, { gap = 6 } = {}) {
  const r = rng(seedOf(seed, `decor:${ring}`));
  const n = 3 + Math.floor(r() * 5);
  const ids = Array.from({ length: n }, (_, i) => `decor-${i}`);
  if (ring === 'infra') {
    const items = ids.map((id) => ({ id, value: 10 + r() * 30 }));
    return layoutInfra(items, seedOf(seed, 'decor'), { gap }).map(({ id, a0, a1 }) => ({ id, a0, a1 }));
  }
  if (ring === 'inactive') {
    // Up to three-plus bars of 4-9 degrees fill the top 90; the rest are ticks.
    const bars = [];
    let edge = gap / 2;
    let i = 0;
    for (; i < n; i++) {
      const len = 4 + r() * 5;
      if (edge + len > 90 + 1e-9) break;
      bars.push({ id: ids[i], a0: edge, a1: edge + len });
      edge += len + gap;
    }
    const rest = n - i;
    const slot = (180 - 90 - gap) / Math.max(rest, 1);
    for (let j = 0; i < n; i++, j++) {
      const a0 = 90 + gap / 2 + j * slot + (0.1 + 0.3 * r()) * (slot - 1);
      bars.push({ id: ids[i], a0, a1: a0 + 1 });
    }
    return bars;
  }
  // active: anchored at the top, running counter-clockwise inside [180, 360].
  const lens = ids.map(() => 4 + r() * 12);
  const room = 135 - gap - (n - 1) * gap;
  const sum = lens.reduce((a, b) => a + b, 0);
  const k = sum > room ? room / sum : 1;
  let edge = 360 - gap / 2;
  return ids.map((id, i) => {
    const len = lens[i] * k;
    const bar = { id, a0: edge - len, a1: edge };
    edge -= len + gap;
    return bar;
  });
}

/** Standard cubic ease-in-out on [0, 1]. */
export function ease(t) {
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

/**
 * Interpolate between two bar lists, matching by id. A bar only in `to` grows
 * from zero length at its centre; a bar only in `from` shrinks to zero at its
 * centre and is dropped at t = 1. Order follows `to`, then the leftovers.
 */
export function tween(from, to, t) {
  const k = Math.min(1, Math.max(0, Number.isFinite(t) ? t : 0));
  const prev = new Map((Array.isArray(from) ? from : []).map((b) => [b.id, b]));
  const out = [];
  for (const b of Array.isArray(to) ? to : []) {
    const p = prev.get(b.id);
    prev.delete(b.id);
    const c = (b.a0 + b.a1) / 2;
    const s = p || { a0: c, a1: c };
    // a bar crossing 12 o'clock takes the short way: move the target by whole turns so its start is within 180 degrees of the old one
    const turn = p ? Math.round((s.a0 - b.a0) / 360) * 360 : 0;
    out.push({ ...b, a0: s.a0 + (b.a0 + turn - s.a0) * k, a1: s.a1 + (b.a1 + turn - s.a1) * k });
  }
  if (k < 1) {
    for (const p of prev.values()) {
      const c = (p.a0 + p.a1) / 2;
      out.push({ ...p, a0: p.a0 + (c - p.a0) * k, a1: p.a1 + (c - p.a1) * k });
    }
  }
  return out;
}
