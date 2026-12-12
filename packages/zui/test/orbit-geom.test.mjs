import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  rng, arcPath, layoutActive, preferredShare, clampPct,
  layoutInactive, infraState, layoutInfra, layoutDecor, tween, ease,
} from '../src/js/_orbit-geom.js';

const near = (a, b, eps = 0.01) => assert.ok(Math.abs(a - b) <= eps, `${a} !~ ${b}`);
const total = (bars) => bars.reduce((s, b) => s + (b.a1 - b.a0), 0);

test('rng is deterministic per seed and differs across seeds', () => {
  const seq = (s) => { const r = rng(s); return Array.from({ length: 5 }, () => r()); };
  assert.deepEqual(seq('a'), seq('a'));
  assert.notDeepEqual(seq('a'), seq('b'));
  for (const v of seq('a')) assert.ok(v >= 0 && v < 1);
});

test('arcPath draws a quarter at radius 10', () => {
  const d = arcPath(0, 0, 10, 0, 90).replace(/-?\d+\.\d+/g, (m) => String(Math.round(m * 1000) / 1000));
  assert.ok(d.startsWith('M 0 -10'), d);
  assert.ok(d.includes('A 10 10 0 0 1 10 0'), d);
});

test('layoutActive closes the left half at 300', () => {
  const bars = layoutActive([{ id: 'a', progress: 100 }, { id: 'b', progress: 100 }, { id: 'c', progress: 100 }]);
  near(total(bars) + 3 * 6, 180);
  near(bars[0].a1, 357);
  assert.ok(bars[0].a0 > bars[1].a1);
});

test('layoutActive at 150 covers about 41% of the usable arc', () => {
  const bars = layoutActive([{ id: 'a', progress: 50 }, { id: 'b', progress: 50 }, { id: 'c', progress: 50 }]);
  near(total(bars), (180 - 18) * Math.pow(0.5, 1.3), 0.5);
});

test('layoutActive keeps the minimum for a 0% project', () => {
  const bars = layoutActive([{ id: 'a', progress: 0 }, { id: 'b', progress: 100 }, { id: 'c', progress: 100 }]);
  near(bars[0].a1 - bars[0].a0, 4);
  for (let i = 0; i < bars.length - 1; i++) assert.ok(bars[i].a0 - bars[i + 1].a1 >= 6 - 1e-9);
});

test('clampPct coerces and clamps', () => {
  assert.equal(clampPct('68'), 68);
  assert.equal(clampPct(140), 100);
  assert.equal(clampPct(-5), 0);
  assert.equal(clampPct(NaN), null);
  assert.equal(clampPct(undefined), null);
});

test('clampPct treats whitespace-only as missing and clamps infinities', () => {
  assert.equal(clampPct('   '), null);
  assert.equal(clampPct('\t\n'), null);
  assert.equal(clampPct(Infinity), 100);
  assert.equal(clampPct(-Infinity), 0);
  assert.equal(clampPct('Infinity'), 100);
  assert.equal(clampPct(' 42 '), 42);
});

test('preferredShare across the seam', () => {
  const a = { id: 'a', a0: 340, a1: 20 };
  const b = { id: 'b', a0: 90, a1: 180 }; // bottom-right quadrant: the zone to avoid
  near(preferredShare([a]), 1, 1e-9);
  near(preferredShare([b]), 0, 1e-9);
  near(preferredShare([a, b]), 40 / 130, 1e-9);
});

const DAY = 86400000;
const dated = (n, step = 20) => Array.from({ length: n }, (_, i) => ({
  id: `i${i}`,
  updated: new Date(Date.UTC(2026, 11, 1) - i * step * DAY).toISOString().slice(0, 10),
}));
const len = (b) => b.a1 - b.a0;
const centre = (b) => (b.a0 + b.a1) / 2;
const VALUES = [35, 50, 62, 20, 45, 28, 55, 40, 30];
const infraItems = (n) => VALUES.slice(0, n).map((value, i) => ({ id: `r${i}`, value }));
const actives = (ps) => ps.map((progress, i) => ({ id: `a${i}`, progress }));

test('inactive length follows recency', () => {
  const bars = layoutInactive([
    { id: 'a', updated: '2026-12-01' },
    { id: 'b', updated: '2026-11-01' },
    { id: 'c', updated: '2026-10-01' },
  ], 's');
  const L = Object.fromEntries(bars.map((b) => [b.id, len(b)]));
  near(L.a, 9);
  near(L.c, 1);
  const t = (Date.UTC(2026, 10, 1) - Date.UTC(2026, 9, 1)) / (Date.UTC(2026, 11, 1) - Date.UTC(2026, 9, 1));
  near(L.b, 1 + 8 * t);
});

test('a single inactive or equal dates get the maximum', () => {
  assert.equal(len(layoutInactive([{ id: 'a', updated: '2026-12-01' }], 's')[0]), 9);
  assert.equal(len(layoutInactive([{ id: 'a' }], 's')[0]), 9);
  const eq = layoutInactive([{ id: 'a', updated: '2026-12-01' }, { id: 'b', updated: '2026-12-01' }], 's');
  assert.deepEqual(eq.map(len), [9, 9]);
  const miss = layoutInactive([{ id: 'a', updated: '2026-12-01' }, { id: 'b' }, { id: 'c', updated: 'garbage' }], 's');
  const L = Object.fromEntries(miss.map((b) => [b.id, len(b)]));
  near(L.a, 9);
  near(L.b, 1);
  near(L.c, 1);
});

test('inactive bars stay inside the right half with the gap between them', () => {
  for (let s = 0; s < 50; s++) {
    for (const n of [1, 3, 8]) {
      const bars = layoutInactive(dated(n), `s${s}`).sort((a, b) => a.a0 - b.a0);
      for (const b of bars) assert.ok(b.a0 >= 0 && b.a1 <= 180, `${b.a0}..${b.a1}`);
      for (let i = 1; i < bars.length; i++) assert.ok(bars[i].a0 - bars[i - 1].a1 >= 6 - 1e-9);
    }
  }
});

test('infraState thresholds', () => {
  assert.equal(infraState(59), 'ok');
  assert.equal(infraState(60), 'warn');
  assert.equal(infraState(89), 'warn');
  assert.equal(infraState(90), 'fail');
});

test('infra bar is value% of its slice', () => {
  const items = [50, 10, 20, 30, 40, 250].map((value, i) => ({ id: `r${i}`, value }));
  const bars = layoutInfra(items, 's');
  const slice = (360 - 6 * 6) / 6;
  near(len(bars[0]), slice * 0.5);
  near(len(bars[5]), slice);
  const zero = layoutInfra([{ id: 'z', value: 0 }, ...items.slice(1)], 's');
  near(len(zero[0]), 4);
  assert.equal(bars[0].state, 'ok');
  assert.equal(bars[5].state, 'fail');
  assert.equal(bars[3].state, 'ok');
});

test('infra bars keep the gap between them around the ring', () => {
  for (let s = 0; s < 50; s++) {
    const bars = layoutInfra(infraItems(9), `s${s}`).sort((a, b) => a.a0 - b.a0);
    for (let i = 1; i < bars.length; i++) assert.ok(bars[i].a0 - bars[i - 1].a1 >= 6 - 1e-9);
    assert.ok(bars[0].a0 + 360 - bars[bars.length - 1].a1 >= 6 - 1e-9);
  }
});

test('the 70% rule holds for every ring over 200 seeds', () => {
  for (let s = 0; s < 200; s++) {
    const seed = `s${s}`;
    for (const ps of [[100, 100, 100], [50, 50, 50], [0, 0, 0]]) {
      const act = layoutActive(actives(ps));
      for (const n of [2, 4, 8]) {
        const middle = [...act, ...layoutInactive(dated(n), seed)];
        const share = preferredShare(middle);
        assert.ok(share >= 0.7, `middle ${seed} p=${ps[0]} n=${n}: ${share}`);
      }
      // Worst case: eight inactives all updated the same day (every bar 9 degrees).
      const heavy = preferredShare([...act, ...layoutInactive(dated(8, 0), seed)]);
      assert.ok(heavy >= 0.7, `middle equal dates ${seed} p=${ps[0]}: ${heavy}`);
    }
    for (const v of [100, 80]) {
      for (const n of [3, 6, 9]) {
        const items = Array.from({ length: n }, (_, i) => ({ id: `r${i}`, value: v }));
        const share = preferredShare(layoutInfra(items, seed));
        assert.ok(share >= 0.7, `infra all ${v} ${seed} n=${n}: ${share}`);
      }
    }
    for (const n of [3, 6, 9]) {
      const share = preferredShare(layoutInfra(infraItems(n), seed));
      assert.ok(share >= 0.7, `infra ${seed} n=${n}: ${share}`);
    }
  }
});

test('layouts are deterministic', () => {
  assert.deepEqual(layoutInactive(dated(5), 'x'), layoutInactive(dated(5), 'x'));
  assert.deepEqual(layoutInfra(infraItems(6), 'x'), layoutInfra(infraItems(6), 'x'));
  assert.deepEqual(layoutDecor('infra', 'x'), layoutDecor('infra', 'x'));
  assert.notDeepEqual(layoutInfra(infraItems(6), 'x'), layoutInfra(infraItems(6), 'y'));
});

// Light usage (10-35%) leaves slack in the preferred zone, so a new bar only nudges its neighbours.
const LIGHT = [20, 30, 25, 15, 35, 10];
// Moderate load (10-60%): the zone is about 65% full, so a new bar nudges neighbours up to ~23 degrees.
const MODERATE = [35, 50, 60, 20, 45, 10];
const HEAVY = [100, 90, 80, 100, 95, 85];
const withValues = (vals) => (n) => vals.slice(0, n).map((value, i) => ({ id: `r${i}`, value }));
const order = (bars) => bars.slice().sort((a, b) => ((a.a0 - 180 + 720) % 360) - ((b.a0 - 180 + 720) % 360)).map((b) => b.id);
const delta = (a, b) => Math.abs(((a - b + 540) % 360) - 180);

for (const [label, vals, bound] of [['light', LIGHT, 15], ['moderate', MODERATE, 25], ['heavy', HEAVY, null]]) {
  test(`adding one infra item keeps the others in order and close (${label} load)`, () => {
    const items = withValues(vals);
    for (let s = 0; s < 50; s++) {
      const before = layoutInfra(items(5), `s${s}`);
      const after = layoutInfra(items(6), `s${s}`);
      const kept = new Set(before.map((b) => b.id));
      assert.deepEqual(order(after).filter((id) => kept.has(id)), order(before), `order s${s}`);
      if (bound === null) continue;
      for (const b of before) {
        const c = after.find((x) => x.id === b.id);
        assert.ok(delta(centre(b) % 360, centre(c) % 360) <= bound, `s${s} ${b.id}: ${centre(b)} -> ${centre(c)}`);
      }
    }
  });
}

test('decor gives 3-7 bars with decor- ids', () => {
  for (let s = 0; s < 50; s++) {
    const seed = `s${s}`;
    const rings = {};
    for (const ring of ['active', 'inactive', 'infra']) {
      const bars = layoutDecor(ring, seed);
      rings[ring] = bars;
      assert.ok(bars.length >= 3 && bars.length <= 7, `${ring} ${bars.length}`);
      bars.forEach((b, i) => assert.equal(b.id, `decor-${i}`));
    }
    for (const b of rings.active) assert.ok(b.a0 >= 180 && b.a1 <= 360);
    for (const b of rings.inactive) assert.ok(b.a0 >= 0 && b.a1 <= 180);
    assert.ok(preferredShare(rings.infra) >= 0.7, `infra decor ${seed}`);
    assert.ok(preferredShare([...rings.active, ...rings.inactive]) >= 0.7, `middle decor ${seed}`);
    assert.ok(preferredShare(rings.active) >= 0.7, `active decor ${seed}`);
    assert.ok(preferredShare(rings.inactive) >= 0.7, `inactive decor ${seed}`);
  }
});

test('layouts skip null items and items without an id', () => {
  const junk = [null, undefined, { progress: 50 }, { id: '', progress: 50 }, { id: 'ok', progress: 50 }];
  assert.deepEqual(layoutActive(junk).map((b) => b.id), ['ok']);
  assert.deepEqual(layoutInactive([null, {}, { id: 'ok', updated: '2026-12-01' }], 's').map((b) => b.id), ['ok']);
  assert.deepEqual(layoutInfra([null, { value: 5 }, { id: 'ok', value: 5 }], 's').map((b) => b.id), ['ok']);
  assert.deepEqual(layoutInactive(null, 's'), []);
  assert.deepEqual(layoutInfra(undefined, 's'), []);
});

test('many inactives keep the 70% rule alone and with zero actives (n = 10, 12, 16)', () => {
  for (const n of [10, 12, 16]) {
    for (const step of [0, 20]) {
      for (let s = 0; s < 50; s++) {
        const bars = layoutInactive(dated(n, step), `s${s}`);
        const share = preferredShare(bars);
        assert.ok(share >= 0.7, `inactive n=${n} step=${step} s${s}: ${share}`);
        const middle = preferredShare([...layoutActive(actives([0, 0, 0])), ...bars]);
        assert.ok(middle >= 0.7, `middle n=${n} step=${step} s${s}: ${middle}`);
        const sorted = bars.slice().sort((a, b) => a.a0 - b.a0);
        for (const b of sorted) {
          assert.ok(b.a0 >= 0 && b.a1 <= 180, `bounds ${b.a0}..${b.a1}`);
          assert.ok(len(b) >= 1 - 1e-9, `min length ${len(b)}`);
        }
        for (let i = 1; i < sorted.length; i++) assert.ok(sorted[i].a0 - sorted[i - 1].a1 >= 2 - 1e-9, 'gap >= 2');
      }
    }
  }
});

test('inactive bars never leave [0, 180], even for 25 and 40 items', () => {
  for (const n of [25, 40]) {
    for (const step of [0, 20]) {
      for (let s = 0; s < 20; s++) {
        const bars = layoutInactive(dated(n, step), `s${s}`);
        assert.equal(bars.length, n);
        for (const b of bars) assert.ok(b.a0 >= 0 && b.a1 <= 180 && b.a1 > b.a0, `n=${n} ${b.a0}..${b.a1}`);
        const sorted = bars.slice().sort((a, b) => a.a0 - b.a0);
        for (let i = 1; i < sorted.length; i++) assert.ok(sorted[i].a0 >= sorted[i - 1].a1 - 1e-9, 'no overlap');
        assert.ok(preferredShare(bars) >= 0.7, `n=${n} step=${step} s${s}: ${preferredShare(bars)}`);
      }
    }
  }
});

test('tween midpoint', () => {
  const [b] = tween([{ id: 'a', a0: 10, a1: 20 }], [{ id: 'a', a0: 10, a1: 40 }], 0.5);
  near(b.a0, 10); near(b.a1, 30);
});

test('new bar grows from its centre', () => {
  const [b] = tween([], [{ id: 'a', a0: 30, a1: 50 }], 0.5);
  near(b.a0, 35); near(b.a1, 45);
});

test('removed bar shrinks and is gone at the end', () => {
  const from = [{ id: 'a', a0: 30, a1: 50 }];
  const mid = tween(from, [], 0.5);
  assert.equal(mid.length, 1);
  near(mid[0].a0, 35); near(mid[0].a1, 45);
  assert.equal(tween(from, [], 0.99).length, 1);
  assert.equal(tween(from, [], 1).length, 0);
});

test('t is clamped', () => {
  const to = [{ id: 'a', a0: 10, a1: 40 }];
  assert.deepEqual(tween([{ id: 'a', a0: 0, a1: 5 }], to, 2), to);
  assert.deepEqual(tween([{ id: 'a', a0: 0, a1: 5 }], to, -1), [{ id: 'a', a0: 0, a1: 5 }]);
});

test('ease is an ease-in-out cubic', () => {
  assert.equal(ease(0), 0);
  assert.equal(ease(1), 1);
  assert.equal(ease(0.5), 0.5);
});
