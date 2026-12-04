# 12 — zui, plano 3: z-orbit (herói do Hoje) — plano de construção

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `z-orbit`, the zui composite component: a three-ring dial with focus content, a chevron list, and connectors. It is driven by JSON and animates every change.

**Architecture:** Pure geometry lives in two dependency-free modules: `_orbit-geom.js` (arcs, layouts, seeded placement, tween) and `_orbit-wires.js` (connector paths). Both are unit-tested without a DOM. `orbit.js` is the `data-z="orbit"` module: it reads data, renders the HTML (dial content, list) and one SVG (rings, wires), and handles selection, resize and animation. `orbit.css` styles it with tokens only.

**Tech Stack:** plain CSS (`@layer zui.components`), ES modules, inline SVG, `node --test` with `test/dom.mjs`. Zero dependencies.

**Spec:** [`.docs/zui-orbit.md`](../.docs/zui-orbit.md). Read it first. Its sections "Anatomia", "Dados", "Animação" and "Decisões de construção" are binding.

## Global Constraints

- Package `packages/zui`. Zero dependencies. `npm test` must stay green, `npm run build` must work, and `tools/lint.mjs` must report nothing on `dist/zui.css`.
- CSS in `src/components/orbit.css`, inside `@layer zui.components`. Every class is `z-orbit…`, except the meter variant in `meter.css`. No raw lengths, colors or times: tokens only (`1px` = `var(--z-hair)`).
- State only via ARIA or attributes (`aria-checked`, `aria-busy`, `data-state="stale"`), never classes.
- Angles: degrees, clockwise from 12 o'clock (0° = top, 90° = 3 o'clock, 180° = bottom, 270° = 9 o'clock).
- Middle ring: the left half [180°, 360°] holds the active projects; the right half [0°, 180°] holds the inactive ones. The convergence point (6) sits on the inner circle at 90°.
- Active length: `L = A × (Σp/300)^1.3`. Bars are anchored at the top and go counter-clockwise in list order. Minimum `--z-orbit-min` 4°; gap `--z-orbit-gap` 6°. Minimums and gaps win over exact proportion.
- Inactive length: from 1° (a tick) for the oldest `updated` to 9° (1/20 of 180°) for the most recent, linear. With one item, or all equal, every bar gets 9°. A missing `updated` counts as the oldest.
- Infra: each resource's slice is `(360° − n·gap) / n`; the bar is `value%` of its slice, never below the minimum. State: `< 60` ok, `60–89` warn, `≥ 90` fail.
- 70% rule (revised 03/12/2026): in each ring (middle as a whole, outer), at most 30% of the drawn arc length lies in the bottom-right quadrant [90°, 180°]. The preferred zone is the rest: 180° clockwise through 0° to 90°.
- Seeds: `data-z-seed` plus each bar's `id`, deterministic. Decorative bars: 3–7 per half or ring, ids `decor-0…`, `aria-hidden`, never in the summary.
- Animation: `--z-dur-slow` with `--z-ease`, driven by `requestAnimationFrame`. Reduced motion or a hidden document jumps to the end. An update arriving mid-animation restarts from the current interpolated state.
- Text from JSON goes in with `textContent` only, never `innerHTML`. URLs go through `setAttribute` and must be `http:`, `https:` or relative.
- Docs in Portuguese; code, comments and test names in English. No git: the repo refuses it, so skip commit steps; the controller diffs by snapshot. Save files with LF.

## Review Focus

1. **Hostile or odd JSON text** (names with `<img onerror>`, a `javascript:` action href): it must render as inert text, and the link must be dropped. Covered in Task 6.
2. **Out-of-range numbers** (progress 140, −5, `"68"`, NaN; infra 250; a `selected` id not in the list): clamp to 0–100, coerce numeric strings, treat NaN as missing, and select the first active item. Covered in Tasks 1, 2 and 6.
3. **Fetch failure or non-JSON response:** the last drawing stays, `data-state="stale"` is set, and it is cleared on the next good load. Covered in Task 6.
4. **destroy() then init() again:** no leftover interval, observer, rAF loop or listener, and no duplicate SVG. Covered in Task 7.
5. **Two updates 100ms apart:** the second animation starts from where the first was, with no jump back. Covered in Task 8.

---

### Task 1: Geometry core — arcs, seeded RNG, active layout, preferred share

**Files:**
- Create: `packages/zui/src/js/_orbit-geom.js`
- Test: `packages/zui/test/orbit-geom.test.mjs`

**Interfaces:**
- Produces:
  - `rng(seed: string): () => number` — FNV-1a hash into mulberry32; returns floats in [0,1).
  - `arcPath(cx: number, cy: number, r: number, a0: number, a1: number): string` — SVG `d` for an arc from a0 to a1, with a1 > a0 (degrees, clockwise from 12).
  - `layoutActive(items: {id: string, progress: number}[], opts?: {min?: number, gap?: number}): Bar[]`, where `Bar = {id: string, a0: number, a1: number}`. Defaults: min 4, gap 6.
  - `preferredShare(bars: Bar[]): number` — the fraction (0–1) of total length outside the bottom-right quadrant [90°, 180°] (revised; was 225°→45°). Bars may cross 360°/0°.
  - `clampPct(v: unknown): number | null` — numeric strings are coerced, values clamped to 0–100, and NaN or missing gives null.

- [ ] **Step 1: Write the failing tests** (`orbit-geom.test.mjs`):
  - `rng is deterministic per seed and differs across seeds`: two `rng('a')` sequences are equal over 5 draws; `rng('b')` differs.
  - `arcPath draws a quarter at radius 10`: `arcPath(0,0,10,0,90)` starts with `M 0 -10` and contains `A 10 10 0 0 1 10 0` (round to 3 decimals).
  - `layoutActive closes the left half at 300`: three items at 100. Total length plus 3 gaps of 6 equals 180 (±0.01). The first bar ends at 357 (360 − gap/2), and bars run downward in list order (`bars[0].a0 > bars[1].a1`).
  - `layoutActive at 150 covers about 41% of the usable arc`: three items at 50. Total length = (180 − 18) × 0.5^1.3 (±0.5).
  - `layoutActive keeps the minimum for a 0% project`: progress [0, 100, 100]. Bar 0 length is 4, and no gap is smaller than 6.
  - `clampPct coerces and clamps`: `clampPct('68') === 68`, `clampPct(140) === 100`, `clampPct(-5) === 0`, `clampPct(NaN) === null`, `clampPct(undefined) === null`.
  - `preferredShare across the seam`: a bar 340→20 gives 1; a bar 90→180 gives 0; the two together give 40/130.
- [ ] **Step 2: Run them and watch them fail.** `node --test test/orbit-geom.test.mjs` → FAIL (module not found).
- [ ] **Step 3: Implement the functions in `src/js/_orbit-geom.js`.** `layoutActive` clamps `progress` through `clampPct` (null → 0). It computes A = 180 − n·gap and L = A·(Σp/300)^1.3. Each bar gets `max(min, L·p/Σp)`; with Σp = 0, every bar gets the minimum. Bars are placed from 357 going down, with `gap` between bars.
- [ ] **Step 4: Run the tests and see them pass.** Then run `npm test` and confirm it is all green.

### Task 2: Inactive, infra and decorative layouts under the 70% rule

**Files:**
- Modify: `packages/zui/src/js/_orbit-geom.js`
- Test: `packages/zui/test/orbit-geom.test.mjs`

**Interfaces:**
- Consumes: `rng`, `clampPct`, `preferredShare`, `Bar` from Task 1.
- Produces:
  - `layoutInactive(items: {id: string, updated?: string}[], seed: string, opts?: {min?: number, max?: number, gap?: number}): Bar[]` — defaults: min 1, max 9, gap 6. Bars stay inside [0, 180].
  - `infraState(v: number): 'ok' | 'warn' | 'fail'`.
  - `layoutInfra(items: {id: string, value: number}[], seed: string, opts?: {min?: number, gap?: number}): (Bar & {state: string})[]` — over the full 360°.
  - `layoutDecor(ring: 'active' | 'inactive' | 'infra', seed: string): Bar[]` — 3–7 bars from the seed, ids `decor-0…`, with the same geometry rules as the ring they stand in for.

- [ ] **Step 1: Write the failing tests:**
  - `inactive length follows recency`: three items updated on 2026-12-01, 2026-11-01 and 2026-10-01 have lengths 9, between 1 and 9 (linear; ±0.01 of the expected value) and 1.
  - `a single inactive or equal dates get the maximum`: lengths are all 9. A missing `updated` gets 1 when the others have dates.
  - `infraState thresholds`: 59 → ok, 60 → warn, 89 → warn, 90 → fail.
  - `infra bar is value% of its slice`: six items; the bar for value 50 has length `((360 − 6·6)/6)·0.5` (±0.01). Value 250 is clamped to 100. Value 0 gets the minimum of 4.
  - `the 70% rule holds for every ring over 200 seeds`: for seeds `s0…s199`, and with 2, 4 and 8 inactive items and 3, 6 and 9 infra items, `preferredShare(middle ring = active ∪ inactive) ≥ 0.7` and `preferredShare(infra) ≥ 0.7`.
  - `layouts are deterministic`: the same input and seed give deep-equal bars.
  - `adding one infra item keeps the others in order and close`: going from 5 to 6 items, the existing ids keep their clockwise order and each centre moves at most 15°.
  - `decor gives 3–7 bars with decor- ids`: true for 50 seeds, and every decorative ring passes the 70% rule.
- [ ] **Step 2: Run them and watch them fail.** `node --test test/orbit-geom.test.mjs`.
- [ ] **Step 3: Implement.** The placement curve is the implementer's choice, as long as the tests pass. Suggested approach: give each bar an anchor angle from `rng(seed + id)`, warped toward the preferred zone. Sort by anchor, resolve overlaps by pushing apart with at least `gap`, then clamp: if the share is under 0.7, compress the positions of the bars outside the zone toward its nearest edge. Re-sorting by anchor is what keeps the order stable when an item is added.
- [ ] **Step 4: Run the tests and see them pass.** Then run `npm test`.

### Task 3: Tween

**Files:**
- Modify: `packages/zui/src/js/_orbit-geom.js`
- Test: `packages/zui/test/orbit-geom.test.mjs`

**Interfaces:**
- Produces:
  - `tween(from: Bar[], to: Bar[], t: number): Bar[]` — matches bars by `id`. A bar only in `to` grows from zero length at its centre. A bar only in `from` shrinks to zero at its centre and is dropped at t = 1. Output order follows `to`, then the leftovers. `t` is clamped to [0, 1].
  - `ease(t: number): number` — standard ease-in-out (cubic).
- The caller keys each bar's id per ring (`active:uzstore` versus `inactive:uzstore`). That is how a project that changes ring shrinks in one place and grows in the other (spec decision 6).

- [ ] **Step 1: Write the failing tests:**
  - `tween midpoint`: 10→20 to 10→40 at t = 0.5 gives 10→30.
  - `new bar grows from its centre`: `to` has 30→50 and `from` is empty; at t = 0.5 the bar is 35→45.
  - `removed bar shrinks and is gone at the end`: a bar present at t = 0.99 is absent at t = 1.
  - `t is clamped`: t = 2 gives `to`.
  - `ease(0) === 0`, `ease(1) === 1`, and `ease(0.5) === 0.5`.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests and see them pass.** Then run `npm test`.

### Task 4: Connector paths

**Files:**
- Create: `packages/zui/src/js/_orbit-wires.js`
- Test: `packages/zui/test/orbit-wires.test.mjs`

**Interfaces:**
- Produces:
  - `wireToHeader(from: Pt, lineStart: Pt, lineEnd: Pt): string` — a diagonal from `from` to `lineStart`, then horizontal to `lineEnd`.
  - `wireToItem(from: Pt, to: Pt, elbow?: number): string` — from `from` diagonally to `(to.x − elbow, to.y)`, then horizontal to `to`. Default elbow 24.
  - Here `Pt = {x: number, y: number}`. Output is an SVG `d` with absolute `M`/`L` commands and coordinates rounded to 2 decimals.

- [ ] **Step 1: Write the failing tests:**
  - `wireToHeader goes up to the line and along it`: `wireToHeader({x:0,y:100},{x:40,y:0},{x:300,y:0}) === 'M 0 100 L 40 0 L 300 0'`.
  - `wireToItem has one elbow before the item`: `wireToItem({x:0,y:100},{x:200,y:60}) === 'M 0 100 L 176 60 L 200 60'`.
  - `an item level with the point gives a straight wire`: the y values are equal and the path is still valid.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests and see them pass.** Then run `npm test`.

### Task 5: Static CSS and markup (works without JS)

**Files:**
- Create: `packages/zui/src/components/orbit.css`
- Modify:
  - `packages/zui/src/components/meter.css` — segment count;
  - `packages/zui/src/tokens/*.css` — only if a token is missing;
  - `packages/zui/docs/index.html` — new tab "Painel", static example.
- Test: `packages/zui/test/orbit.test.mjs` (CSS contract part)

**Interfaces:**
- Produces this markup contract (classes), used by Tasks 6 and 7:
  - `.z-orbit` (host, `data-z="orbit"`, optional `data-z-seed`, `data-z-src`, `data-z-refresh`; state `data-state="stale"`)
  - `.z-orbit__dial` (circle area, square aspect ratio)
  - `.z-orbit__core` (inner circle 7)
  - `.z-orbit__media` (`<img>`, `object-fit: cover`, clipped round)
  - `.z-orbit__scrim` (filter layer)
  - `.z-orbit__kicker` (1)
  - `.z-orbit__title` (2)
  - `.z-orbit__status` (3; dot by `data-state`)
  - `.z-orbit__groups` (4; up to three `.z-meter.z-meter--inline`)
  - `.z-orbit__action` (5; a `z-btn`)
  - `.z-orbit__svg` (one SVG that absolutely covers the host; layers `g.z-orbit__ring--outer`, `--middle`, `--wires`)
  - `.z-orbit__bar` (`data-state="ok|warn|fail"`; `data-decor` on decorative bars)
  - `.z-orbit__wire` (`data-active`)
  - `.z-orbit__point` (6)
  - `.z-orbit__aside` (list column)
  - `.z-orbit__head` (title + count + selected name `.z-orbit__head-name`; the title rule `.z-orbit__rule`)
  - `.z-orbit__list` (`role="radiogroup"`)
  - `.z-orbit__item` (`role="radio"`, `aria-checked`; parts `__icon`, `__name`, `__meter`, `__summary`)
  - `.z-orbit__readout` (visually hidden text summary of the real data; renamed from `__summary`, which is the item's visible "op | prog" line)
- `z-meter` gains `--z-meter-segments` (default 30) and `.z-meter--inline` (label, bar and value in one row, no head; the bar is `--z-space-2` tall). Existing meter tests must still pass.

- [ ] **Step 1: Write the failing tests** (`orbit.test.mjs`, CSS part):
  - `orbit.css exists, is named z-orbit and passes the contract`: the existing contract test covers the name. Also assert `@shape` lists `.z-orbit__item`.
  - `the core is a circle and the media is clipped round`: `.z-orbit__core` has `border-radius: 50%` and `overflow: hidden`; `.z-orbit__scrim` has a gradient background over the media.
  - `the selected item glows inside like a pressed button`: `.z-orbit__item[aria-checked="true"]` sets `--z-glow: 1` and an inset box-shadow scaled by `--z-glow`, with `transition` on `--z-glow var(--z-glow-in)`.
  - `infra bar colors come from state`: rules exist for `.z-orbit__bar[data-state="warn"]` using `var(--z-warn)` and `[data-state="fail"]` using `var(--z-fail)`.
  - `below the minimum width the list stacks and wires hide`: a container query (or media query on the host) with `--z-orbit-stack` hides `.z-orbit__ring--wires`.
  - `meter segments are configurable`: `meter.css` uses `var(--z-meter-segments, 30)` where it had `30`.
  - Lint on the built CSS is empty (existing build test).
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement `orbit.css`.** The layout is a two-column grid (dial, aside). Ring stroke widths, radii and glow come from new tokens `--z-orbit-*` defined in `orbit.css`'s `.z-orbit` rule, in `--z-space-*`/`--z-hair` units, guided by the reference images. The list items are a chevron (cut top-left and bottom-right) through the shape engine (`--z-pts-tl`, `--z-pts-br`) and the shell's project-card look, `web/shell/index.html` around line 1750 (`section.projects`). Add a docs tab "Painel" with a static example (no JS needed to see the core and list), copyable markup in `<pre><code>`.
- [ ] **Step 4: Run the tests and see them pass.** Then `npm test`, `npm run build`, and confirm the lint is empty.

### Task 6: orbit.js — data intake and rendering

**Files:**
- Create: `packages/zui/src/js/orbit.js`
- Modify: `packages/zui/test/dom.mjs` — add `createElementNS` and SVG elements with `setAttribute`; stub `ResizeObserver`, `requestAnimationFrame` and `fetch` per test.
- Test: `packages/zui/test/orbit.test.mjs` (module part)

**Interfaces:**
- Consumes: Tasks 1–4 exports; the Task 5 markup classes.
- Produces:
  - `init(el)`, `destroy(el)`, `update(el, data)`, exported from `orbit.js`.
  - The `z-orbit:select` and `z-orbit:action` events (Task 7 dispatches select).
  - Data shape: as in the spec's "Formato" section. Inline data lives in `script.z-orbit__data[type="application/json"]`.
  - `normalize(data) -> Model`, exported for tests. It clamps and coerces values, drops bad URLs, picks `selected` (or the first active item), and splits active, inactive and infra.

- [ ] **Step 1: Write the failing tests:**
  - `normalize clamps, coerces and picks a valid selection`: covers the values from Review Focus item 2, a `selected` id that does not exist, and 0 active items, where the selection is null and the core shows "sem foco".
  - `hostile text stays text`: a name of `<img src=x onerror=alert(1)>` shows up as `textContent` and creates no `img` element. `action.href` set to `javascript:alert(1)` renders a `button`, not an `a`.
  - `init reads inline JSON and renders the core, the list and the rings`: the core title is the selected name; the list has one `.z-orbit__item` per active item; the SVG has one `.z-orbit__bar` per active, inactive and infra bar, with ids `active:…`, `inactive:…`, `infra:…`.
  - `missing parts become decorative and hidden`: with no `infra`, the outer bars carry `data-decor` and the `.z-orbit__readout` text contains no "CPU". With infra present, the readout lists "CPU 34% ok".
  - `infra bars carry their state`: value 71 → `data-state="warn"`, value 95 → `fail`.
  - `data-z-src loads, refreshes and goes stale on failure`: the stubbed fetch resolves once, then rejects. After the interval (fake timers) the host has `data-state="stale"` and the bars are unchanged. A later good fetch clears it.
  - `update(el, data) redraws`: a later update with a new name changes the core title.
  - `the ring takes the first three actives, the list shows all`: with 5 actives there are 5 list items, 3 `active:` bars, and the head count reads `(5/3)`. With 3 actives it reads `(3/3)`, as the shell does with `(—/3)`.
  - `icons: built-in set, then initials`:
    - `icon: "layers"` renders the built-in `<svg>`;
    - an unknown or missing icon renders the initials of the name ("UZ" for "UZStore", "Ho" for "Homelab"; first two letters, or the first letter of the first two words);
    - an `<svg>` already in the item's markup is kept.

    The built-in set is `box`, `layers`, `server`, `globe` and `db`.
  - `a running action is busy`: `action.running: true` sets `aria-busy="true"` on `.z-orbit__action`.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.** Render with `createElement`/`createElementNS` and `textContent`. Keep the model, the timers and the observer in a WeakMap per element. No animation yet: draw the final state directly; Task 8 adds tweening.
- [ ] **Step 4: Run the tests and see them pass.** Then `npm test` and `npm run build` (check `dist/components/orbit.js` exists).

### Task 7: orbit.js — selection, keyboard, wires, live region, cleanup

**Files:**
- Modify: `packages/zui/src/js/orbit.js`
- Test: `packages/zui/test/orbit.test.mjs`

**Interfaces:**
- Consumes: `wireToHeader` and `wireToItem` (Task 4); the item and wire classes (Task 5).
- Produces:
  - A selection API through clicks and keys.
  - `z-orbit:select`, which bubbles with `detail: {id}`.
  - The rule that wires are recomputed on `ResizeObserver` callbacks and after each animation ends.

- [ ] **Step 1: Write the failing tests:**
  - `clicking an item selects it`:
    - `aria-checked` moves to the clicked item and only one `tabindex="0"` is left;
    - the core title changes;
    - `z-orbit:select` fires with the id;
    - the head shows the selected name.
  - `arrow keys, Home and End move the selection` (radio-group pattern, wrapping at the ends).
  - `wires: one to the header, one active to the selected item, the rest inactive`: three items give four `.z-orbit__wire` elements, two of them with `data-active`. After the selection changes, the active item wire targets the new item: its path ends at the item's left-middle point, taken from the stubbed `getBoundingClientRect`.
  - `the live region announces the focus change only`: the region text changes on select and not on `update()`.
  - `an action without href is a button that fires z-orbit:action`: the event bubbles with `detail: {id}` of the selected item. With an `href`, it is an `<a>` and no event fires.
  - `destroy removes everything it added and init again works once` (Review Focus item 4):
    - after destroy there is no SVG, the interval is cleared, the observer is disconnected, and a click does nothing;
    - init again produces exactly one SVG.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.** Wire points are measured relative to the host's bounding box. The convergence point is the core's centre plus its radius at 90°.
- [ ] **Step 4: Run the tests and see them pass.** Then `npm test`.

### Task 8: orbit.js — animation of changes

**Files:**
- Modify: `packages/zui/src/js/orbit.js`
- Test: `packages/zui/test/orbit.test.mjs`

**Interfaces:**
- Consumes: `tween` and `ease` (Task 3).
- Produces: the animation behavior in the Global Constraints. The duration is read from the computed `--z-dur-slow` on the host; a value of 0 or a parse failure means no animation.

- [ ] **Step 1: Write the failing tests** (stubbed rAF that the test steps manually; stubbed `getComputedStyle` returning `1600ms`):
  - `a progress change animates from the old arc to the new`:
    - from progress 50 to 100, a frame at half the duration shows the bar length strictly between the old and new lengths;
    - the last frame equals the final layout;
    - the neighbouring bars move too (their a0/a1 change).
  - `an update mid-animation restarts from the current state` (Review Focus item 5): the second update's first frame starts at the first animation's current lengths, not at its start.
  - `reduced motion or a hidden document jumps`: with `--z-dur-slow` at 0ms, or `document.hidden` true, a single frame gives the final layout.
  - `a project moving from active to inactive shrinks on the left and grows on the right`: midway, both `active:x` and `inactive:x` exist; at the end only `inactive:x` does.
  - `nothing runs when data is unchanged`: an `update` with deep-equal data schedules no rAF.
- [ ] **Step 2: Run them and watch them fail.**
- [ ] **Step 3: Implement.** Use one rAF loop per element, cancelled in `destroy`. Recompute the wires at the end.
- [ ] **Step 4: Run the tests and see them pass.** Then `npm test`.

### Task 9: Docs demo, browser check and state docs

**Files:**
- Modify: `packages/zui/docs/index.html` (tab "Painel": a live example fed by `docs/orbit-demo.json`, plus buttons "Simular mudança" that call `update` with altered data; copyable JSON and markup).
- Create: `packages/zui/docs/orbit-demo.json`. Use fictional data: 3 active, 4 inactive with different `updated`, 6 infra resources (one warn, one fail). Image: none, so the core shows typography only; a second example uses a local placeholder in `docs/` only if a neutral image exists. Never invent a capture.
- Modify:
  - `packages/zui/README.md` (component list; a `data-z` table row for `orbit` with `data-z-seed`, `data-z-src`, `data-z-refresh`);
  - `.docs/zui.md` (Estado: verified, decisions, pending);
  - `.todo/README.md` (add item 12 under "Interface (zui)");
  - `AGENTS.md` (add `.docs/zui-orbit.md` to the "Produto e interface" table).

- [ ] **Step 1: Write the failing test:** `docs ship the orbit demo` asserts that `docs/orbit-demo.json` parses, has ≥ 3 active items, ≥ 2 inactive items with `updated`, and ≥ 4 infra items, and that `docs/index.html` contains `data-z="orbit"` and `orbit-demo.json`.
- [ ] **Step 2: Run it and watch it fail.**
- [ ] **Step 3: Implement the docs and the demo.**
- [ ] **Step 4: Run it and see it pass.** Then run `npm test`, `npm run build`, and confirm the lint is empty.
- [ ] **Step 5: Browser check** (servers already running: `http://127.0.0.1:8767/docs/index.html`; old shell `http://127.0.0.1:8766/`):
  - the four corner shapes, where the list chevrons follow and the core stays round;
  - "Simular mudança", where the bars glide and the neighbours adjust;
  - a resize of the pane, where the wires follow;
  - no JS (scripts stripped), where the core and list are visible;
  - a clean console.

  Compare with the reference images described in the spec, and note the differences in the report and in the Estado section.
