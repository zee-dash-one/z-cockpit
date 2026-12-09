// DOM for managing docs on the Conhecimento screen: buttons, the editor/workbench (create, edit, move, delete),
// the two-step save (propose, then approve), the change card and the "Mudanças recentes" list.
// Rules: everything from the API goes through h() (text only); the editor text leaves only through the routes of
// .docs/api/conhecimento.md, only after an explicit click and a confirmation; nothing is stored in the browser.
import { h } from "./dom.js";
import { alertBox, button, confirmDialog, meter, withBusy, empty } from "./ui.js";
import { flowState } from "./status-ui.js";
import { agoText } from "./format.js";
import { docShell } from "./doc-shell.js";
import { docEditor } from "./doc-editor.js";
import { docPath, collectTags, tokensText } from "./kn-data.js";
import { docTextContext } from "./agent-ask.js";
import {
  MAX_CONTENT_BYTES, KINDS, TIPS, WRITER_DOC, ACCESS_CMD, byteLength, estimateTokens, budgetFor, normalizeText, stamp,
  composeFile, splitFrontMatter, bodyOf, localCheck, hasError, lineRange, validateReason, slugify, suggestId, childPath, relPath,
  parentOptions, newDocTemplate, parseTagInput, nodeFacts, reparentCandidates, buildOps, validateBody, changeBody, stateBlockers,
  summaryRows, summaryTotals, accessNotice, mapChangeError, normalizeProblems, changeStatus, failureText, shortCommit, waitingExecutor,
  isFinalState, createTracker, levelWord, validPath, REASON_MAX,
} from "./kn-edit.js";

const DEBOUNCE_MS = 600;
const DEFAULT_REASON = "edição pela tela";
const defaultTimers = { set: (fn, ms) => setTimeout(fn, ms), clear: (id) => clearTimeout(id) };
const KIND_LABEL = { guide: "guia", reference: "referência", decision: "decisão", runbook: "runbook", plan: "plano", index: "índice" };
const OP_TITLE = { create: "Novo documento", update: "Editar documento", move: "Mover ou renomear", delete: "Excluir documento" };
let uid = 0;
const nid = (p) => `${p}-${(uid += 1)}`;
const lockAttr = (el) => { el.setAttribute("disabled", ""); };

// ---------------------------------------------------------------- buttons (reader and tree)

/** "Documento legado" (no front matter) cannot be written through the API: the buttons say so. */
const LEGACY_HINT = "Doc legado, sem front matter: o servidor não grava. Converta pelo guia de escrita antes.";

/** Doc outside `.docs/` (extra root declared in `.docs/zk.json`, e.g. `docs/`): the server only writes in `.docs/`. */
const READONLY_HINT = "Documento de raiz extra (fora de .docs/): somente leitura pelo cockpit. Edite no repositório.";

/**
 * Buttons of the node reader: Editar, Mover/renomear, Excluir, Novo documento (filho de…).
 * `access` = docsAccess(...). Disabled with the notice when the session is not the local hil; reading stays intact.
 * actions: { onEdit, onMove, onDelete, onNew }. `isRoot`: no delete or move on the root. `legacy`: doc without id.
 * `readOnly`: doc from an extra root (API `writable: false`): every button off, with the notice.
 */
export function writeBar({ access, actions = {}, isRoot = false, legacy = false, readOnly = false, only = null }) {
  const off = !access.allowed;
  const why = off ? "Exige a sessão local do hil" : "";
  const hint = (legacyText) => (readOnly ? READONLY_HINT : legacy ? legacyText : "");
  const mk = (label, fn, { hide = false, extra = "", key } = {}) => (hide || (only && !only.includes(key)) ? null : button(label, { small: true, disabled: off || !!extra, title: off ? why : extra || undefined, onclick: off || extra ? undefined : fn }));
  const row = h("div", { class: "app-row app-kn-writebar", role: "group", "aria-label": "Gestão deste documento" },
    mk("Editar", actions.onEdit, { key: "edit", extra: hint(LEGACY_HINT) }),
    mk("Mover ou renomear", actions.onMove, { key: "move", hide: isRoot, extra: hint(LEGACY_HINT) }),
    mk("Excluir", actions.onDelete, { key: "delete", hide: isRoot, extra: hint(LEGACY_HINT) }),
    mk("Novo filho deste documento", actions.onNew, { key: "new", extra: hint("Só um nó com id pode ter filhos.") }));
  if (only && only.includes("edit")) return row;
  if (readOnly && !off) return h("div", { class: "z-stack z-gap-1" }, row, h("p", { class: "app-sub", role: "note", "data-slot": "read-only-root" }, `Somente leitura: ${READONLY_HINT}`));
  if (!off) return row;
  const n = accessNotice(access.reason);
  return h("div", { class: "z-stack z-gap-1" }, row, h("p", { class: "app-sub", role: "note", "data-slot": "write-off" }, `Somente leitura: ${n.text.split(" Ler a")[0]}`));
}

/** "Novo documento" in the tree toolbar. */
export function newDocButton({ access, onNew }) {
  const off = !access.allowed;
  return button("Novo documento", { kind: "primary", disabled: off, title: off ? `Exige a sessão local do hil (rode ${ACCESS_CMD})` : "Cria um nó novo, com modelo e validação ao vivo", onclick: off ? undefined : onNew });
}

// ---------------------------------------------------------------- loading a file for the editor

/**
 * Whole file of a doc for editing: the API serves the body without the front matter, so the file is rebuilt from the
 * fields (gestao.md: not byte-exact, an untouched doc may differ in spacing; the base_sha256 is the real file's).
 * -> { path, id, sha256, text, tokens, title }. A legacy doc (no id) throws.
 */
export async function fetchFile(api, project, { id, path }) {
  const resp = await api(docPath({ project, id, path }), { redirectOn401: false });
  if (!resp || !resp.id) throw Object.assign(new Error("Este documento não tem front matter (legado): o servidor não grava. Converta-o antes."), { legacy: true });
  return { path: resp.path, id: resp.id, sha256: resp.sha256, text: composeFile(resp, resp.content || ""), tokens: resp.tokens, title: resp.title };
}

// ---------------------------------------------------------------- summary and the change card

function summaryNode(rows, { reason, step }) {
  const t = summaryTotals(rows);
  return h("div", { class: "z-stack z-gap-2 app-kn-summary", "data-slot": "summary" },
    h("p", null, step === 0 ? "Salvar grava em .docs/ e faz o commit (leva até cerca de 1 minuto). Desfazer depois é um git revert." : step === 1
      ? "Isto registra o pedido no cockpit; nada é gravado antes da aprovação."
      : "Aprovar libera o executor para gravar em .docs/ e fazer o commit. Desfazer depois é um git revert."),
    h("ul", { class: "app-items" }, rows.map((r) => h("li", null,
      h("span", null, `${r.word}${r.auto ? " (automático: o pai dos filhos)" : ""}: `, h("code", null, r.path), r.newPath ? [" → ", h("code", null, r.newPath)] : null),
      h("span", { class: "app-sub" }, r.op === "delete" ? "o arquivo sai" : `${r.bytesAfter ?? "?"} bytes · ${r.tokensBefore === null ? "?" : r.tokensBefore} → ${r.tokensAfter === null ? "?" : r.tokensAfter} tok`)))),
    h("p", { class: "app-sub" }, `${t.files} arquivo${t.files === 1 ? "" : "s"} · tokens ${t.known ? `${t.before} → ${t.after}` : "sem estimativa completa"}${reason ? ` · motivo: ${reason}` : ""}`));
}

/** The card of one change: state in words, what happens next, and (never before `applied` with a commit) the written notice. */
export function changeCard(change, { idle = false, note = null } = {}) {
  const st = changeStatus(change);
  const lines = [];
  if (change.state === "proposed") lines.push("Falta aprovar. Nada foi gravado nos docs.");
  else if (st.waiting) {
    lines.push("Aguardando o executor `z-cockpit-docs-writer`: é ele quem grava em .docs/ e faz o commit. Enquanto não estiver instalado e ligado neste servidor, a mudança fica aprovada e nada é gravado.");
    lines.push(`Para instalar e ligar: ${WRITER_DOC}, seção "Gestão dos docs: executor z-cockpit-docs-writer".`);
    if (idle) lines.push("Parei de consultar sozinho depois de algumas tentativas; use \"Verificar de novo\".");
  } else if (change.state === "approved") lines.push("O executor pegou o job e está gravando.");
  else if (st.written) lines.push(`Gravada no commit ${shortCommit(change.commit) || change.commit}. A tela atualiza sozinha; árvore e busca podem levar até um minuto.`);
  else if (change.state === "applied") lines.push("Está como gravada, mas sem commit no registro: confira com git log antes de confiar.");
  else if (change.state === "failed") lines.push(`Não gravou: ${failureText(change) || "sem detalhe"}. O texto não está nos docs.`);
  else if (change.state === "rejected") lines.push("Rejeitada: o conteúdo foi apagado do pedido e nada foi gravado.");
  else if (change.state === "expired") lines.push("Passou 24 h sem decisão: o pedido expirou, nada foi gravado.");
  return h("div", { class: "z-stack z-gap-2 app-kn-card", "data-slot": "change-card", "data-state": change.state, "aria-live": "polite" },
    h("div", { class: "app-row" }, h("strong", null, `Mudança #${change.id}`), flowState(st.words, st.tone), change.requested_at ? h("span", { class: "app-sub" }, agoText(change.requested_at)) : null),
    change.reason ? h("p", { class: "app-sub app-break" }, `Motivo: ${change.reason}`) : null,
    lines.map((l) => h("p", { class: "app-break" }, l)),
    note ? h("p", { class: "app-sub app-break" }, note) : null,
    (change.warnings || []).length ? h("ul", { class: "app-sub" }, change.warnings.slice(0, 8).map((w) => h("li", { class: "app-break" }, typeof w === "string" ? w : `${w.code || ""} ${w.msg || w.message || ""}`.trim()))) : null);
}

/** POST approve / reject. -> { ok, change } | { ok: false, mapped }. Never called without the caller having confirmed. */
export async function approveChange(api, id) {
  try { return { ok: true, change: await api(`knowledge/changes/${encodeURIComponent(id)}/approve`, { method: "POST", redirectOn401: false }) }; } catch (err) { return { ok: false, mapped: mapChangeError(err) }; }
}
export async function rejectChange(api, id) {
  try { return { ok: true, change: await api(`knowledge/changes/${encodeURIComponent(id)}/reject`, { method: "POST", redirectOn401: false }) }; } catch (err) { return { ok: false, mapped: mapChangeError(err) }; }
}

// ---------------------------------------------------------------- recent changes

/**
 * "Mudanças recentes" (GET knowledge/changes), loaded when opened. A change still `proposed` (e.g. after a reload between
 * the two steps) can be approved or rejected from here. deps: { api, confirm, access, notify, timers }.
 */
export function changesPanel({ project, deps }) {
  const confirm = deps.confirm || confirmDialog;
  const body = h("div", { class: "z-stack z-gap-2", "aria-live": "polite" });
  let loaded = false;
  let seq = 0;
  const det = h("details", { class: "app-kn-changes", "data-slot": "changes" }, h("summary", null, "Mudanças recentes"), body);

  function row(c) {
    const st = changeStatus(c);
    const acts = [];
    if (c.state === "proposed") {
      const off = !deps.access.allowed;
      acts.push(button("Aprovar e gravar", { disabled: off, title: off ? "Exige a sessão local do hil" : undefined, onclick: off ? undefined : () => decide(c, "approve") }));
      acts.push(button("Rejeitar", { disabled: off, onclick: off ? undefined : () => decide(c, "reject") }));
    }
    return h("li", { "data-state": c.state },
      h("div", { class: "app-row" }, h("strong", null, `#${c.id}`), flowState(st.words, st.tone), h("span", { class: "app-sub" }, agoText(c.requested_at)), h("span", { class: "app-grow" }), acts),
      h("span", { class: "app-break" }, c.reason || ""),
      c.commit ? h("span", { class: "app-sub" }, `commit ${shortCommit(c.commit) || c.commit}`) : null,
      c.state === "failed" || c.result_code ? h("span", { class: "app-sub app-break" }, failureText(c)) : null,
      st.waiting ? h("span", { class: "app-sub" }, `Aguardando o executor (veja ${WRITER_DOC}).`) : null);
  }

  async function load() {
    const mine = ++seq;
    body.replaceChildren(h("p", { class: "app-sub", role: "status" }, "Carregando..."));
    try {
      const resp = await deps.api(`knowledge/changes?${new URLSearchParams({ project, limit: "20" })}`, { redirectOn401: false });
      if (mine !== seq) return;
      const list = (resp && (resp.changes || resp.items)) || (Array.isArray(resp) ? resp : []);
      loaded = true;
      body.replaceChildren(h("div", { class: "app-row" }, h("span", { class: "app-sub" }, `${list.length} mudança${list.length === 1 ? "" : "s"}`), h("span", { class: "app-grow" }), button("Atualizar", { onclick: load })),
        list.length ? h("ul", { class: "app-items" }, list.map(row)) : empty("Nenhuma mudança neste projeto ainda."));
    } catch (err) {
      if (mine !== seq) return;
      const m = mapChangeError(err);
      body.replaceChildren(alertBox("fail", "Lista indisponível", m.kind === "auth" || m.kind === "forbidden" ? "Sem permissão para listar as mudanças." : m.text), button("Tentar de novo", { onclick: load }));
    }
  }

  async function decide(c, what) {
    const rows = summaryRows({ ops: c.ops }, {});
    const ok = await confirm(what === "approve"
      ? { title: `Aprovar a mudança #${c.id}`, body: summaryNode(rows, { reason: c.reason, step: 2 }), confirmLabel: "Aprovar e gravar" }
      : { title: `Rejeitar a mudança #${c.id}`, body: "O pedido é rejeitado e o conteúdo é apagado. Nada é gravado.", confirmLabel: "Rejeitar", danger: true });
    if (!ok) return;
    const r = await (what === "approve" ? approveChange : rejectChange)(deps.api, c.id);
    if (r.ok) deps.notify?.("ok", what === "approve" ? "Mudança aprovada" : "Mudança rejeitada", `#${c.id}`);
    if (r.ok && what === "approve") deps.onApproved?.(c);
    else deps.notify?.("fail", "Não foi possível", r.mapped.text);
    load();
  }

  det.addEventListener("toggle", () => { if ((det.open === true || det.hasAttribute?.("open")) && !loaded) load(); });
  return { node: det, load };
}

// ---------------------------------------------------------------- the workbench

/**
 * Opens the editor for one operation. opts:
 *   mode "create" | "update" | "move" | "delete"; project; proj (the tree of the project); index (indexTree of it);
 *   target { id } (update/move/delete) or parentId (create); api(path, opts); confirm(); timers; now(); notify(); onClose();
 *   access (docsAccess).
 * Returns { node, dispose, state } (state is exposed for tests). The node is built once and reused across redraws.
 */
export function openWorkbench(opts) {
  const { mode, project, proj, index } = opts;
  const api = opts.api;
  const confirm = opts.confirm || confirmDialog;
  const timers = opts.timers || defaultTimers;
  const notify = opts.notify || (() => {});
  const ids = new Set(index.byId.keys());
  const st = { op: mode, project, files: [], newPath: "", moveEdit: false, reparentTo: "", hasChildren: false, isRoot: false, confirmId: "", reason: "", change: null };
  const controls = [];
  let locked = false;
  let disposed = false;
  let vseq = 0;
  let vtimer = null;
  let valid = null; // { stamp, resp, error }
  let tracker = null;
  let dirty = false;
  let busy = false;
  const before = {};
  const form = { title: "", id: "", idEdited: false, parent: "", kind: "guide", tags: [], summary: "", path: "", pathEdited: false };

  const reg = (el) => { controls.push(el); if (locked) lockAttr(el); return el; };
  const slot = (name, cls = "z-stack z-gap-2") => h("div", { class: cls, "data-slot": name });
  const noticeSlot = slot("notice");
  const errorSlot = slot("errors");
  const conflictSlot = slot("conflict");
  const filesSlot = slot("files", "z-stack z-gap-3");
  const extrasSlot = slot("extras", "z-stack z-gap-3");
  const problemsSlot = slot("problems");
  const cardSlot = slot("card");
  const reasonErr = h("span", { class: "z-field__error", id: nid("kn-re"), hidden: true });
  // create and update edit a text: they use the shared document editor (same screen as the task editor); move and delete keep the form
  const docMode = mode === "create" || mode === "update";
  let shell = null;
  const root = h("section", { class: docMode ? "z-docedit app-kn-doc" : "app-kn-edit z-stack z-gap-3", "aria-label": OP_TITLE[mode], "data-mode": mode });

  const lock = (notice) => {
    locked = true;
    for (const c of controls) lockAttr(c);
    noticeSlot.replaceChildren(alertBox("warn", notice.title, notice.text));
    paintActions();
  };
  if (!opts.access.allowed) {
    // opened by mistake or the session changed meanwhile: the form is born off
    locked = true;
    noticeSlot.replaceChildren(alertBox("warn", accessNotice(opts.access.reason).title, accessNotice(opts.access.reason).text));
  }

  // ---- state helpers
  const primary = () => st.files[0];
  const ops = () => buildOps(st);
  const textFiles = () => st.files.filter((f, i) => (i > 0 ? f.text !== f.loaded : (st.op === "create" || st.op === "update" || (st.op === "move" && st.moveEdit))));
  const localProblems = () => textFiles().flatMap((f) => localCheck(f.text, { isRoot: f.path === ".docs/INDEX.md", ids }).map((p) => ({ ...p, path: f.path })));
  const currentStamp = () => stamp(JSON.stringify(ops()));

  function canPropose() {
    if (locked || busy || st.change || disposed) return false;
    if (stateBlockers(st).length || hasError(localProblems())) return false;
    if (st.reason.trim() && validateReason(st.reason)) return false;
    return !!(valid && valid.stamp === currentStamp() && valid.resp && valid.resp.ok === true && !(valid.resp.errors || []).length);
  }

  // ---- validate live (debounced, stale answers dropped)
  function scheduleValidate() {
    if (disposed) return;
    if (vtimer !== null) timers.clear(vtimer);
    vseq += 1;
    valid = null;
    paintProblems();
    paintActions();
    vtimer = timers.set(runValidate, DEBOUNCE_MS);
  }
  async function runValidate() {
    vtimer = null;
    if (disposed || locked) return;
    const list = ops();
    if (!list.length || stateBlockers(st).some((m) => /^(O (caminho|novo caminho)|O nó tem filhos)/.test(m)) || hasError(localProblems())) { paintProblems(); paintActions(); return; }
    const mine = ++vseq;
    const stampNow = currentStamp();
    try {
      const resp = await api("knowledge/validate", { method: "POST", body: validateBody({ project, ops: list }), redirectOn401: false });
      if (mine !== vseq || disposed) return;
      valid = { stamp: stampNow, resp, error: null };
    } catch (err) {
      if (mine !== vseq || disposed) return;
      const m = mapChangeError(err);
      valid = { stamp: stampNow, resp: null, error: m };
      if (m.kind === "auth" || m.kind === "forbidden") lock(accessNotice(m.kind === "auth" ? "sem-sessao" : "nao-dono"));
    }
    paintProblems();
    paintActions();
  }

  // ---- problems list
  function goTo(path, line) {
    const f = st.files.find((x) => x.path === path) || primary();
    const ta = f && f.ta;
    if (!ta) return;
    if (shell && f === primary()) shell.selectTab("md");
    const r = lineRange(ta.value, line);
    if (ta.focus) ta.focus();
    if (ta.setSelectionRange) ta.setSelectionRange(r.start, r.end);
  }
  function paintProblems() {
    const local = localProblems();
    const server = valid && valid.resp ? [...normalizeProblems(valid.resp.errors), ...normalizeProblems(valid.resp.warnings).map((p) => ({ ...p, level: "aviso" }))] : [];
    const list = [...local, ...(hasError(local) ? [] : server)];
    const items = list.map((p) => {
      const path = p.path || (primary() && primary().path) || "";
      const known = st.files.some((f) => f.path === path);
      const where = `${path}${p.line ? `:${p.line}` : ""}`;
      const jump = known && p.line ? button(where, { onclick: () => goTo(path, p.line), title: "Mover o cursor para a linha" }) : h("code", null, where);
      const other = !known && path && validPath(path) && p.level !== "aviso" && (p.code || "").startsWith("link.") ? button("Editar este arquivo nesta mudança", { disabled: locked, onclick: () => addExtra(path) }) : null;
      return h("li", { "data-level": levelWord(p.level), class: "app-kn-problem" },
        h("div", { class: "app-row" }, flowState(levelWord(p.level), levelWord(p.level) === "erro" ? "fail" : "warn"), h("code", null, p.code || "-"), jump, other), h("span", { class: "app-break" }, p.msg));
    });
    let head;
    if (valid && valid.error) head = alertBox("warn", "Validação do servidor indisponível", valid.error.text);
    else if (!ops().length) head = h("p", { class: "app-sub" }, "Sem mudança ainda: a validação começa quando o texto mudar.");
    else if (!valid && !hasError(local)) head = h("p", { class: "app-sub", role: "status" }, "Validando...");
    else head = h("p", { class: "app-sub", role: "status" }, `${list.filter((p) => levelWord(p.level) === "erro").length} erro(s), ${list.filter((p) => levelWord(p.level) === "aviso").length} aviso(s)${valid && valid.resp && valid.resp.ok && !hasError(local) ? " · o servidor aceitou este texto" : ""}`);
    problemsSlot.replaceChildren(...[head, items.length ? h("ul", { class: "app-items", "data-slot": "problem-list" }, items) : null].filter(Boolean)); // null would be drawn as the word "null"
  }

  // ---- files and meters
  function meterFor(f, withBudget) {
    const bytes = byteLength(f.text);
    const kind = (splitFrontMatter(normalizeText(f.text)).fm || {}).kind;
    const budget = withBudget ? Math.min(budgetFor(kind), MAX_CONTENT_BYTES) : MAX_CONTENT_BYTES;
    const label = kind ? `orçamento ${kind === "index" ? "do índice" : "do nó"}` : "limite do arquivo";
    return meter({ label: `Tamanho de ${f.path}`, pct: (bytes / budget) * 100, state: bytes > budget ? "fail" : "ok", text: `${bytes} de ${budget} bytes · ~${tokensText(estimateTokens(bytes))} · ${label}` });
  }
  /** The main text of create/update: the shared editor; the size meter goes under it. */
  function mountEditor(f) {
    const ed = docEditor({ text: f.text, label: `Texto de ${f.path || "novo documento"} em markdown`, placeholder: "Escreva o documento", onText: (t) => { f.text = t; dirty = true; f.paintMeter(); scheduleValidate(); paintSections(); } });
    f.ed = ed; f.ta = ed.textarea;
    f.meterBox = h("div", { "data-slot": "meter" });
    f.paintMeter = () => f.meterBox.replaceChildren(meterFor(f, true));
    ed.meta.replaceChildren(f.meterBox, h("span", null, "Ctrl+S salva"));
    f.paintMeter();
    reg({ setAttribute: () => ed.setReadonly(true), removeAttribute: () => ed.setReadonly(false) });
    return ed;
  }
  /** Puts f.text on screen (after a conflict reload or a regenerated template). */
  function pushText(f) {
    if (f.ed) f.ed.setText(f.text); else if (f.ta) f.ta.value = f.text;
    f.paintMeter?.();
  }
  function fileBlock(f, i) {
    const id = nid("kn-ta");
    const ta = reg(h("textarea", { id, class: "z-textarea app-kn-ta", rows: i === 0 ? 24 : 12, spellcheck: "false", autocomplete: "off", "aria-label": `Texto de ${f.path}` }));
    ta.value = f.text;
    f.ta = ta;
    const meterBox = h("div", { "data-slot": "meter" });
    f.meterBox = meterBox;
    const paintMeter = () => meterBox.replaceChildren(meterFor(f, true));
    f.paintMeter = paintMeter;
    ta.addEventListener("input", () => {
      f.text = ta.value;
      if (i === 0) dirty = true;
      paintMeter(); scheduleValidate(); paintSections();
    });
    paintMeter();
    const head = h("div", { class: "app-row" }, h("label", { class: "z-field__label", for: id }, i === 0 ? `Arquivo ${f.path}` : `Também nesta mudança: ${f.path}`),
      h("span", { class: "app-grow" }),
      i > 0 ? reg(button("Tirar da mudança", { onclick: () => { st.files.splice(st.files.indexOf(f), 1); paintFiles(); scheduleValidate(); } })) : null);
    return h("div", { class: "z-field app-kn-file", "data-path": f.path }, head, ta, meterBox,
      i > 0 ? h("p", { class: "app-sub" }, "Arquivo que linka o documento: ajuste os links aqui, na mesma mudança.") : null);
  }
  /** The "## " headings of the main file, to jump to them while editing. */
  const sectionsNav = h("nav", { class: "app-kn-sections", "aria-label": "Seções do texto" });
  function paintSections() {
    const f = primary();
    const lines = f ? String(f.text || "").split("\n") : [];
    const found = [];
    let fence = false;
    lines.forEach((l, i) => {
      if (/^```/.test(l)) fence = !fence;
      else if (!fence && /^## /.test(l)) found.push({ title: l.slice(3).trim(), line: i + 1 });
    });
    sectionsNav.replaceChildren(...found.map((s) => {
      const b = h("button", { type: "button", class: "app-kn-tag" }, s.title);
      b.addEventListener("click", () => goTo(f.path, s.line));
      return b;
    }));
  }
  function paintFiles() {
    paintSections();
    const showMain = !docMode && (st.op === "move" && st.moveEdit);
    filesSlot.replaceChildren(...(showMain && primary() ? [fileBlock(primary(), 0)] : []));
    extrasSlot.replaceChildren(...st.files.slice(1).map((f, k) => fileBlock(f, k + 1)));
  }

  async function addExtra(path) {
    if (st.files.some((f) => f.path === path)) return;
    try {
      const f = await fetchFile(api, project, { path });
      st.files.push({ role: "extra", path: f.path, id: f.id, baseSha: f.sha256, loaded: f.text, text: f.text, mine: null });
      before[f.path] = f.tokens;
      paintFiles(); scheduleValidate();
    } catch (err) { errorSlot.replaceChildren(alertBox("fail", "Não abriu o arquivo", err.legacy ? err.message : mapChangeError(err).text)); }
  }
  async function linkInParent() {
    const parent = index.byId.get(form.parent);
    if (!parent) return;
    try {
      let f = st.files.find((x) => x.path === parent.path);
      if (!f) {
        const got = await fetchFile(api, project, { id: parent.id });
        f = { role: "extra", path: got.path, id: got.id, baseSha: got.sha256, loaded: got.text, text: got.text, mine: null };
        before[got.path] = got.tokens;
        st.files.push(f);
      }
      const rel = relPath(f.path, primary().path);
      f.text = `${f.text.replace(/\n*$/, "\n")}- [${form.title || form.id}](${rel}): ${form.summary || "quando ler"}\n`;
      paintFiles(); scheduleValidate();
    } catch (err) { errorSlot.replaceChildren(alertBox("fail", "Não abriu o pai", err.legacy ? err.message : mapChangeError(err).text)); }
  }

  // ---- create assistant
  function syncForm() {
    if (!form.idEdited) form.id = suggestId(form.parent, slugify(form.title));
    const parent = index.byId.get(form.parent);
    if (!form.pathEdited) form.path = childPath(parent && parent.path, slugify(form.title));
    for (const [el, v] of [[inputs.id, form.id], [inputs.path, form.path]]) el.value = v;
    primary().path = form.path;
    if (!dirty) { primary().text = newDocTemplate({ id: form.id, title: form.title, summary: form.summary, kind: form.kind, tags: form.tags, parent: form.parent }); pushText(primary()); }
    scheduleValidate();
  }
  const inputs = {};
  function createPanel() {
    const field = (label, el, hint) => h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: el.getAttribute("id") }, label), el.tagName === "SELECT" ? h("span", { class: "z-input z-select" }, el) : h("span", { class: "z-input" }, el), hint ? h("span", { class: "z-field__hint" }, hint) : null);
    const text = (key, label, hint, attrs = {}) => {
      const el = reg(h("input", { id: nid(`kn-f-${key}`), type: "text", autocomplete: "off", ...attrs }));
      el.value = form[key]; inputs[key] = el;
      el.addEventListener("input", () => { form[key] = el.value; if (key === "id") form.idEdited = true; if (key === "path") form.pathEdited = true; syncForm(); });
      return field(label, el, hint);
    };
    const parentSel = reg(h("select", { id: nid("kn-f-parent") }, parentOptions(proj).map((o) => h("option", { value: o.id }, `${"— ".repeat(o.depth)}${o.title} (${o.id})`))));
    parentSel.value = form.parent; inputs.parent = parentSel;
    parentSel.addEventListener("change", () => { form.parent = parentSel.value; syncForm(); });
    const kindSel = reg(h("select", { id: nid("kn-f-kind") }, KINDS.map((k) => h("option", { value: k }, KIND_LABEL[k]))));
    kindSel.value = form.kind; inputs.kind = kindSel;
    kindSel.addEventListener("change", () => { form.kind = kindSel.value; syncForm(); });
    const tagsInput = reg(h("input", { id: nid("kn-f-tags"), type: "text", autocomplete: "off", placeholder: "api, cofre" }));
    tagsInput.value = form.tags.join(", "); inputs.tags = tagsInput;
    tagsInput.addEventListener("input", () => { form.tags = parseTagInput(tagsInput.value); syncForm(); });
    const sugg = collectTags(proj).slice(0, 12).map(({ tag, count }) => reg(h("button", { type: "button", class: "app-kn-tag", title: `${count} nós` , onclick: () => { form.tags = parseTagInput([...form.tags, tag].join(",")); tagsInput.value = form.tags.join(", "); syncForm(); } }, `#${tag}`)));
    const redo = reg(button("Refazer o modelo a partir dos campos", { onclick: async () => {
      if (dirty && !(await confirm({ title: "Refazer o modelo", body: "O texto que você escreveu no editor será substituído pelo modelo dos campos. Copie antes o que quiser guardar.", confirmLabel: "Refazer", danger: true }))) return;
      dirty = false; syncForm();
    } }));
    const link = reg(button("Linkar no pai (abre o pai nesta mudança)", { onclick: linkInParent, title: "O pai precisa linkar o filho para a árvore ficar navegável" }));
    return h("div", { class: "z-stack z-gap-2 app-kn-assist", "data-slot": "assistant" },
      h("h3", { class: "app-kn-h" }, "Criação guiada"),
      text("title", "Título", "O id e o caminho sugeridos saem dele; você pode trocar."),
      field("Pai (onde o nó entra na árvore)", parentSel),
      text("id", "Id", "<pai>.<assunto>: minúsculas, dígitos, `.` e `-`."),
      field("Tipo (kind)", kindSel),
      field("Tags (até 8)", tagsInput, "Minúsculas sem acento. Reaproveite as que já existem:"),
      sugg.length ? h("div", { class: "app-kn-tags", role: "group", "aria-label": "Tags já usadas" }, sugg) : null,
      text("summary", "Resumo (summary)", "O que é e quando ler, até 200 caracteres.", { maxlength: "200" }),
      text("path", "Caminho do arquivo", ".docs/…/nome.md, até 4 pastas."),
      h("div", { class: "app-actions" }, redo, link),
      h("p", { class: "app-sub" }, "O modelo nasce como rascunho (`status: draft`) e com a data de hoje. Mexeu no texto do editor? Os campos deixam de reescrevê-lo."));
  }

  // ---- move and delete panels
  function movePanel() {
    const f = primary();
    const pathIn = reg(h("input", { id: nid("kn-mv"), type: "text", autocomplete: "off" }));
    pathIn.value = st.newPath;
    pathIn.addEventListener("input", () => { st.newPath = pathIn.value.trim(); scheduleValidate(); paintActions(); });
    const editBox = reg(h("input", { id: nid("kn-mvc"), type: "checkbox" }));
    editBox.addEventListener("change", () => { st.moveEdit = !!editBox.checked; paintFiles(); scheduleValidate(); });
    return h("div", { class: "z-stack z-gap-2", "data-slot": "move" },
      h("p", null, "O id é mantido; só o arquivo muda de lugar (e de nome). Esta pasta guarda a árvore: o pai continua sendo o que o front matter diz."),
      alertBox("warn", "Links que apontam para o arquivo antigo quebram", "Quem linka o caminho antigo precisa ser corrigido na mesma mudança. Se o servidor apontar algum, aparece na lista abaixo com o botão para abrir esse arquivo aqui. Links relativos de dentro do arquivo também mudam de base ao trocar de pasta."),
      h("p", { class: "app-sub" }, "Caminho atual: ", h("code", null, f.path)),
      h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: pathIn.getAttribute("id") }, "Novo caminho"), h("span", { class: "z-input" }, pathIn), h("span", { class: "z-field__hint" }, ".docs/…/nome.md, até 4 pastas, sem começar por . ou _")),
      h("label", { class: "z-check", for: editBox.getAttribute("id") }, editBox, h("span", null, "Alterar também o texto ao mover (por exemplo, links relativos de dentro do arquivo)")));
  }
  function deletePanel() {
    const f = primary();
    const facts = nodeFacts(index, f.id);
    const cands = reparentCandidates(proj, index, f.id);
    const sel = reg(h("select", { id: nid("kn-rp") }, [h("option", { value: "" }, "Escolha o novo pai dos filhos..."), ...cands.map((o) => h("option", { value: o.id }, `${"— ".repeat(o.depth)}${o.title} (${o.id})`))]));
    sel.addEventListener("change", () => { st.reparentTo = sel.value; scheduleValidate(); paintActions(); });
    const typed = reg(h("input", { id: nid("kn-dc"), type: "text", autocomplete: "off", spellcheck: "false" }));
    typed.addEventListener("input", () => { st.confirmId = typed.value; paintActions(); });
    return h("div", { class: "z-stack z-gap-2", "data-slot": "delete" },
      alertBox("warn", `Excluir ${f.id}`, "O arquivo sai dos docs no commit do executor. Desfazer depois é um git revert. O pai que linka este nó precisa ser alterado na mesma mudança (a lista abaixo avisa)."),
      st.hasChildren ? h("div", { class: "z-stack z-gap-2", "data-slot": "reparent" },
        h("p", null, `Este nó tem ${facts.children.length} filho${facts.children.length === 1 ? "" : "s"}: ${facts.children.slice(0, 8).map((c) => c.title || c.id).join(", ")}. Escolha para onde eles vão (a linha parent: de cada um é reescrita), ou cancele.`),
        h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: sel.getAttribute("id") }, "Novo pai dos filhos"), h("span", { class: "z-input z-select" }, sel))) : null,
      h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: typed.getAttribute("id") }, `Digite ${f.id} para confirmar`), h("span", { class: "z-input" }, typed)));
  }

  // ---- actions (propose, approve, close)
  const reasonIn = reg(h("input", { id: nid("kn-reason"), type: "text", maxlength: String(REASON_MAX), autocomplete: "off", placeholder: "por que esta mudança (uma linha, 3 a 200 caracteres)", "aria-describedby": reasonErr.getAttribute("id") }));
  reasonIn.addEventListener("input", () => { st.reason = reasonIn.value; reasonErr.hidden = true; paintActions(); });
  const proposeBtn = reg(button("Salvar", { kind: "primary", onclick: () => propose() }));
  const closeBtn = button("Fechar", { onclick: () => askClose() });
  const hintSlot = h("p", { class: "app-sub", "data-slot": "why-off", role: "status" });
  function paintActions() {
    const can = canPropose();
    if (can) proposeBtn.removeAttribute("disabled"); else proposeBtn.setAttribute("disabled", "");
    if (locked) { hintSlot.textContent = ""; return; }
    const why = st.change ? "A mudança já foi proposta: siga pelo cartão abaixo."
      : stateBlockers(st)[0] || (hasError(localProblems()) ? "Há erro no texto: corrija os itens vermelhos." : st.reason.trim() && validateReason(st.reason) ? validateReason(st.reason)
        : !valid ? "Esperando a validação do servidor..." : valid.error ? "A validação do servidor não respondeu." : !(valid.resp && valid.resp.ok) ? "O servidor ainda aponta erro: corrija a lista acima." : "");
    hintSlot.textContent = can ? "" : why;
  }

  function showError(m) {
    const items = m.problems.map((p) => h("li", { class: "app-break" }, `${p.field ? `${p.field}: ` : ""}${p.code ? `${p.code} · ` : ""}${p.path ? `${p.path}${p.line ? `:${p.line}` : ""} · ` : ""}${p.msg}`));
    errorSlot.replaceChildren(...[alertBox("fail", "Não foi possível", m.text), items.length ? h("ul", { class: "app-sub", "data-slot": "error-list" }, items) : null].filter(Boolean));
    if (m.fields && m.fields.reason) { reasonErr.textContent = m.fields.reason; reasonErr.hidden = false; }
  }
  async function handle(m) {
    if (m.kind === "auth") { lock(accessNotice("sem-sessao")); return; }
    if (m.kind === "forbidden") { lock({ title: "O servidor recusou a gravação", text: `${m.text} Se o cockpit estiver em modo stub ou sem sessão, rode \`${ACCESS_CMD}\` no terminal, entre como hil e tente de novo.` }); return; }
    if (m.kind === "conflict") { await reloadAfterConflict(m); return; }
    showError(m);
  }

  async function reloadAfterConflict(m) {
    errorSlot.replaceChildren(alertBox("warn", "O arquivo mudou", "Outra mudança alterou o arquivo depois que você abriu. Recarreguei a versão nova; o seu texto continua preservado abaixo para comparar ou copiar."));
    const kept = [];
    for (const f of st.files) {
      if (st.op === "create" && f === primary()) continue;
      try {
        const got = await fetchFile(api, project, { id: f.id });
        if (f.text !== f.loaded && f.text !== got.text) { f.mine = f.text; kept.push(f); }
        f.baseSha = got.sha256; f.loaded = got.text; f.text = got.text; before[got.path] = got.tokens;
        pushText(f);
      } catch (err) { kept.push({ path: f.path, gone: true, text: "" }); }
    }
    paintFiles();
    conflictSlot.replaceChildren(...kept.map((f) => {
      const mine = reg(h("textarea", { class: "z-textarea app-kn-ta", rows: 10, readonly: true, spellcheck: "false", "aria-label": `Seu texto de ${f.path} (preservado)` }));
      mine.value = f.mine || "";
      const useIt = f.gone ? null : reg(button("Usar o meu texto sobre a versão nova", { onclick: () => { f.text = f.mine; pushText(f); scheduleValidate(); } }));
      const copy = f.gone ? null : button("Copiar o meu texto", { onclick: () => { try { navigator.clipboard.writeText(f.mine); notify("ok", "Copiado", "O seu texto está na área de transferência."); } catch (_) { mine.focus?.(); mine.select?.(); } } });
      return h("div", { class: "z-stack z-gap-2", "data-slot": "mine" }, h("strong", null, f.gone ? `${f.path} não existe mais` : `Seu texto de ${f.path} (preservado)`), f.gone ? null : mine, h("div", { class: "app-actions" }, useIt, copy));
    }));
    scheduleValidate();
  }

  async function propose() {
    if (!canPropose()) return;
    const rows = summaryRows(valid.resp, before);
    const reason = st.reason.trim() || DEFAULT_REASON;
    const ok = await confirm({ title: "Salvar a mudança", body: summaryNode(rows, { reason: st.reason.trim(), step: 0 }), confirmLabel: "Salvar" });
    if (!ok || disposed || locked) return;
    busy = true;
    errorSlot.replaceChildren();
    await withBusy(proposeBtn, async () => {
      try {
        const change = await api("knowledge/changes", { method: "POST", body: changeBody({ project, reason, ops: ops() }), redirectOn401: false });
        st.change = change;
        showChange(change, { rows });
        await approve(change, { confirmed: true }); // one click for the user; the server still sees request + approval
        busy = false;
      } catch (err) { busy = false; await handle(mapChangeError(err)); }
    });
    paintActions();
  }

  let lastRows = [];
  function showChange(change, { idle = false, rows = null, note = null } = {}) {
    if (rows) lastRows = rows;
    st.change = change;
    const kids = [changeCard(change, { idle, note })];
    const acts = [];
    if (change.state === "proposed") {
      acts.push(reg(button("Aprovar e gravar", { kind: "primary", small: false, disabled: locked, onclick: () => approve(change) })));
      acts.push(reg(button("Rejeitar", { disabled: locked, onclick: () => reject(change) })));
    } else if (!isFinalState(change.state)) acts.push(button("Verificar de novo", { onclick: () => { tracker && tracker.again(); } }));
    if (isFinalState(change.state)) acts.push(button("Concluir", { kind: "primary", onclick: () => close() }));
    kids.push(h("div", { class: "app-actions" }, acts));
    cardSlot.replaceChildren(...kids);
    freezeEditor();
  }
  /** After a rejected proposal or a conflict at approval: the editor is editable again and a new proposal can be made. */
  function unfreeze() {
    if (disposed) return;
    st.change = null;
    if (tracker) tracker.stop();
    if (!locked) {
      for (const f of st.files) if (f.ed) f.ed.setReadonly(false); else if (f.ta) f.ta.removeAttribute("disabled");
      reasonIn.removeAttribute("disabled");
    }
    scheduleValidate();
    paintActions();
  }
  function freezeEditor() {
    for (const f of st.files) if (f.ed) f.ed.setReadonly(true); else if (f.ta) lockAttr(f.ta);
    for (const el of [reasonIn, proposeBtn]) lockAttr(el);
  }

  function track(change) {
    if (tracker) tracker.stop();
    tracker = createTracker({
      get: api, id: change.id, timers,
      onChange: (c, meta) => { if (!disposed) showChange(c, { idle: meta.idle }); },
      onError: () => {},
    });
    tracker.start();
  }

  async function approve(change, { confirmed = false } = {}) {
    const rows = lastRows.length ? lastRows : summaryRows({ ops: change.ops }, before);
    const ok = confirmed || await confirm({ title: `Aprovar a mudança #${change.id}`, body: summaryNode(rows, { reason: change.reason, step: 2 }), confirmLabel: "Aprovar e gravar" });
    if (!ok || disposed || locked) return;
    const r = await approveChange(api, change.id);
    if (disposed) return;
    if (r.ok) {
      notify("ok", "Mudança aprovada", `#${change.id}: a tela atualiza sozinha quando for gravada.`);
      opts.onApproved?.(change);
      showChange(r.change && r.change.state ? r.change : { ...change, state: "approved", job: { state: "approved" } });
      track(change);
      return;
    }
    const m = r.mapped;
    if (m.kind === "auth" || m.kind === "forbidden") { await handle(m); return; }
    if (m.kind === "conflict") { showChange(change, { note: "O arquivo mudou antes de aprovar. Rejeite esta proposta (para ela não ficar aberta) e proponha de novo com a versão nova: o editor está liberado." }); await handle(m); unfreeze(); return; }
    showError(m);
  }
  async function reject(change) {
    const ok = await confirm({ title: `Rejeitar a mudança #${change.id}`, body: "O pedido é rejeitado e o conteúdo é apagado. Nada é gravado.", confirmLabel: "Rejeitar", danger: true });
    if (!ok || disposed) return;
    const r = await rejectChange(api, change.id);
    if (r.ok) { notify("ok", "Mudança rejeitada", `#${change.id}`); showChange(r.change && r.change.state ? r.change : { ...change, state: "rejected" }); unfreeze(); } else await handle(r.mapped);
  }

  /** Text typed and not yet sent. */
  function unsaved() {
    return !disposed && !st.change && (dirty || st.files.some((f, i) => (mode !== "create" || i > 0) && f.text !== f.loaded));
  }
  async function askClose() {
    if (unsaved() && !(await confirm({ title: "Fechar sem salvar?", body: "O que você digitou será perdido.", confirmLabel: "Descartar", danger: true }))) return;
    if (!disposed) close();
  }
  function close() {
    dispose();
    if (opts.onClose) opts.onClose();
  }
  function dispose() {
    disposed = true;
    vseq += 1;
    if (vtimer !== null) { timers.clear(vtimer); vtimer = null; }
    if (tracker) tracker.stop();
  }

  // ---- layout
  const tipNodes = () => [h("h3", { class: "z-docedit__aside-title" }, "Como escrever um bom nó"), TIPS.map(([t, d]) => h("p", null, h("strong", null, `${t}: `), d)),
    h("p", null, "Guia completo em conhecimento/escrita.md. Segredos nunca entram em doc.")];
  const askBtn = reg(button("Pedir a um agente", { onclick: () => askText() }));
  /** The agent edits THIS document's text (as a proposal task), it does not run anything. */
  function askText() {
    const f = primary();
    if (!opts.askAgent || !f || !f.id) return;
    const node = index.byId.get(f.id) || {};
    opts.askAgent(docTextContext({ project, meta: { id: f.id, title: node.title || f.id, path: f.path }, href: typeof location !== "undefined" ? location.hash : null }));
  }

  async function init() {
    root.replaceChildren(h("p", { class: "app-sub", role: "status" }, "Carregando o arquivo..."));
    try {
      if (mode === "create") {
        form.parent = (index.byId.has(opts.parentId) ? opts.parentId : (proj && proj.root && proj.root.id)) || "";
        if (!form.parent) throw new Error("O projeto não tem raiz (.docs/INDEX.md): crie a raiz pelo terminal primeiro.");
        const text = newDocTemplate({ id: "", title: "", summary: "", kind: form.kind, tags: [], parent: form.parent });
        st.files = [{ role: "primary", path: "", id: null, baseSha: null, loaded: "", text, mine: null }];
        st.isRoot = false;
      } else {
        const id = opts.target && opts.target.id;
        const facts = nodeFacts(index, id);
        if ((mode === "delete" || mode === "move") && facts.isRoot) throw new Error("A raiz da documentação nunca é movida nem apagada.");
        const f = await fetchFile(api, project, { id });
        if (disposed) return;
        st.files = [{ role: "primary", path: f.path, id: f.id, baseSha: f.sha256, loaded: f.text, text: f.text, mine: null }];
        before[f.path] = f.tokens;
        st.isRoot = facts.isRoot;
        st.hasChildren = facts.children.length > 0 || (facts.node && facts.node.children_count > 0);
        st.newPath = f.path;
      }
    } catch (err) {
      root.replaceChildren(alertBox("fail", "Não abriu o editor", err.legacy || err.message ? (err.legacy ? err.message : mapChangeError(err).text) : "falha"), h("div", { class: "app-actions" }, closeBtn));
      return;
    }
    const title = mode === "create" ? OP_TITLE.create : `${OP_TITLE[mode]}: ${primary().id}`;
    const reasonField = h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: reasonIn.getAttribute("id") }, "Motivo da mudança (opcional)"), h("span", { class: "z-input" }, reasonIn), reasonErr);
    paintFiles();
    const notes = [
      h("p", { "data-slot": "agents-note" }, "Agentes não gravam docs: só sugerem, abrindo uma tarefa `proposta` com o caminho, o motivo e o texto. Quem propõe e aprova aqui é o hil, com sessão local."),
      h("p", null, "Nada é gravado até o executor rodar; o texto do editor só sai por estas rotas e não fica guardado no navegador.")];
    if (docMode) {
      const ed = mountEditor(primary());
      const canAsk = !!opts.askAgent && mode === "update" && opts.access.allowed;
      askBtn.disabled = !canAsk;
      askBtn.title = mode === "create" ? "Disponível depois de salvar o documento" : !opts.access.allowed ? "Exige a sessão local do hil" : "Pede a um agente para melhorar, resumir ou trocar o texto deste documento (a versão salva); ele não executa tarefas";
      shell = docShell({
        host: root, closeNode: closeBtn, title, crumbs: [{ label: "Conhecimento" }, { label: project }, { label: mode === "create" ? "Novo documento" : primary().id }],
        ask: { node: askBtn }, primary: { node: proposeBtn }, tabs: ed.tabs, onTab: ed.onTab, toolbar: ed.toolbar,
        notice: h("div", { class: "z-docedit__notice" }, noticeSlot, errorSlot, cardSlot),
        footer: [ed.meta, conflictSlot, extrasSlot],
        aside: [h("h3", { class: "z-docedit__aside-title" }, "Validação"), problemsSlot, hintSlot, reasonField,
          mode === "create" ? createPanel() : null,
          h("h3", { class: "z-docedit__aside-title" }, "Seções do texto"), sectionsNav,
          ...tipNodes(), ...notes],
      });
      root.addEventListener("keydown", (e) => {
        if ((e.ctrlKey || e.metaKey) && String(e.key).toLowerCase() === "s") { e.preventDefault(); if (canPropose()) propose(); } else if (e.key === "Escape") { e.preventDefault(); askClose(); }
      });
      if (ed.textarea.focus) ed.textarea.focus();
    } else {
      root.replaceChildren(
        h("div", { class: "app-row app-kn-editbar" }, h("h2", { class: "app-kn-doc-title app-break" }, title), h("span", { class: "app-grow" }), proposeBtn, closeBtn),
        noticeSlot,
        mode === "move" ? movePanel() : mode === "delete" ? deletePanel() : null,
        h("div", { class: "z-stack z-gap-3" }, h("div", { class: "z-stack z-gap-3 app-kn-edit__main" }, filesSlot)),
        conflictSlot, extrasSlot,
        h("section", { class: "z-stack z-gap-2" }, h("h3", { class: "app-kn-h" }, "Validação"), problemsSlot),
        errorSlot, reasonField, hintSlot, cardSlot, ...notes.map((n) => { n.classList?.add?.("app-sub"); return n; }));
    }
    if (mode === "create") syncForm(); else { paintProblems(); scheduleValidate(); }
    paintProblems(); paintActions();
  }

  const ready = init();
  return { node: root, dispose, unsaved, state: st, form, ready, propose, runValidate, scheduleValidate, _tracker: () => tracker };
}
