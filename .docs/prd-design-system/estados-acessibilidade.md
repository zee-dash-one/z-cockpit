---
id: cockpit.design.prd.estados-acessibilidade
title: "Design system: states, accessibility and acceptance criteria"
summary: "State and feedback rules (old data is never green), keyboard, focus, contrast, motion, width and zoom, and the spec and design system acceptance criteria. Read it to validate or review a screen."
kind: reference
tags: [design, estados, a11y, aceite]
parent: cockpit.design.prd
status: draft
updated: 2026-12-28
---

# Design system: states, accessibility and acceptance criteria

## Context

Sections 8 to 10 of the PRD. Central rule: old data never appears as green and a collection failure preserves the last observation with its age. Accessibility (keyboard, visible focus, 4.5:1 contrast, names, reduced motion, 320 px, 200% zoom) and the acceptance criteria: 10.1 copied from the spec, 10.2 derived (PROPOSAL). Use as a review checklist.

## 8. States and feedback

**VERIFIED** (spec 6 and 8). The health states of the spec: healthy, degraded, failure, unknown, not applicable. Freshness is a cross-cutting axis.

| State | When | Shows | Does not |
| --- | --- | --- | --- |
| **Loading** | fetch in progress | `LoadingState` on the region. Previous data stays visible if any | does not shift the layout or steal focus |
| **Empty** | no items or no data | `EmptyState` with the reason (nothing pending, no collection) | does not fake zero. "No data" is different from "zero" |
| **Error** | read or write failure | `ErrorState` with reason and retry | does not erase the last data. A failed edit keeps the draft |
| **Conflict** | the value changed on the server during the edit | shows the current value and the draft. Hil chooses | does not overwrite silently |
| **Stale** | observation passed its validity | last state dimmed, clock symbol and age | never green |
| **Unknown** | never collected, or cannot be determined | question mark symbol, text "desconhecido" (unknown) | never green, never an invented failure |
| **Failure** | the collection or check reports a problem | failure color, symbol, text and reason | is not the same as service unavailable |
| **Not applicable** | the item does not apply to the entity | hollow dash, "não se aplica" (not applicable) | does not count as healthy or as failure |

### Central rule

**Old data never appears as green.** **VERIFIED** (spec 4, InfraPulse). Stale data keeps the last state in a dimmed tone, with the clock symbol and the age. Green applies only to an observation within validity.

### Other rules

- **VERIFIED** A collection failure preserves the last successful observation and states its age. A failure never replaces it (spec 6).
- **VERIFIED** An unavailable service (the API does not respond) is different from infrastructure turned off. The `SystemHeader` shows the two separately.
- **VERIFIED** A failed approval does not simulate success. Decision and execution have separate states.
- **VERIFIED** An acknowledged alert is not resolved.
- **VERIFIED** Critical items can be signaled. They are never selected automatically during interaction.
- **VERIFIED** The `FeedbackSurface` does not duplicate persistent alerts (spec 3).
- **PROPOSAL** Toasts last 6 s and stay open while there is focus. An error with an action does not dismiss itself.
- **PROPOSAL** Validity thresholds are configurable (spec 6), with a default per collection type to be defined by Hil.

## 9. Accessibility and responsiveness

**VERIFIED** (spec 7, acceptance criterion 10). The numbers are PROPOSAL.

### Keyboard

- Every action is reachable by keyboard, in visual order.
- `EntitySelector`: arrows move, Enter or Space selects.
- `ContextDetail`: Esc closes and returns focus to the origin.
- `ConfirmationDialog`: trapped focus, Esc cancels.
- Global shortcuts (if any): no conflict with screen readers. PENDING: the list of shortcuts does not exist.
- Skip link to main content at the top.

### Visible focus

- `FocusRing` on every interactive element. Never remove `outline` without a substitute.
- Keyboard focus and main selection are different marks.

### Contrast

- Normal text: 4.5:1 or more. Large text and state icons: 3:1 or more.
- **VERIFIED** (calculation in section 4.1) `--color-geometry` and `--color-unknown` are not fit for small text.
- Over a background image, text uses a surface or legibility gradient. Changing the background does not reduce legibility (acceptance criterion).
- Validate the contrast of each token pair when the palette is decided.

### Accessible names

- Every control has a name. An icon without text has `aria-label`.
- Semantic color always with text or symbol.
- Progress bars exist only with a real metric. They have `role="progressbar"` with value and maximum, or equivalent text.
- Decorative marks (`//`, geometry, image) are hidden from the screen reader.
- Page language: `pt-BR`.

### Reduced motion

- With `prefers-reduced-motion: reduce`, transitions go to 0 ms and no arc animates.
- No mandatory continuous animation. **VERIFIED**

### Narrow width

- No horizontal scrolling. Test at 320 px. **PROPOSAL** for the number.
- Navigation collapsed into icons, with accessible name and label on long press or menu.
- Stacked lists. Each row becomes two bands, with the label beside the value (design.md).
- Touch targets of 44 px or more on narrow screens. PROPOSAL.
- Geometry simplified or absent. Use does not depend on it.

### Zoom

- Works at 200% zoom without loss of content. PROPOSAL.

## 10. Acceptance criteria

### 10.1 From the specification (section 11, copied)

**VERIFIED**

- Switching focus causes no execution, priority changes or activation.
- Only the selected entity receives enlarged details.
- Changing the background does not reduce legibility or change layout or data.
- Removing decorative geometry does not prevent use.
- A collection failure preserves the previous snapshot and states its age.
- A fourth project is not activated silently.
- Approval requires inspection, identifies scope and distinguishes execution from decision.
- View modes share data and preserve selection.
- No password is presented or stored by the cockpit.
- The interface works by keyboard and at reduced width.
- There are no fictitious percentages, Japanese text or default anime images.

### 10.2 From the design system (derived, PROPOSAL)

1. Every component in section 6 has inputs, events, states and accessibility documented and one example per state.
2. No color, size, space, radius or duration value appears outside a token.
3. Changing the palette changes only the token values. No component changes.
4. Every semantic state has color, symbol and text. A test turns off color and the information stays readable.
5. Stale, missing or unknown data never renders with `--color-ok`.
6. Every text/background pair reaches 4.5:1 (normal text) or 3:1 (large text and state icon), with the chosen palette.
7. Every interactive element has visible keyboard focus.
8. With reduced motion, no visible animation or transition occurs.
9. At 320 px width there is no horizontal scrolling.
10. The `ImageBackdrop` and the geometry have `aria-hidden` and receive no events.
11. A failing edit preserves the draft. A conflict never overwrites silently.
12. The Hoje (Today) screen, with no data at all, shows only empty states and em dashes. No number, percentage or sample name.
13. Generic components do not import project or agent rules.
14. All visible text is in Portuguese.
