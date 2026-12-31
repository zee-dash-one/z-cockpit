---
id: cockpit.web.gestao-agentes
title: "Web app: agent management (types, model and effort)"
summary: "Add and manage agents from the Agents screen: types closed in the code, configurable model and effort. Read when touching executors or agent_wrapper."
kind: reference
tags: [web, app, agentes, executores]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: agent management

## Context

Hil adds and manages agents from the **Agentes** (Agents) screen, without asking for a code change for each one.

## Paths considered

| Path | Gain and cost |
|---|---|
| Known types (**chosen by Hil on 2026-12-08**) | Safe: the screen never defines a command. A new program requires code. |
| Free command from the screen | Flexible, but whoever gets into the cockpit runs anything on the server. |
| Identity and access only | Simple, but does not create an agent that runs. |

## How it works

- **Type** stays in the code: OpenCode, Claude, Codex, Gemini, Antigravity, Grok Build, MALICE. It defines the command.
- **Agent** is a registration: name, identifier, type, model (optional), on or off, order.
- Today's seven agents enter the registry on their own, with the same identifiers: history continues.
- On screen: **Adicionar agente** (Add agent; type, name, model) and, on each card, edit, turn off and turn back on.
- Example: "Grok Opus" is the Grok Build type with the model `claude-opus-5-5-high`.
- The registry feeds the dashboard, the **Pedir a um agente** (Ask an agent) window, task assignment and execution.
- Model and effort are configurable in all types that accept them (approved by Hil on 2026-12-08). Empty = as before.

## Model and effort by type

| Type | Model is passed as | Accepted effort |
|---|---|---|
| OpenCode | `-m provedor/modelo#esforço`; single fixed model (first entry only, no fallback) | low, medium, high |
| Grok Build | `-m` | low, medium, high, xhigh |
| MALICE | `-m` | none, minimal, low, medium, high, xhigh, max, ultra |
| Claude | `--model` | low, medium, high, xhigh, max |
| Antigravity | `--model` | low, medium, high, xhigh, max |
| Codex | `-m` | low, medium, high, xhigh (`-c model_reasoning_effort=`) |
| Gemini | `-m` | none |

- In the free OpenCode models (tested on 2026-12-08): DeepSeek accepts low and high; Hy4, only high. The effort goes
  with `-m <modelo>#<esforço>` on the fixed model; there is no fallback to another model.
- OpenCode without a model uses `opencode/hy4-flash-free`. With a model filled in, only the first entry is used;
  calls are serialized with a 12 s minimum interval and retry a `429 free-limit` with bounded backoff.
- Claude, Codex, Gemini and Antigravity without model or effort go through `agent-fallback.sh`. With one of them
  filled in, the program runs directly, with the same quota check, **without switching to another agent**.
- MALICE with no saved level uses effort `low`, `medium` and `high` in junior, standard and senior. The model remains that
  of the Hermes profile, unless the registry sends another. The command takes `--reasoning <esforço>`.
- Known pending item: through the script, `claude` is not in the runner's PATH (exits 127) and the request falls to `agy`.

## Rules

- Only Hil, with a local session, adds or changes.
- Turning off removes it from the lists and refuses execution. There is no delete: history stays.
- A new agent only runs when Hil asks. Routines and automatic permission remain with the current five.
- The model is validated and goes as a separate argument, without a shell.
- A token for writing tasks is still a separate step, in **Acessos** (Access).

## Out of scope

Free command, installing programs from the screen, quota measurement for new agents.

## To publish

One restart of `z-cockpit.service`, with authorization at the time.
