# zui

Interface framework with a modern terminal look: layered CSS and optional JS, without dependencies. It came out of the z-cockpit design system; the design and the decisions are in [`.docs/zui.md`](../../.docs/zui.md).

## Use

Copy `dist/` into the project and import:

```html
<link rel="stylesheet" href="zui/zui-fonts.css"> <!-- optional: self-hosted fonts -->
<link rel="stylesheet" href="zui/zui.css">
<script type="module" src="zui/zui.js"></script> <!-- optional: behavior -->
```

Everything in zui stays in `@layer zui.*`, so any project CSS outside a layer wins without `!important`.

## Components

Each block is a file in `src/components/<nome>.css` (nome = name); the `docs/index.html` page shows them all, with copyable markup.

- **Buttons:** `z-btn` (variants, sizes, icon, busy) and `z-btn-group`.
- **Fields:** `z-field`, `z-input`, `z-textarea`, `z-select` and `z-option`, `z-combobox`, `z-multiselect`, `z-check`, `z-radio`, `z-switch`, `z-stepper`, `z-range`, `z-color`, `z-file`.
- **Structure:** `z-panel`, `z-list` (includes tree and `z-list--kv`), `z-table`.
- **Navigation:** `z-tabs`, `z-pagination`, `z-accordion`.
- **Feedback:** `z-chip`, `z-alert`, `z-progress`, `z-steps`, `z-meter`, `z-gauge`, `z-swatch`.
- **Dialog:** `z-dialog`.
- **Panel:** `z-orbit` (focus circle, three rings of bars, chevron list and connectors; driven by JSON). Spec in [`.docs/zui-orbit.md`](../../.docs/zui-orbit.md).
- **Typography:** roles `z-text-display`, `-h1` to `-h4`, `-body`, `-reading`, `-label`, `-caption`, `-micro`, `-code`, `-metric` and the `z-tone-*` tones.
- **Layout:** `z-container`, `z-grid`, `z-stack`, `z-cluster`, `z-gap-N`.

Without JavaScript the components appear and work with what HTML already does (native select, checkbox and `<details>`, `<dialog open>`); JS only enhances.

## `data-z` modules

An element with `data-z="nome"` (name) loads `components/<nome>.js` on demand. `zui.init(el)` wires whatever is inserted later.

| `data-z` | Goes on | What it does | Attributes |
| --- | --- | --- | --- |
| `shape-switch` | button group | switches the corner shape | `data-z-shape-value` on the buttons, `data-z-shape-persist` |
| `reveal` | password field button | shows and hides the password | `aria-pressed` |
| `select` | `<select>` | its own popup over the native select | |
| `combobox` | `<input list>` | field with list and `<datalist>` | |
| `multiselect` | `<select multiple>` | multiple choice | |
| `stepper` | `<input type="number">` | plus and minus buttons | |
| `range` | `<input type="range">` | slider value and marks | |
| `tree` | tree list | keyboard navigation | `aria-expanded`, `aria-level` |
| `tabs` | tab list | arrows, Home and End | |
| `pagination` | `<nav class="z-pagination">` | builds the page list | `data-z-total`, `data-z-page` |
| `accordion` | group of `<details>` | accordion over `<details>` | `data-z-exclusive` |
| `table` | table panel | sort, filter, select, paginate | `data-z-all`, `data-z-found`, `data-z-selected`, `data-z-bulk`, `data-z-page-size`, `data-z-size-select` |
| `alert` | alert dismiss button | dismisses the notice | `data-z-dismiss` |
| `dialog` | button that opens the `<dialog>` | opens, closes and returns focus | `data-z-target`, `data-z-close` |
| `orbit` | `<div class="z-orbit">` | draws rings and connectors from the JSON, selection by click and arrows, animates each change | `data-z-seed`, `data-z-src`, `data-z-refresh` (seconds); events `z-orbit:select` and `z-orbit:action`; `update(el, dados)` (dados = data) and `select(el, id)` |
| `copy` | copy button | copies the text and announces through a live region | `data-z-copy`, `data-z-copy-status` |

## Corner shape

`<html data-z-shape="semi">` switches the shape of all elements with `.z-shape`: `chamfer` (default, without the attribute), `semi`, `round` or `square`. The switch animates with `--z-dur-fast`.

The animation lives in a `transition` on `:root`. If the project declares its own `transition` on `:root` or on `html`, it replaces the zui one and the shape switch becomes instant. To keep both, include `--z-k-tl, --z-k-tr, --z-k-br, --z-k-bl, --z-corner-scale` in your list.

## Spacing

Layouts use `--z-gap` (default `--z-space-5`, 20px), set by the `.z-gap-N` classes. It does not inherit: a grid inside another goes back to the default. In the 12-column grid the space between columns is limited to `--z-gap-cap` (1/24 of the width), so as not to overflow a narrow screen.

## Build

```sh
node build.mjs        # generates dist/
node --test "test/**/*.test.mjs"
```

Do not edit `dist/`; edit `src/`.
