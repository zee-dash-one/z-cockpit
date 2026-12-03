---
id: cockpit.web.crud
title: "Web app: CRUD and forms"
summary: "Rules for every write in the front end (validation, per-field error, toast, reload) and API gaps without inventing routes. Read when creating a new form or write."
kind: reference
tags: [web, app, crud, formularios]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: CRUD and forms

## Context

Common write rules of the app: validates on the client with the same rules as the API, shows a 422 error per field or in a `z-alert`, notifies by toast and reloads keeping the table state. Code in `lib/forms.js` and `lib/crud.js` (see [libs.md](libs.md)). Read when creating a form, a write dialog or a new write. Endpoints in [endpoints.md](endpoints.md).

## Write rules

- Every write validates on the client (same rules as the API), shows the error per field (422) or in a `z-alert` (403, 409, others), closes the dialog on success, notifies by toast and reloads keeping search, sorting and page.
- Deletion and destructive action go through a `z-dialog` with confirmation (checkbox or typing the name).
- **Agent token**: appears once in a `z-dialog` with a copy button (the "Copiado" (Copied) notice stays inside the dialog); on close, the whole dialog leaves the DOM. It never goes to `localStorage`, a URL or a variable that survives.
- Without a session, any write leads to login with `?next=` (cockpit-api.js).

### API gaps

- Task: no DELETE (`descartada` is used) and no change history; only `origin` and `updated_at`.
- Change record: no editing or deleting.
- PRD: no editing the text or deleting (a new version replaces it); `PATCH` only changes the state.
- Project: no `POST` or `DELETE` (only `PATCH` of `next_action`, `next_action_at`, `stage`, `is_active`). Creating a project from the UI depends on a decision by Hil.
- Event: no editing or deleting; only resolving.
- Database: the item does not return `monitor`; "só metadados" (metadata only) and "vazio: candidato a limpeza" (empty: cleanup candidate) are read from `reason` and from the size.
- Agent: no editing `slug`; grant: does not change scope or project (revoke and create another).
