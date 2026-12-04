---
id: cockpit.design.modularizacao
title: "Component modularization and reuse"
summary: "How the cockpit reuses patterns, not state: principles, ecosystem components, the zvault case, minimum contract and when to extract. Read when creating or extracting a reusable component."
kind: guide
tags: [design, componentes, modularizacao, zvault]
parent: cockpit.design
status: stable
updated: 2026-12-28
---

# Modularization and reuse

## Context

The cockpit is the first consumer of components that serve the rest of the ecosystem. The rule is to **reuse patterns, not state**.

Five principles, the list of ecosystem components (`zvault`, `znotify`, `agentquota`, `sqlitehealth`, `httpcheck`), the `zvault` case, the minimum contract and when to extract. Read when creating a reusable component or deciding whether it leaves the cockpit. Component state is as of the time of writing (`zvault` appears as "to build"): check the vault in [cofre.md](cofre.md).

## Principles

1. **Blast boundary.** A component that holds secrets does not share key, database, process or token with another.
2. **Package before repository.** First a package with a clean interface and tests; it becomes a repository when the second consumer shows up.
3. **Stable contract.** Small API, CLI, tests, fail closed, audit and no secret in logs.
4. **No cross import.** A component does not import cockpit code; the cockpit imports the component.
5. **Extraction without rewrite.** If the package already imports nothing from the host, moving it to another repository is `git mv`.

## Components

| Component | State | Consumers | Extracts to |
| --- | --- | --- | --- |
| `zvault` | to build | cockpit, `z-cron`, agents | `z-vault` |
| `znotify` (notifications) | exists in `opencode-notify-api` | portal, agent, cockpit | `z-notify` |
| `agentquota` (quota + rate limit) | exists in `agent-control.sh` / `rate-limiter.sh` | cron, cockpit | `z-agentquota` |
| `sqlitehealth` (database metrics) | to build | cockpit, any project | embedded in the cockpit at first |
| `httpcheck` | to build | cockpit, uptime | embedded in the cockpit at first |

## The `zvault` case

CUBU's login vault (`core/anima/src/anima/keys`) already proved the pattern: Fernet with the secret outside the database, fail closed, derived token, metadata-only listing, audit without value. `zvault` is born with this design, but:

- scope by **project + environment**, not by user;
- **own** database, key and process;
- the consumer is a **local process** (broker), not a brain IP;
- no limit of 50 items or 512 characters.

What is copied is the design and the guarantee tests. What is not copied is the table, the key and the allowlist.

## Minimum contract of a component

- A Python API (or CLI) with few functions and named errors.
- Tests that prove the security guarantees, not only the happy path.
- State in its own path (`/opt/data/<componente>/`), never in the host's database.
- Configuration by environment variable or systemd credential; never in a versioned file.
- Fail closed: without configuration, refuse instead of operating insecurely.
- Audit of access and of change.

## When to extract

Extract when **two** real consumers need the component, or when the host's deploy becomes coupled to the component's. Before that, a package inside the current repository is cheaper to maintain.

## Next candidates

- `zvault` (first, because security demands isolation from the start).
- `sqlitehealth`: today it is a cockpit rule; if another project wants to measure a database, it becomes a package.
- `httpcheck` with 3-failure hysteresis: serves uptime and cockpit.
- `znotify`: `notifications.db` is already used by more than one service; a single client is missing.
