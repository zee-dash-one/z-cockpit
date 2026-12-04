---
id: cockpit.zui.orbit.dados
title: "z-orbit: data, animation, accessibility and minimum width"
summary: "JSON format of the z-orbit, basic mode and partial data, animation, accessibility and minimum width. Read when feeding the orbit or touching motion and screen readers."
kind: reference
tags: [zui, orbit, dados, acessibilidade]
parent: cockpit.zui.orbit
status: stable
updated: 2026-12-28
---

# z-orbit: data, animation, accessibility and minimum width

## Context

z-orbit input (three forms, order of priority), proposed JSON format, behavior with partial data, animation, accessibility (SVG outside the tree, live region) and minimum width. Read when connecting a new data source or touching animation and a11y. Cockpit data map in [../app-web/endpoints.md](../app-web/endpoints.md).

## Data

### Input

Three forms, in order of priority:

1. `zui` calls `update(el, data)` (function exported by the `orbit` module) with an object.
2. `data-z-src="url-ou-arquivo.json"` (URL or file): the module fetches at initialization and, with `data-z-refresh="60"` (seconds), again at each interval. A fetch failure keeps the last drawing and marks `data-state="stale"` (the component discreetly shows that the data is old).
3. `<script type="application/json" class="z-orbit__data">` inside the component.

### Format (proposal)

```json
{
  "title": "Projeto (foco)",
  "listTitle": "Projetos ativos",
  "selected": "uzstore",
  "items": [
    {
      "id": "uzstore", "name": "UZStore", "icon": "box",
      "active": true, "progress": 68,
      "image": "/capturas/uzstore.webp",
      "status": { "label": "Estágio", "value": "Em movimento", "state": "ok" },
      "groups": [
        { "label": "Operacional", "value": 100, "unit": "%" },
        { "label": "Progresso", "value": 68, "unit": "%" }
      ],
      "action": { "label": "definir melhoria no checkout", "href": "#", "running": false },
      "summary": "op 100% | prog 68%"
    },
    { "id": "z-arquivo", "name": "z-arquivo", "active": false, "updated": "2026-10-14T09:30:00-03:00" }
  ],
  "infra": [
    { "id": "cpu", "label": "CPU", "value": 34 },
    { "id": "mem", "label": "Memória", "value": 71 },
    { "id": "disk-root", "label": "Partição /", "value": 55 },
    { "id": "nas", "label": "NAS", "value": 82 },
    { "id": "net", "label": "Rede", "value": 12 },
    { "id": "wan", "label": "Internet", "value": 30 }
  ]
}
```

- Active items feed the list and the left half of the middle ring.
- Inactive ones feed the right half. `updated` (ISO date of the last update) sets the length; an inactive one without `updated` counts as the oldest.
- `infra[].value` is the usage, from 0 to 100. For network and internet, the collector already delivers bandwidth usage in %.
- `groups.unit` is `%` (value 0–100) or `x/y` (with `value` and `max`).

### Basic mode and partial data

| Missing | Behavior |
| --- | --- |
| `infra` | outer ring with decorative bars from the seed, `aria-hidden` |
| inactive items, or none with `updated` | decorative right half |
| `progress` of the active ones | decorative left half |
| `image` | typography-only core |
| everything except items and selection | the basic mode: everything around is decorative |

Decorative bars use the same geometry and the same 70% rule, with fixed values derived from the seed.

## Animation

- Each bar is described by its start and end angles. On an update, the module computes the whole new drawing and interpolates, for each bar, from the old angle to the new one. So, when a bar grows, the neighbors slide to keep the gaps.
- **New bar:** is born from zero length at its center. **Removed bar:** shrinks to zero and leaves.
- **Slow duration:** the token `--z-dur-slow`, which already exists (1600ms; zero with reduced motion), with `--z-ease`, via `requestAnimationFrame`. CSS does not transition SVG paths reliably.
- **Core numbers** (the group values): swap with a short fade (`--z-dur-fast`). The segmented bar animates through `z-meter` itself.
- **`prefers-reduced-motion`:** jumps straight to the final state.
- **Off screen or hidden tab:** does not animate, applies the final state.

## Accessibility

- The SVG stays outside the accessibility tree (`aria-hidden`).
- **Contained core (adjustment of 2026-12-03):** the core text sits in the square inscribed in the circle (`z-orbit__body`, inset of 14.65% per side), anchored at the top. Switching items does not change the title position, and nothing leaves the circle. A line that does not fit is cut with an ellipsis (title, label, stage, action, name in the list); on hover or focus, a popover (`z-orbit__tip`) shows the whole text. The screen reader already reads the full text.
- **List (adjustment of 2026-12-03):** the little bar of each item has 10 thin lines, one lit for every 10% completed, near the top right corner; the "op | prog" text sits below, with breathing room. The icon frame follows the chamfer of the top left corner. The convergence point sits 12px inside the edge of the core, and the active connector is 2px.
- A visually hidden summary (`z-orbit__readout`) lists the real data in text: active projects with progress, inactive ones and each infra resource with value and state. Decorative bars are not included in it.
- The list is a named radio group. A separate, visually hidden element (`z-orbit__live`) is the polite live region (`role="status"`, `aria-live="polite"`) and announces only the change of selection; the core is not a live region, because its text also changes on every data update.
- A handwritten icon (svg) inside an item is regenerated by the component: after `destroy` and `init`, the item shows the initials, unless the data carries `icon`.

## Minimum width

Below the width at which circle and list fit side by side (it will live in a token, for example 880px), the component puts the list below the circle and hides the connectors. This is only to avoid breaking; the real mobile layout is left for later.
