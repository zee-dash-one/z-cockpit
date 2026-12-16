---
id: cockpit.engenharia
title: "Engineering standard for agents"
summary: "How to plan, code, review and deliver per service. Includes installing the standard for each agent and the adoption pilot."
kind: decision
tags: [agentes, engenharia, git, testes, arquitetura]
parent: cockpit.cerebro
status: stable
updated: 2026-12-28
---

# Engineering standard for agents

## Context

This is the common reference for whoever delivers software through the cockpit. It applies to new work and to the code a fix needs to touch.
The [dispatch](prompts-despacho.md) points to this document. Each runner records the same reference in the configuration it actually reads.
See the [workflow](#delivery), the [code design](#architecture) and the [adoption](#adoption). Rollout per agent depends on execution and evidence.

## Delivery

1. Read the request, the decision in force and the project's AGENTS.md. Describe the observable result in one sentence. Identify the responsible service, the path the consumer uses today and the smallest change that delivers that result. Record doubts only when they affect behavior or authorization.
2. For defects, reproduce the error with the smallest possible case. For features, write the first usage example. Make a test fail for the expected reason, implement the minimum to pass and simplify the code. Repeat per behavior. Use the integration test when the risk is in the communication between services.
3. Prepare small PRs per service. Each PR must deliver one verifiable behavior with the matching tests. Keep together the files that behavior needs. Separate independent changes, general formatting and migrations of other services. For shared contracts, deliver the provider's compatible version first, then the consumers, and only then remove the old contract.
4. Choose the branch explicitly, including in worktrees. Use a short kebab-case subject, with `feature/` for a feature, `fix/` or `bug-fix/` for a fix and `update/` for an update. Other types follow the project. The `codex/` prefix is forbidden.
5. Check the diff, permissions, old data, partial failures and repetition of the operation according to the risk. Run the service's tests and validate the normal flow. In the PR description include task, expected effect, how to verify, results, dependencies, risks and rollback when applicable. Record the PR link and the real review state in the cockpit.
6. Where the policy in force requires working directly on main, keep that flow until the project's authorized migration. Use one commit per reviewable change and record the exception. In a PR flow, main receives the work through the authorized merge. Opening the PR, merging and publishing are distinct states. The engineering rule preserves the permissions of each action.

When investigating errors, tracing flows or assessing the impact of a change, consult the repository's graph when available. Start from the known file or symbol and confirm the connections in the sources. For z-cockpit, follow the [Graphify guide](conhecimento/graphify.md).

## Architecture

- **Semantic code and Clean Code.** Use the domain's vocabulary. Prefer `registrarLeituraAtiva` to `processarDados`. Make units, inputs, errors and invariants explicit. Remove duplicated rules and keep one clear reason for each module to change.
- **Clean Architecture.** Presentation translates the input, the use case coordinates the operation, the domain applies the rules and infrastructure handles storage and integrations. Dependencies point to the rules. One function can fill an entire role. Create additional files, layers or interfaces when there is concrete complexity to isolate.
- **Constructor by default.** Unless another pattern is requested, receive each instance's required dependencies in its constructor and validate the initial state. Keep external effects in explicit operations. For stateless transformations, use pure functions. Example in TypeScript: a reading service receives the repository and the clock in the constructor. The function that adds up the active intervals receives only intervals.
- **Deep modules.** Offer few public operations that hide relevant details. If removing an abstraction only eliminates pass-through calls, simplify. If it spreads the same decisions across several consumers, keep the rule centralized. Introduce adapters for real variations. Test through the public contract, errors included, and avoid coupling tests to the order of private methods.
- **In TypeScript.** Validate external data on input, model incompatible states with discriminated unions and take advantage of local inference. Avoid working around type errors with casts.

The choices about branches, PRs and constructors are Hil's conventions. The guidance on interfaces, vocabulary and tests follows [Codebase Design](https://github.com/mattpocock/skills/blob/main/docs/engineering/codebase-design.md) and [Matt Pocock's engineering practices](https://github.com/mattpocock/skills).

## Adoption

1. **Individual installation.** The runner identifies the user, environment and persistent file actually read in the runner's mode. It checks precedence, preserves preferences and inserts the excerpt below exactly once. If the file is shared, first confirm the reach and avoid overwriting another agent. Limit the edit to its own instructions. If permission or persistence is missing, record the blocker. Installations made before the docs moved to English carry the same excerpt in Portuguese: it counts as installed, do not add a second one.

   > For engineering tasks, read cockpit.engenharia before planning. On the server run `python3 /data/git/z-one/z-cockpit/zk show cockpit.engenharia` from /data/git/z-one/z-cockpit. Respect the permissions and the project's AGENTS.md.

2. **Verification.** In a new session through the same execution path, ask for the plan to fix duplicate counting of readings and expose the result in another service. Confirm which runner ran, the reference loaded, the branch, the separation of PRs, the compatibility and a regression test. An answer from a substitute agent validates only the substitute. Record evidence without exposing credentials. To undo, remove only the added excerpt.
3. **Pilot.** Compare each service's previous delivery with a real change of similar size. Record time to review, rework requests, failures after integration and how many services each PR touches. Use the same observation period. If history is missing, record the first measurement as the baseline. The number of lines helps the review and does not define approval.
4. **Expansion.** Present to Hil the validated agents, the main exceptions and the pilot results. Migrate each project's rules in small changes after authorization. Avoid mass refactoring of old code. When enabling another runner, create its installation task and repeat the verification.
