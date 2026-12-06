---
id: cockpit.web.editor-documento
title: "Web app: document editor (z-docedit)"
summary: "Standard for every text-editing screen: bar with title and 3 buttons, editable Markdown and Preview tabs, text on the left, help and fields on the right. Read when creating or changing an edit screen."
kind: reference
tags: [web, app, editor, zui, markdown, conhecimento, tarefas]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: document editor (z-docedit)

## Context

Every text edit in the cockpit uses the same screen: the zui `z-docedit` component (CSS in `zui/src/components/docedit.css`, catalog under **Painéis** (Panels)) and the modules `lib/doc-shell.js`, `lib/doc-editor.js` and `lib/rich-editor.js`. Today it is used by the task editor (`lib/task-editor.js`), the Knowledge screen editor (`lib/kn-edit-ui.js`, create and edit modes) and every generic form (`lib/crud.js`, without tabs or help column). Read when creating a screen that edits text: it must look and behave the same.

## Structure

- **Bar:** title (editable or not) and up to three buttons: **Pedir a um agente** (Ask an agent; to work on this text, never to run the task), **Salvar** (Save) and **Fechar** (Close).
- **Path:** `Tarefas › projeto › nome` or `Conhecimento › projeto › id`, in place of the file.
- **Tabs:** **Markdown** (plain text) and **Prévia** (Preview; rendered and editable). A formatting bar (H1, H2, H3, text, lists, quote, bold, italic, code) acts on the open tab.
- **Two-column body:** the large text on the left; on the right the writing help and the choice fields (task state and priority; validation, reason, sections and guided creation in Knowledge). On a narrow screen the right column moves below the text.
- Closing with unsaved changes asks first (Esc too). Ctrl+S saves. Typed text is never lost on a failure.

## Editable Preview rules

Markdown is the only source of truth. The Preview draws blocks and writes the Markdown back (`lib/rich-md.js`):

- A block nobody touched comes back **byte for byte**: the editor keeps the source text of each block. Checked against the 100+ docs of the repository: none changes just by opening the tab.
- Only what survives draw, write and draw again with the same result can be edited in the Preview: headings, paragraphs, lists and quotes. **Tables, code blocks, images and unusual syntax are displayed and can only be edited in the Markdown tab** (dashed border).
- Line breaks inside a paragraph are kept (tasks written one item per line). Inside a list item, a break becomes a space.
- The document header (front matter) stays out of the Preview and comes back intact.
- Pasted or dragged text enters only as plain text. No `innerHTML`.
- Text over 300 thousand characters or 6000 lines does not open the Preview (use Markdown).
- There is no link button in the Preview (existing links are kept; to create one, use the Markdown tab).

## How to use it on a new screen

```js
const ed = docEditor({ text, onText: (t) => { draft.body = t; } });
docWindow({ title, crumbs, tabs: ed.tabs, onTab: ed.onTab, toolbar: ed.toolbar, footer: ed.meta,
            aside: [/* help and fields */], ask, primary, isDirty, confirmClose });
```

`docShell` builds the same layout inside any element (the Knowledge screen uses it inside the fixed window). For front matter, pass `split` to `docEditor`. Tests: `test/rich-md.test.js`, `test/md-edit-ops.test.js`, `test/task-editor.test.js`, `test/kn-edit-ui.test.js`.
