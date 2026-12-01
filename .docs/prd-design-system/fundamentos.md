---
id: cockpit.design.prd.fundamentos
title: "Design system: foundations (colors, typography, space, radius, glow)"
summary: "Design system tokens: palettes (spec and portal), adopted palette, states and symbols, mono typography, spacing, radii, lines, glow, transition and depth. Read it when defining CSS or tokens."
kind: reference
tags: [design, tokens, cores, tipografia]
parent: cockpit.design.prd
status: draft
updated: 2026-12-28
---

# Design system: foundations (colors, typography, space, radius, glow)

## Context

Visual foundations of the design system: sections 4.1 to 4.12 of the PRD. Token names are PROPOSAL; the adopted colors and typography are marked as DECIDED (2026-12-01, applied in `web/shell/index.html`). Read it when writing CSS or tokens, or when checking contrast. State mapping in [4.5](#45-mapping-of-state-to-color-and-symbol); typography in [4.6](#46-typography); the palette decision still appears in [pending decisions](decisoes.md#1-palette).

## 4. Foundations

Token names are PROPOSAL. Color values with a source are marked.

## 4.1 Colors — specification palette

Source: specification PDF, through Hil's request. Contrast calculated in this PRD (WCAG 2.x, luminance ratio).

| Token | Value | Role | Contrast on background | On surface |
| --- | --- | --- | --- | --- |
| `--color-bg` | `#101219` | base background | — | — |
| `--color-surface` | `#1C1F2A` | raised surface | — | — |
| `--color-geometry` | `#77738F` | arcs, connections, lines | 4.13 | 3.62 |
| `--color-focus` | `#B7AEDC` | accent, selection, focus | 9.00 | 7.90 |
| `--color-ok` | `#83AA95` | healthy | 7.26 | 6.37 |
| `--color-warn` | `#C0A16E` | attention / degraded | 7.63 | 6.70 |
| `--color-fail` | `#C98285` | failure | 6.25 | 5.49 |
| `--color-unknown` | `#777B8B` | unknown | 4.45 | 3.90 |

**VERIFIED** notes (calculation):

- `--color-geometry` does not reach 4.5 in text. Decorative and line use only. Text never uses this color.
- `--color-unknown` is below 4.5 in small text and below 3 only in extreme cases. In text, use `--color-text-muted` (below) with the unknown symbol. The color is reserved for the icon.

## 4.2 Colors — portal palette

Source: existing portal, through Hil's request.

| Role | Value | Contrast on `#10131b` |
| --- | --- | --- |
| background | `#10131b` | — |
| accent | `#b8a3ff` | 8.59 |
| green | `#77dfb0` | 11.46 |
| amber | `#f3ce84` | 12.35 |
| red | `#ff7b8a` | 7.47 |

## 4.3 Adopted palette

**DECIDED by Hil (2026-12-01): specification palette (4.1).** The portal keeps its own palette (4.2), because it is outside the cockpit repo. Changing the cockpit palette only changes token values; names and components do not change.

- **Verified** (contrast calculated on background `#101219` and surface `#1C1F2A`):
  - accent `#B7AEDC`: 9.00:1 and 7.90:1;
  - healthy `#83AA95`: 7.26:1 and 6.37:1;
  - attention `#C0A16E`: 7.63:1 and 6.70:1;
  - failure `#C98285`: 6.25:1 and 5.49:1;
  - unknown `#777B8B`: **4.45:1 and 3.90:1**, below 4.5:1 in text;
  - geometry `#77738F`: **4.13:1 and 3.62:1**, decorative only.
- **Resulting rule:** state text uses the *muted* color (`#9A97AD`, 6.60:1 and 5.79:1). The state color goes on the symbol, which needs 3:1.
- **Remaining pending item:** the portal (`/opt/zlab`) keeps its own palette. Changing it is work outside the cockpit repo.

## 4.4 Colors — text and auxiliary states

| Token | Value | Source |
| --- | --- | --- |
| `--color-text` | `#EDEDED` | **VERIFIED** base color of the anatomy SVG |
| `--color-text-muted` | `#B8B6CF` | **VERIFIED** color of the mono text in the anatomy SVG |
| `--color-line` | `#55556E` | **VERIFIED** stroke of the regions in the anatomy SVG |
| `--color-surface-selected` | `#333247` | **VERIFIED** active item in the anatomy SVG |
| `--color-na` | `--color-text-muted`, hollow outline | PROPOSAL |

## 4.5 Mapping of state to color and symbol

The states come from spec 6. Color and symbol are PROPOSAL, except where the image shows the use.

| State | Color | Symbol | Text |
| --- | --- | --- | --- |
| healthy | `--color-ok` | filled circle | "saudável" (healthy) or "ok" |
| degraded | `--color-warn` | triangle | "degradado" (degraded) |
| failure | `--color-fail` | marked diamond | "falha" (failure) |
| unknown | `--color-unknown` | circle with question mark | "desconhecido" (unknown) |
| not applicable | neutral, hollow | dash | "não se aplica" (not applicable) |
| stale | color of the last state, dimmed | clock | "há N min/h/d" (N min/h/d ago) |

Priority (high, medium, low) always uses text. The image shows "alta" (high) in the failure tone and "média"/"baixa" (medium/low) in a neutral tone. **VERIFIED**

## 4.6 Typography

**DECIDED (2026-12-01, applied in `web/shell/index.html`):** **monospaced typography across the whole shell**, as in the reference image (titles, menu, lists, labels and clock). The spec asks for mono in metadata; the visual reference extends that to all content, and Hil chose to follow the reference.

| Token | Value |
| --- | --- |
| `--mono` | `"JetBrains Mono", "IBM Plex Mono", ui-monospace, "SFMono-Regular", "Cascadia Mono", Menlo, Consolas, monospace` (local fonts; none is downloaded from the internet) |

| Token | Size | Use |
| --- | --- | --- |
| `--fs-xs` | 11 px | metadata, counts, state |
| `--fs-sm` | 12.5 px | secondary lines, labels |
| `--fs-md` | 14 px | body, list rows |
| `--fs-lg` | 17 px | project name on a card |
| `--fs-xl` | 22 px | name in detail |
| `--fs-2xl` | 36 px | screen title |
| (core) | 34 px (28 px empty; 22 px on narrow screen) | name of the project in focus |

Section titles: 18 px, weight 400, `//` prefix in italics in the geometry color. Weight 400 almost everywhere; 500 on the brand name. Minimum of 11 px.

## 4.7 Spacing

PROPOSAL. 4 px scale: `--space-1` 4, `--space-2` 8, `--space-3` 12, `--space-4` 16, `--space-5` 24, `--space-6` 32, `--space-7` 48. Minimum side gutter on narrow screens: 16 px.

## 4.8 Radii and chamfer

**DECIDED (applied).**

| Token | Value | Use |
| --- | --- | --- |
| `--r-sm` | 6 px | buttons, cards, list rows |
| `--r-md` | 10 px | menus, request card |
| `--r-lg` | 22 px | panels of the other screens, infrastructure block |
| `--r-xl` | 40 px | organic outlines (active projects, attentions, pending agents, rule of three) |
| `--chamfer` | 12 px | cut bottom-right corner on project cards and Portfolio rows |
| pill | 999 px | next action, chips |

## 4.9 Line thickness

PROPOSAL. **VERIFIED** the spec asks for thin lines.

| Token | Value | Use |
| --- | --- | --- |
| `--line-hairline` | 1 px | dividers, borders |
| `--line-geometry` | 1 px | connections and thin arcs |
| `--line-arc` | 4 px | core state arc |
| `--line-focus` | 2 px | keyboard focus outline |

## 4.10 Glow and transparency

PROPOSAL.

| Token | Value | Use |
| --- | --- | --- |
| `--glow-focus` | `0 0 12px` with `--color-focus` at 35% | main selection only |
| `--alpha-geometry` | 35% to 60% | decorative geometry |
| `--alpha-backdrop` | default 0%, user adjustable 0 to 100% | background image |
| `--alpha-scrim` | 60% of `--color-bg` | legibility gradient over image |

Rule: glow is never the only mark of selection. Selection also raises contrast and shows details.

## 4.11 Transition duration

PROPOSAL. **VERIFIED** the spec asks for brief, interruptible transitions.

| Token | Value | Use |
| --- | --- | --- |
| `--motion-fast` | 120 ms | hover, focus |
| `--motion-base` | 200 ms | selection change, open/close detail |
| `--motion-slow` | 320 ms | layout reflow |
| `--motion-ease` | `cubic-bezier(.2,0,0,1)` | default |

With reduced motion, all durations become 0 ms and arcs do not animate.

## 4.12 Depth levels

PROPOSAL.

| Level | Layer | Notes |
| --- | --- | --- |
| 0 | `EnvironmentLayer` (color, image, vignette) | never intercepts interaction |
| 1 | `GeometryLayer` | decorative, no events |
| 2 | content (cards, lists) | `--color-surface` surface |
| 3 | main selection | luminous outline and higher contrast |
| 4 | `ContextDetail` | inspection surface |
| 5 | `ConfirmationDialog` and feedback | above everything, with trapped focus |
