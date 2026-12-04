---
id: cockpit.zui.orbit.anatomia
title: "z-orbit: anatomy (core, rings, list, connectors)"
summary: "Numbered anatomy of the z-orbit: core, convergence point, middle and outer rings, angular distribution, list and connectors. Read when drawing or adjusting the SVG."
kind: reference
tags: [zui, orbit, anatomia, svg]
parent: cockpit.zui.orbit
status: stable
updated: 2026-12-28
---

# z-orbit: anatomy (core, rings, list, connectors)

## Context

Piece-by-piece description of the drawing (items 1 to 10): core, convergence point at 3 o'clock, middle ring (active and inactive), outer ring (infra health), angular distribution, list on the right and connectors. Read when changing the SVG or the color rule (60% and 90%). Data in [dados.md](dados.md).

## Anatomy

Numbering of the circle detail.

```
 ┌─ z-orbit ─────────────────────────────────────────────────────────┐
 │        (10) outer ring: infra                                      │
 │      (8) middle-left: active     (9) middle-right: inactive        │
 │           ┌────── (7) core ───────┐                                │
 │           │ (1) PROJETO (FOCO)    │       Projetos ativos (3/3)  UZStore
 │           │ (2) UZStore           │  ╱─────────────────────────────── (connector 1)
 │           │ (3) ● Estágio: …      │(6)──┐ ┌[UZStore      op|prog]┐  (connector 2, active)
 │           │ (4) Operacional ▮▮▮ % │  ╲  └─┤                       │
 │           │     Progresso   ▮▮▯ % │   ╲   [z-cockpit    op|prog]   (inactive connector)
 │           │ (5) [→ próxima ação]  │    ╲  [Homelab      op|prog]   (inactive connector)
 │           └───────────────────────┘                                │
 └────────────────────────────────────────────────────────────────────┘
```

## Core (7)

- Circle with a thin border in the inactive color (`--z-line`).
- Optional **background image**, clipped to the circle, with a filter layer over it (dark gradient and light blur) to keep the text readable. Without an image: plain background.
- **Content, top to bottom:**
  - (1) circle title ("Projeto (foco)", Project (focus));
  - (2) title of the selected item;
  - (3) status line: a dot, a label and a value ("● Estágio: Em movimento", Stage: In motion);
  - (4) up to 3 groups, each with a label, segmented bar (the current `z-meter`) and value in `%` or `x/y`;
  - (5) action: a button, which is the suggested next step or the action in progress. While running, the button is busy (`aria-busy`).
- **No item selected:** the shell's empty state ("sem foco" (no focus), dashes in place of values).

## Convergence point (6)

Fixed point on the edge of the core, at 3 o'clock (0° from the right). All connectors start from it.

## Middle ring (8 and 9)

- Semi-transparent border and transparent background, split vertically into two halves.
- **Left (8): active projects.**
  - Up to 3 thin bars over the arc, one per active project.
  - **Total length:** `L = A × (Σp / 300)^1,3`, where `A` is the usable arc of the left half (gaps discounted) and `p` is the progress of each project (0–100). With Σ=300 the arc closes; with Σ=150, it fills about 41%.
  - Each bar receives its share of `L` proportional to `p`.
  - There is a visible minimum per bar (`--z-orbit-min`, for example 4°) and a minimum gap between bars (`--z-orbit-gap`, for example 6°), which never disappears, not even with 300.
- **Right (9): inactive projects.**
  - The bars are thinner than those on the left and sit on a slightly smaller radius (closer to the core).
  - One bar per inactive project, from a tick (visible minimum) up to 1/20 of the arc of the right half.
  - **The length is the inactivity time** (Hil's decision): the longer it has been stopped, the smaller the bar. The scale is relative:
    - the most recently updated inactive one gets 1/20;
    - the oldest becomes a tick;
    - the rest fall between the two, linearly by the date of the last update.
  - With a single inactive one, or all with the same date, all get 1/20.
  - The spacing is irregular, derived from the seed.

## Outer ring (10): infra health

- Semi-transparent border.
- One bar per resource: CPU, memory, each partition (including the NAS one), network and internet.
- **The length is the usage** (Hil's decision: bigger is worse). Each resource has an equal maximum slice (the usable arc of the ring divided by the number of resources, gaps discounted), and the bar fills `valor%` (value%) of that slice, never less than the visible minimum.
- **Color by value** (Hil's decision): below 60%, normal color; from 60% to 89%, warning (`--z-warn`); from 90% up, danger (`--z-fail`). The state comes from these limits, not from a JSON field.
- The spacing and distribution pattern is the same as the middle ring's.
- The state also appears in text in the accessible summary, never only in color.

## Angular distribution (middle and outer rings)

- Angles measured clockwise from 12 o'clock.
- **Preferred zone:** everything except the bottom right quadrant. That is, the left and the top: from 6 o'clock, through 9 and 12, up to 3 (180° → 90°, clockwise through 0°).
- **Testable rule:** at most 30% of the drawn length of each ring falls in the bottom right quadrant (90°–180°, from 3 to 6 o'clock).
  - *Revision of 2026-12-03, during construction:* the first version used the semicircle from 7:30 to 1:30. It is impossible to satisfy, because the inactive ones live in the right half and only 3 bars would fit between 0° and 45°.
  - The "left and top" reading is the one in Hil's words: "até 30% pode chegar na parte inferior e na direita" (up to 30% may reach the bottom and the right).
- The positions come from a seeded pseudo-random generator. The seed is `data-z-seed`, combined with the `id` of each bar. The same data always produces the same drawing, and a new bar does not shuffle the others.

## List (right)

- **Title** with a count ("Projetos ativos (3/7)", Active projects: active over the total of maintained projects, active and inactive; Hil's decision on 2026-12-03) and, on the right, the name of the selected item. A horizontal line leaves the title; connector 1 arrives on it.
- **Items** in the shell's chevron format (corner cut at top left and bottom right, following the shape of the corners). Each item has an icon in a frame on the left, the name, a mini 4-segment meter and "op x% | prog y%".
- **Selected item:** highlighted with the inner glow, like the pressed `z-btn`, and the details.
- **Selection:**
  - by click or keyboard (arrows, Home and End; a single tab stop, radio group pattern with `aria-checked`);
  - swaps the core and reroutes the connectors;
  - fires the event `z-orbit:select` with the item's `id`.

## Connectors

- **Connector 1 (active):** leaves (6), rises diagonally to the start of the title line and follows it.
- **Connector 2 (active):** leaves (6) and, with one bend, reaches the middle of the left edge of the selected item, where it ends in a dot.
- **Inactive connectors:** one for each other item, fainter, with the same bend design.
- The connector SVG covers the whole component, is recalculated when the size changes (`ResizeObserver`) and stays out of accessibility (`aria-hidden`).
- When the selection changes, the active connector migrates with animation: the old one fades and the new one lights up.
