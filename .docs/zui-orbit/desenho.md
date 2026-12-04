---
id: cockpit.zui.orbit.desenho
title: "z-orbit: intent, goals and approaches"
summary: "Intent, goals, out of scope, anti-goals, zui constraints and approaches of the z-orbit (central panel of Hoje). Read before changing what the component sets out to do."
kind: guide
tags: [zui, orbit, intencao]
parent: cockpit.zui.orbit
status: stable
updated: 2026-12-28
---

# z-orbit: intent, goals and approaches

## Context

The z-orbit is the central panel of **Hoje** (Today): a circle with the item in focus and the state of projects and infra around it, plus a list of items in chevron shape. Approved by Hil on 2026-12-03. This node carries the why (intent, goals, anti-goals, approaches). The anatomy is in [anatomia.md](anatomia.md).

## Intent

The z-orbit is the central panel of Hoje in the z-cockpit. It has two halves linked by connectors:

- a **circle** that shows the item in focus and, around it, the state of all projects and of the infra;
- a **list of items** in chevron shape.

It is born for Hil's case (their server, with all the data), but it is a zui component. Other dashboards can use it in **basic mode**: items, one selected, details in the circle and merely decorative bars.

Visual references (images sent in the conversation of 2026-12-02–03): "Detalhe_Circulos_Lista", "detalhes dos conectores" (connector details) and the detail of the circle numbered 1 to 10.

## Goals

1. Draw the three rings, the bars, the core and the connectors according to the rules below.
2. Read the data from a JSON (file or URL) and update itself.
3. Animate each change slowly: a project going from 50% to 100% makes the bar grow, and the others rearrange.
4. Work with partial data. What is missing becomes decoration, never invented data.

## Out of scope

- Mobile layout (Hil's decision: another approach, later). Below a minimum width the component simply does not draw itself side by side; see "Minimum width".
- Collecting the data: CPU, partitions and the like come from the collectors (task 02) and from the cockpit API. The z-orbit only reads the JSON.
- Changing priority, activating or executing something on selection. Selecting only switches the focus (rule from `.docs/visoes.md`).

## Anti-goals

- **Bars that jump on every update.** Every "random" position comes from a stable seed.
- **Decoration presented as data.** Decorative bars stay outside the accessibility tree, and the screen reader never reads them as values.
- **Invented image.** Without a capture, the core uses typography only (`.docs/visoes.md`).
- **Continuous animation.** The component only animates when data changes; idle, it does not consume CPU.

## Constraints (from zui)

- Zero dependencies.
- CSS in `@layer zui.components`, with `z-orbit…` names.
- Colors, spacing and timings only through tokens; the lint must be empty.
- State by ARIA or attribute, never by class.
- JS in a module `data-z="orbit"`, with `init`/`destroy`.
- Tests with `node --test` and the fake DOM.
- Section in the docs (`packages/zui/docs/index.html`).
- Docs and code in English (the docs were in Portuguese until 2026-12-28).
- Without JS: the core and the list appear and work (the list is HTML with links or buttons); only rings and connectors are missing.

## Approaches considered

| | How | Trade-off |
| --- | --- | --- |
| **A (chosen)** | Rings, bars and connectors in an `<svg>` built by JS from the data; core and list in HTML with zui components | Precise arcs with caps, glow and thickness per ring; tokens and theme work; text stays text. Costs a JS geometry module |
| B | Rings with `conic-gradient` and SVG only for the connectors | Less JS, but no rounded caps, no glow per bar and no good animation; still needs JS to compute |
| C | Canvas | Poor text and accessibility, no tokens, blurry without manual care |

Hil chose A and asked that it read JSON and animate the changes.
