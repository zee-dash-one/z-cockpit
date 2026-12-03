---
id: cockpit.web.testes
title: "Web app: tests and publishing"
summary: "How to run the front tests (node --test) and publish: Publish front action by commit (publish-front.sh) or publish-web.sh (what it copies and never touches). Read before testing or publishing the app."
kind: runbook
tags: [web, app, testes, publicar]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: tests and publishing

## Context

Two short front end routines: run `node --test` in `web/app` and publish by the approved commit with `deploy/publish-front.sh` (**Publicar front** (Publish front end) action in the report, through a job) or manually with `deploy/publish-web.sh` (idempotent, owner `zcockpit`). Read before testing a change in the app or publishing it. File structure in [casca.md](casca.md) and [libs.md](libs.md).

## Tests

`cd web/app && node --test` (discovers `test/*.test.js`: router, orbit map, formatting, `h` with hostile data, errors, delivery actions).

## Publishing

**From the report (fixed action, `deploy` job):** the server proposes `Publicar front` for commits that touch `web/`, and the `z-cockpit-front` target (allowlist with `revision: true`) points to `deploy/bin/publish-front.sh <commit>`. The action button creates the job, approves with the double confirmation and follows the result. The script uses only `git archive <commit>` (uncommitted files are never published) and extracts the tar with `deploy/lib/extract-tar.py`, because GNU tar fails in the runner with `RestrictSUIDSGID=yes`. It replaces `www/app`, `www/lib`, `www/login`, `www/config` and `www/revisao` (without `test/`, removing files that left the commit), prints `z-cockpit-deploy-commit: <sha>` and does not touch `www/index.html`, `www/zui`, `www/fonts`, `www/zui-docs`, `www/snapshot.json` or restart the API. It requires the script installed in `/opt/z-cockpit/bin/` and the extractor in `/opt/z-cockpit/lib/` (decision by Hil). The folders `www/app`, `www/lib`, `www/login`, `www/config` and `www/revisao` are owned by `zcockpit`: the runner cannot replace a `root:root` tree. If the script runs as root, it gives that ownership back.

**Manual (working tree):** `deploy/publish-web.sh` (idempotent, uses `sudo install`, owner `zcockpit`, 644/775): copies the zui `dist/` to `www/zui/`, `web/app` (without `test/`) to `www/app/`, and `web/lib`, `web/login`, `web/config`, `web/revisao`. The zui dist comes from `ZUI_DIST` or from the first `dist/` with `zui.css` in the known locations (the script shows which one it used). It never touches `www/index.html` or the `.bak` files; it does not delete files that left the source; it does not touch nginx.
