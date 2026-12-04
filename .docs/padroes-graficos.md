---
id: cockpit.design.graficos
title: "Chart patterns"
summary: "Standard for front end charts: the current mirrored pattern for time series (inbound above, outbound below, 1/2/5 ceiling, gap, accessibility). Read when drawing or changing a chart."
kind: guide
tags: [design, graficos, charts, a11y]
parent: cockpit.design
status: stable
updated: 2026-12-28
---

# Chart patterns

## Context

Front end standard (`web/app`). New patterns enter here as Hil defines them; until then the only current one applies.

| Pattern | When to use | Status |
| --- | --- | --- |
| Mirrored | every time series chart in the cockpit (traffic, CPU, memory, latency...) | current |

Today a single pattern applies: **mirrored**, for every time series (inbound above zero, outbound below, 1/2/5 ceiling, a gap breaks the line, accessible text). Read when drawing or changing a chart; the rules are in [Mirrored](#mirrored-current) and the shared geometry in [app-web.md](app-web.md).

## Mirrored (current)

1. Inbound or positive value **above** the zero line, outbound or negative **below**; a series without direction (CPU, memory) uses only the positive half, from 0 to the ceiling.
2. Thin line (~1.4 to 1.5 px, `non-scaling-stroke` in SVG) over a translucent area (~0.16 to 0.18). Colors from zui tokens (`--z-chart-*`: inbound blue, outbound orange), never fixed in the code; the shape also distinguishes (inbound solid, outbound dashed, different markers).
3. Readable Y axis, with a stable 1/2/5×10^n ceiling: rises immediately, descends slowly.
4. Marker for the current value and the window peak; current number in a large font (KB/s, MB/s).
5. Hover/focus/arrows: vertical line and exact values of the closest real point; the cursor-instant conversion is the same as the drawing's.
6. A gap breaks the line; "no data" never becomes zero.
7. Accessible text: `role="img"` with a short `aria-label` (current values and peak) and a summary for screen readers.
8. Respect `prefers-reduced-motion`. Alert threshold bands belong to the user, never fixed in the code.

Shared geometry: `lib/traffic.js` (`chartModel`, `pathD`, `areaD`, `niceScale`) for SVG; `lib/turbo.js` for the canvas. See [app-web.md](app-web.md).
