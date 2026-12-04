---
id: cockpit.zui.orbit.construcao
title: "z-orbit: construction decisions and pending items"
summary: "Claude's construction decisions for Hil to check, and what is left to whoever builds it. Read when questioning a choice in the orbit implementation."
kind: decision
tags: [zui, orbit, decisoes]
parent: cockpit.zui.orbit
status: stable
updated: 2026-12-29
---

# z-orbit: construction decisions and pending items

## Context

Answers to the doubts from the construction review of the z-orbit: each one is Claude's choice, not Hil's, for Hil to check. It ends with what was left to whoever builds it. Read when disputing an implementation choice. Anatomy in [anatomia.md](anatomia.md); known limitations in [../zui/estado.md](../zui/estado.md).

## Construction decisions (by Claude, for Hil to check)

Answers to the doubts from the construction review. Each one is my choice, not Hil's.

1. **Left half.**
   - The bars start anchored at the top (12 o'clock) and go down counterclockwise toward 6, in the order of the list items.
   - When the minimums and gaps do not fit the exact proportion, they win: the bars no longer add up to exactly `L`, and "closes at 300" is approximate (short of the last gap).
   - Anchoring at the top also satisfies the 70% rule without random draws.
2. **70% rule.**
   - It applies per whole ring: the middle one, adding both halves, and the outer one.
   - Placement is deterministic, with seed variation in positions and gaps, and clamping so as never to leave the rule; there is no "draw again until it fits".
   - In the right half, the inactive bars cluster from 12 o'clock going down clockwise.
3. **Number of decorative bars:** from 3 to 7 per half or ring, taken from the seed, with ids `decor-0`, `decor-1` and so on.
4. **More than 3 active.**
   - The ring uses the first 3 of the list; the list shows all.
   - The rule of three belongs to the product (`.docs/visoes.md`), not to the component.
   - With 0 active, the list stays empty, the core shows "sem foco" (no focus) and the left half becomes decorative.
5. **Connectors.**
   - They cross over the right halves of the rings, as in the reference, on a layer above the rings and below the text.
   - They are measured from the real positions of the items and redone on `ResizeObserver` and at the end of each animation.
   - The list does not scroll; with too many items, the component grows in height.
6. **Animation.**
   - A bar that changes halves (an active one that becomes inactive) shrinks where it was and is born in the new place.
   - An update that arrives in the middle of an animation restarts from the current interpolated state.
7. **List meter:** the `z-meter` gains a variant with a configurable number of segments (4 in the list). The highlight of the selected item reuses the inner glow of the pressed `z-btn`.
8. **Icons.**
   - zui has no icon set. The item accepts an `<svg>` in its own markup.
   - In the JSON, `icon` is the name from a minimal set that ships with the component: `box`, `layers`, `server`, `globe`, `db`.
   - Without an icon, the initials of the name are used.
9. **Contract.**
   - `update()` and `data-z-src` coexist: the most recent data wins.
   - `action.href` becomes a link; without `href`, it becomes a button and fires `z-orbit:action`.
   - The live region only announces the focus change, never data updates.

## What is left to whoever builds it

- The exact curve of the angular distribution, as long as it satisfies the testable 70% rule.
- The pseudo-random generator (any small deterministic PRNG, for example mulberry32 over a hash of `seed + id`).
- Radii, thicknesses and glow of the rings, in tokens, guided by the reference images.
- The internal names of classes and parts, within the `z-orbit__*` pattern.
- The division of the work into tasks.
