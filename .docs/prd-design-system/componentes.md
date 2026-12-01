---
id: cockpit.design.prd.componentes
title: "Design system: component contracts (6.1 to 6.18)"
summary: "Contract of each component: StatusIndicator, FreshnessLabel, EntitySelector, InlineEditor, ApprovalSummary, ContextDetail, states, FocusRing and more. Read it when creating or changing one."
kind: reference
tags: [design, componentes, a11y]
parent: cockpit.design.prd
status: draft
updated: 2026-12-28
---

# Design system: component contracts (6.1 to 6.18)

## Context

Section 6 of the PRD: 18 generic components, each with purpose, inputs, events, states and accessibility. Generic components do not know the rules of projects or agents; functional composition injects that. Components 6.16 to 6.18 were derived from the spec and are not in the original list (see [decision 8](decisoes.md#8-components-projectpreview-nextactioneditor-and-freshnessindicator)). Use `--toc` and read only the component for your task.

## 6. Components

**VERIFIED** (spec 9): generic components do not know the rules of projects or agents. Functional composition injects behavior. Do not create abstractions from superficial similarity.

Convention: `camelCase` inputs are a PROPOSAL of contract. Events are intentions, not calls to the infrastructure (spec 2). Every component respects section 9.

## 6.1 StatusIndicator

- **Purpose:** show operational health, movement or severity with color, symbol and text.
- **Inputs:** `state` (healthy, degraded, failure, unknown, not applicable), `label`, `size`, `showText`.
- **Events:** none.
- **States:** the five above plus stale (via `FreshnessLabel`).
- **Accessibility:** text always available (visible or `aria-label`). Never color only. Symbol contrast of 3:1 or more.

## 6.2 FreshnessLabel

- **Purpose:** show the age of a piece of data in mono text ("há 4 min" (4 min ago)).
- **Inputs:** `observedAt`, `collectedAt`, `validity`, `now`, `reason` (when failing).
- **Events:** none.
- **States:** recent, stale (past validity), no data.
- **Accessibility:** the exact instant goes in `<time datetime>` and in an accessible tooltip. The relative text does not use color only. Updating the relative time does not announce to the screen reader on every tick.

## 6.3 SectionHeading

- **Purpose:** section title with count, in mono, with a `//` mark (as in the image).
- **Inputs:** `title`, `count`, `action` (optional), `level`.
- **Events:** `action` of the expand link, when there is one.
- **States:** normal.
- **Accessibility:** it is a semantic heading (`h2` or `h3`). The `//` mark is decorative and hidden from the screen reader. The count is part of the name.

## 6.4 EntitySelector

- **Purpose:** choose the entity in focus among a few (rail of active projects; list in Portfólio (Portfolio)).
- **Inputs:** `items` (id, name and two states), `selectedId`, `mode` (cards, list, stage), `activeIds`.
- **Events:** `select(id)`. Does not activate, prioritize or execute. **VERIFIED** (spec 4, acceptance criterion 1).
- **States:** selected, unselected (compact), keyboard focus, disabled, empty.
- **Accessibility:** single choice list pattern. Arrows move, Enter or Space selects. `aria-selected` or `aria-current`. Selection and active condition are independent and both have text. Switching mode preserves selection and data.

## 6.5 InlineEditor

- **Purpose:** edit a value in place with save and cancel.
- **Inputs:** `value`, `validate`, `saving`, `error`, `draft`.
- **Events:** `save(value)`, `cancel`, `change(draft)`.
- **States:** read, edit, saving, error (draft preserved), conflict (value changed on the server).
- **Accessibility:** the field receives focus on open. Esc cancels, Enter saves. Error announced with `role="alert"` and linked to the field. On close, focus returns to the trigger. **VERIFIED** a failed edit keeps the draft (spec 8).

## 6.6 AttentionRow

- **Purpose:** one row of alert, blocker or next action with reason and target.
- **Inputs:** `severity` or `priority`, `reason`, `entityLabel`, `origin`, `at`, `acknowledged`, `target`.
- **Events:** `open(target)`, `acknowledge`. Acknowledging does not resolve the cause (spec 4).
- **States:** new, acknowledged, resolved, stale.
- **Accessibility:** the whole row is a single keyboard target. Severity in text ("alta" (high)). The colored marker is complementary. It does not look like a completable task: no completion checkbox.

## 6.7 ApprovalSummary

- **Purpose:** summary of an agent request awaiting a decision.
- **Inputs:** `title`, `agent`, `summary`, `expiresAt`, `state`.
- **Events:** `inspect`. `approve` and `reject` only become active after inspection. **VERIFIED** (spec 4).
- **States:** pending, inspected, expired (blocked), duplicated (blocked), decided, decided with execution pending, execution failed.
- **Accessibility:** the Aprovar (Approve) and Recusar (Reject) buttons stay disabled with a textual reason before inspection (`aria-describedby`). Approval is not successful execution: the text shows the two states separately. Approval failure does not simulate success.

## 6.8 ContextDetail

- **Purpose:** contextual inspection surface, reused on all screens (`DetailSurface` in spec 3).
- **Inputs:** `entity`, `sections`, `origin` (where the selection came from), `onCloseTarget`.
- **Events:** `close`, `navigate`.
- **States:** closed, open, loading, error, empty.
- **Accessibility:** one main selection at a time. Closes with Esc. On close, focus returns to the origin element (predictable return). On a narrow screen it takes the full width and is announced as a region or non-modal dialog.

## 6.9 EmptyState

- **Purpose:** say that there is no data, discreetly.
- **Inputs:** `message`, `reason` (nothing pending, no collection, no capture), `action` (optional).
- **Events:** `action`.
- **States:** single.
- **Accessibility:** clear text. No mandatory illustration. Distinguishes "there is nothing" from "there is no data" (no collection). **VERIFIED** (spec 8: "if there is no data, indicate absence").

## 6.10 ErrorState

- **Purpose:** show a loading or collection failure, keeping the last observation.
- **Inputs:** `message`, `reason`, `lastKnown`, `lastKnownAt`, `retry`.
- **Events:** `retry`.
- **States:** with last data, without last data, service unavailable.
- **Accessibility:** `role="alert"` when it arises from a user action, `role="status"` when in automatic refresh. **VERIFIED** does not confuse an unavailable service with infrastructure turned off (spec 3).

## 6.11 LoadingState

- **Purpose:** indicate loading without shifting the layout.
- **Inputs:** `scope` (region or screen), `label`.
- **Events:** none.
- **States:** loading, slow (above threshold, PROPOSAL 5 s).
- **Accessibility:** `aria-busy` on the region. Static skeleton, no mandatory animation. Keeps the previous data visible on refresh, without stealing focus (spec 4).

## 6.12 GeometryAnchor

- **Purpose:** anchor point of the decorative geometry, linked to a real region.
- **Inputs:** `targetRegionId`, `kind` (point, branch).
- **Events:** none.
- **States:** neutral, linked to the selection.
- **Accessibility:** `aria-hidden`, no focus, no pointer events.

## 6.13 ImageBackdrop

- **Purpose:** background layer with an image chosen by the user, filters and vignette (`EnvironmentLayer`).
- **Inputs:** `src` (optional), `opacity`, `position`, `intensity`, `reset`.
- **Events:** `change`, `reset` (restore default). **VERIFIED** (spec 3).
- **States:** no image (base color only), with image, load error (returns to base color).
- **Accessibility:** decorative, `aria-hidden`. Never intercepts interaction. Changing the background does not change layout or data and does not reduce legibility (acceptance criterion). No automatic remote loading. No secrets in the image (spec 8).

## 6.14 ConfirmationDialog

- **Purpose:** confirm a dangerous action or an explicit replacement.
- **Inputs:** `title`, `consequence`, `scope`, `confirmLabel`, `danger`.
- **Events:** `confirm`, `cancel`.
- **States:** open, processing, error.
- **Accessibility:** modal dialog with trapped focus. Initial focus on the safe button (cancel). Esc cancels. The button label states the action, not "OK". It is never the only approval barrier: inspection comes first. **VERIFIED** (spec 4: additional confirmation for dangerous action).

## 6.15 FocusRing

- **Purpose:** visible keyboard focus indicator, single and consistent.
- **Inputs:** `variant` (default, over image, over core).
- **Events:** none.
- **States:** visible only in keyboard focus (`:focus-visible`).
- **Accessibility:** 2 px outline in `--color-focus` with a 2 px offset. Contrast ratio of 3:1 or more with the adjacent background (`--color-focus` has 9.00:1 on the background). Does not depend on glow. Distinct from the main selection: keyboard focus and selection may be on different items and both are visible.

## 6.16 ProjectPreview

Derived from spec 4 (ProjectFocus). Not in section 9 of the `.md`.

- **Purpose:** display the static capture of the project inside the core.
- **Inputs:** `captureSrc` (optional), `projectName`, `capturedAt`.
- **Events:** none. No internal controls.
- **States:** with capture (crop, desaturation, legibility gradient), without capture (typographic identity or neutral geometry), load error.
- **Accessibility:** decorative image, `alt=""`. The project name is in real text. It is not a live page (spec 4). Shows the capture date when it exists.

## 6.17 NextActionEditor

Derived from spec 4. Composition of `InlineEditor` with an injected project rule.

- **Purpose:** edit the next action of the project in focus.
- **Inputs:** `projectSlug`, `nextAction`, `nextActionAt`.
- **Events:** `save`, `cancel`. **VERIFIED** with the API: `PATCH /api/projects/{slug}` accepts `next_action` and `next_action_at`.
- **States:** inherited from `InlineEditor`. Plus: active project without a next action (neutral, level "unknown" in the API; it is not a failure), with the text "sem próxima ação" (no next action).
- **Accessibility:** same as `InlineEditor`. Explicit label "Próxima ação de {projeto}" (Next action of {project}).

## 6.18 FreshnessIndicator

Derived from spec 3 (SystemHeader) and 4. Not in section 9 of the `.md`.

- **Purpose:** global or region indicator of the age of the last collection and of service availability.
- **Inputs:** `lastCollectedAt`, `serviceAvailable`, `thresholds`.
- **Events:** none (opens `ContextDetail` if it has a target).
- **States:** recent, stale, service unavailable, no collection.
- **Accessibility:** text with age, not only color. State change announced by a `status` region, without repetition.
- **PENDING:** decide whether `FreshnessIndicator` (aggregate) and `FreshnessLabel` (per data item) remain two components or whether one is a variant of the other. See decision 8.
