---
id: cockpit.zui
title: "zui: interface framework"
summary: "Index of zui, a generic interface framework (CSS and JS with no build) extracted from the cockpit design system: design, decisions, state and z-orbit. Read it when touching a component or token."
kind: index
tags: [zui, design-system, mapa]
parent: cockpit
status: stable
updated: 2026-12-29
---

# zui: interface framework

## Context

Design approved on 2026-12-02. Source: the Design system page of `web/shell/index.html`.

It turns the cockpit design system into a **generic** framework (any web project that produces HTML and CSS imports it with one line), with one component per use, semantic names (`z-panel__head`), spacing scale, grid and swappable corner shape. The cockpit is the first client. Code in `packages/zui/` ([README](../packages/zui/README.md)).

## Map

| Node | What it contains | When to read it |
| --- | --- | --- |
| [desenho.md](zui/desenho.md) | intent, goals, anti-goals, constraints, approaches | before changing direction |
| [decisoes.md](zui/decisoes.md) | name, BEM, layers, tokens, grid, shapes, families, work order | when creating or renaming a component |
| [estado.md](zui/estado.md) | decisions behind the components and known limitations | before touching a delivered component |
| [zui-orbit.md](zui-orbit.md) | spec of z-orbit, hero of Hoje (Today) | when touching the orbit |

