---
id: cockpit.design.prd.geometria
title: "Design system: geometry and composition"
summary: "Geometric elements (arcs, core ring), rules for decorative use, layout by width and the applied visual language of the concept screen. Read it when drawing layout, outlines or the orbit."
kind: reference
tags: [design, geometria, layout]
parent: cockpit.design.prd
status: draft
updated: 2026-12-28
---

# Design system: geometry and composition

## Context

Section 5 of the PRD: decorative geometry (never carries exclusive information), width breakpoints and the applied visual language from the reference `Tela conceitual Cockpit.png` (DECIDED on 2026-12-01, without images in this phase). Read it when touching responsive layout, organic outlines or the central panel. Tokens in [foundations](fundamentos.md).

## 5. Geometry and composition

### 5.1 Elements (VERIFIED: spec 3; image; anatomy SVG)

- **Arcs.** Core ring, in a 4 px stroke with segments of different length. They can express qualitative state (spec 4). Percentage only with a real metric.
- **Connections.** Thin curves link the core to the selected item of the rail. The connection follows the selection.
- **Circular core.** Contains name, stage, operational state, movement, next action and data age. Background: project capture, cropped, desaturated and with a gradient. Without a capture: typographic identity or neutral geometry.
- **Project rail.** Up to three cards. The unselected ones stay compact.
- **Anchor points.** Small points at the ends of the connections (`GeometryAnchor`).
- **Region outlines.** Thin chamfered lines around infrastructure, attentions, agents and the rule of three.

### 5.2 Rules

1. **Geometry is decorative.** It holds no exclusive information. Every arc state also appears as text or symbol.
2. **Derived from the layout.** Anchor points come from the real positions of the regions (spec 3). The geometry recalculates on resize.
3. **No absolute positioning as the layout base.** The layout uses flow, grid and flex. The geometry is an overlay layer, without `pointer-events`, that reads the positions and draws. PROPOSAL for implementation.
4. **Removable.** With the geometry turned off, the screen remains readable and operable. It is an acceptance criterion.
5. **No text contrast.** `--color-geometry` is not fit for text (4.13:1).
6. **Hidden from screen readers.** `aria-hidden="true"`.

### 5.3 Layout by width

**VERIFIED** (spec 7). Breakpoints are PROPOSAL.

| Width | Range (PROPOSAL) | Composition |
| --- | --- | --- |
| Wide | 1200 px or more | navigation on the left, core in the center with the selector beside it, peripheral information around and below |
| Medium | 720 to 1199 px | focus and selector close together, periphery below |
| Narrow | less than 720 px | collapsed navigation, focus in adapted format, stacked lists, simplified geometry |

At any width: no mandatory horizontal scrolling. On a narrow screen, the core becomes a compact block with name, state and next action. The arcs may disappear without loss of information.

---

### 5.4 Applied visual language (reference: `Tela conceitual Cockpit.png`)

**DECIDED (2026-12-01, applied in `web/shell/index.html`).** No images in this phase.

- **Background:** gradient from `--bg` to `--bg-deep`, with two lilac radial glows (top right corner and center). Fixed.
- **Geometry layer:** a fixed SVG behind everything, with thin curves (1.2 px, lilac at 10 %) in the top right corner and one at the footer. Decorative, `aria-hidden`, does not intercept clicks.
- **Menu:** "Z" brand in a square with inner glow; vertical track with one point per screen; active item with a lilac gradient that reaches the menu edge, and the track point lit. Line icons (1.5 px) on all screens. Infrastructure at the foot of the menu, in an outline with a 40 px bottom left corner.
- **Focus core:** ring with three thick arcs (2.4 px) and glow (`drop-shadow`), four short marks on the left and an anchor point on the right. The center is a dark circle with left aligned text: label "projeto (foco)" (project (focus)), name, stage, segmented gauges (empty until a metric exists), "próxima ação" (next action) in a pill.
- **Connector:** thin line with a point, linking the core to the project in focus on the rail. Disappears below 1100 px.
- **Project cards:** chamfered, with icon in a column separated by a line, name, four-segment indicator and "op — | mov —". The focused one has a lilac border and gradient background.
- **Organic outlines:** open sections with only two borders and a 40 px corner (attentions: left and bottom; pending agents: top and left; rule of three: top).
- **Gauges:** empty segments when there is no metric. Never fill without real data (section 3).
