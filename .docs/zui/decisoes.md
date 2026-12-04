---
id: cockpit.zui.decisoes
title: "zui: decisions, work order and construction pending items"
summary: "zui decisions: name, BEM, CSS layers, tokens, spacing, grid, shapes, component families, JS; work order. Read it when creating or renaming a component."
kind: decision
tags: [zui, design-system, decisoes, tokens]
parent: cockpit.zui
status: stable
updated: 2026-12-28
---

# zui: decisions, work order and construction pending items

## Context

Design decisions of zui (name `zui`, prefix `z-`, light BEM, `@layer` layers, `--z-*` tokens, 4 px scale, grid, corner shape, component families, `zui.js`), the work order and what was left for whoever builds it. Items marked "my proposal" are Claude's, still subject to Hil. Read it when creating, renaming or unifying a component. State of each plan in [estado.md](estado.md).

## Name and prefix

- Name: **zui** (Hil's decision).
- Class prefix `z-`, variable prefix `--z-`, attribute prefix `data-z`. *(My proposal.)*

## Naming convention *(my proposal)*

Light BEM:

- block: `z-btn`, `z-panel`, `z-list`
- element: `z-panel__head`, `z-panel__body`, `z-list__item`
- modifier: `z-btn--primary`, `z-list--tree`, `z-panel--tone`

**State comes from ARIA or an attribute, never from a class:** `aria-pressed`, `aria-busy`, `aria-expanded`, `aria-selected`, `aria-current`, `aria-invalid`, `disabled`, `data-state="done|current|todo"`. Forced states only for documentation (`is-hover`, `is-focus`) stay in a `zui.docs` layer, outside `dist/zui.css`.

## Structure

```
packages/zui/
  src/
    tokens/      color, type, space, shape, motion, elevation (glow), opacity
    base/        reset, typography, focus, scrollbar
    layout/      container, grid, stack, cluster
    shape/       corner clipping engine (polygons --z-clip, --z-clip-fill, --z-ring-1, --z-ring-2)
    components/  one file per component (CSS) + one JS module when needed
    fonts/       optional @font-face (IBM Plex Mono, Space Grotesk, Inter) + licenses
  docs/          living page (the current Design system), consuming dist/
  build.mjs      joins src/ into dist/, in layer order; pure Node
  dist/          zui.css, zui-fonts.css, zui.js, components/*.js, fonts/
```

## CSS layers

```css
@layer zui.tokens, zui.base, zui.layout, zui.shape, zui.components, zui.utilities;
```

Everything in zui stays inside `zui.*`. The project's CSS, outside any layer, always wins.

## Tokens

Renamed to `--z-*`, keeping values:

- color: structural, text, accent (lavender), semantic (`--z-ok`, `--z-warn`, `--z-fail`, `--z-fail-text`, `--z-fail-dark`), charts, opacities, `--z-pick` (stripe), `--z-band`
- typography: `text.*` scale (display, h1–h4, body, label, caption, code) and families `--z-font-mono|geo|sans`
- motion: `--z-dur-fast` 400 ms, `--z-dur-med` 800 ms, `--z-dur-slow` 1600 ms, `--z-ease`, `--z-glow-in`, `--z-glow-out`
- shape: `--z-corner` (corner size of the component) and the per-corner factors

## Spacing *(my proposal)*

4 px scale: `--z-space-1` 4 · `2` 8 · `3` 12 · `4` 16 · `5` 20 · `6` 24 · `8` 32 · `10` 40 · `12` 48.

- Inner padding of panels and divider lines: `--z-inset` = `--z-space-5` (20 px). It is 18 px today; it goes up 2 px to fit the scale.
- Space between panel header and content: `--z-space-4`.
- No `padding`, `margin` or `gap` with a loose number in components; tokens only.
- Divider lines: one color (`--z-divider`) and always with `--z-inset` padding inside panels. Tables are the exception (lines edge to edge).

## Grid *(my proposal)*

- `z-container`: maximum width and side gutter.
- `z-grid`: 12 columns, `gap` by token (`z-grid--gap-4`). Children with `z-col-{1..12}`; per breakpoint `z-col-sm-*`, `z-col-md-*`, `z-col-lg-*`.
- `z-grid--auto`: automatic columns by minimum width (`--z-grid-min`), like the current `ds-grid`.
- Breakpoints: `sm` 640, `md` 960, `lg` 1280.
- `z-stack` (vertical with gap) and `z-cluster` (wrapping row, with gap) for small composition.

## Corner shape

- `html[data-z-shape="chamfer|semi|round|square"]`, default `chamfer`. Replaces `data-forma` (values in English).
- The current engine (20-point polygons, per-corner factors registered with `@property` and fast transition) becomes `src/shape/`. A component only declares `--z-corner` and uses `--z-clip`, `--z-clip-fill`, `--z-ring-1` or `--z-ring-2`.
- Components with their own shape (button `--cut`, step arrows) use the per-corner point lists (`--z-pts-tl` etc.).

## Component families (unification)

| zui component | Merges what is today |
| --- | --- |
| `z-btn` (+ `--primary --ghost --danger --link --cut`, sizes, `--icon`, `z-btn-group`) | `.btn`, `.bw`, `.ibw`, list icon with actions (becomes `z-btn--icon` with `aria-hidden` and no action) |
| `z-field` + `z-input`, `z-textarea`, `z-select`, `z-combobox`, `z-multiselect`, `z-stepper`, `z-range`, `z-color`, `z-file`, `z-check`, `z-radio`, `z-switch` | `.field`, `.ctl`, `.cw/.cwb`, `.affix`, `.combo`, `.mlist`, `.chk/.rad/.sw` |
| `z-option` | `.lopt`, `.sopt`, `.mopt`, `.combo-opt` (a single choice item only) |
| `z-panel` (+ `__head __body __foot`, `--frame` double frame, `--tone` with color) | `.fset`, `.tpanel`, `.mpanel`, `.cpanel`, `.ds-form`, `.dframe`, `.acc`, `.combo-panel`, frame of `.pgn` |
| `z-list` (+ `--ordered --bullet --compact --actions --tree --timeline`) | `.ls-*`, `.tree/.tn`, `.tl`, `.attn-list`, `.kv`, `.crw` |
| `z-table` | `.tbl`, `.tbar`, `.tfoot` |
| `z-tabs` | `.tabs` |
| `z-pagination` | `.pgn` |
| `z-accordion` | `.acc` (on top of `z-panel`) |
| `z-alert` | `.alert` (on top of `z-panel--tone`) |
| `z-dialog` | `dialog.modal`, `.mpanel`, `.m-*` |
| `z-chip` | `.pill`, `.chip`, `.tag`, `.st` |
| `z-progress`, `z-steps`, `z-meter`, `z-gauge` | `progress`, `.pbar`, `.steps`, `.chevs`, `.rmeter`, `.gauge`, `meter` |
| `z-swatch` | `.cs`, `.oct/.edge` used as sample |

The `.oct` and `.edge` classes stop being public API; they become an internal detail of the shape engine.

## JS *(my proposal)*

- `zui.js` (ES module) wires everything that has `data-z="..."` on load by itself and exposes `zui.init(root)` for content inserted later.
- One module per component in `components/*.js`, each with `init(el)` and `destroy(el)`, importable on its own.
- No dependency, no global state beyond a `WeakMap` per element. Corner shape choice remembered in `localStorage` only if the project asks for it (`data-z-shape-persist`).

## Documentation

- `packages/zui/docs/index.html` is the current Design system page, migrated to the `z-*` classes and consuming `../dist/`.
- Each component: example, copyable markup, states, ARIA and keyboard.
- `.docs/zui.md` (this file) holds the decisions; the package README, the usage.

## Cockpit as a client

- The shell (`web/shell/index.html`) starts loading `zui.css` and `zui.js` and keeps only the app CSS (Hoje (Today), Portfólio (Portfolio), Agentes (Agents), side menu), written with zui tokens and pieces.
- Publication: `dist/` copied to `/opt/data/z-cockpit/www/zui/`, with backup, like the shell today.

## Work order *(my proposal)*

1. Package skeleton, build, tokens, base, shape engine and grid. Empty docs page consuming `dist/`.
2. Components, one family at a time (button, field, panel, list, table, navigation, feedback, dialog), migrating the matching section of the docs page.
3. The cockpit shell consumes zui; app CSS rewritten with tokens; embedded CSS leaves `index.html`.
4. Visual comparison: captures of the old and new page in the four corner shapes, per tab.

## What is left for whoever builds

- Exact order of the families within step 2.
- Final width values of `z-container` and of `--z-grid-min`.
- Format of the copyable examples in the docs page.
- Visual adjustments of 1 to 2 px that the spacing scale causes, as long as they are recorded.
