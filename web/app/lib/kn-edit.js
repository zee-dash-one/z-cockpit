// Pure helpers for managing docs on the Conhecimento screen (create, edit, delete, move). No DOM, no network.
// Contract: .docs/api/conhecimento.md "Gestão dos docs (fase 2)"; rules: .docs/conhecimento/gestao.md and esquema.md.
// Nothing here talks to the server on its own: the UI module calls the routes, always after an explicit click.
import { writeAccess, PASSWORD_CMD } from "./run-grant-view.js";
import { ID_RE, TAG_RE } from "./kn-data.js";

export const MAX_CONTENT_BYTES = 16 * 1024;
export const BUDGET_INDEX = 4 * 1024;
export const BUDGET_NODE = 12 * 1024;
export const MAX_OPS = 10;
export const REASON_MIN = 3;
export const REASON_MAX = 200;
export const KINDS = ["guide", "reference", "decision", "runbook", "plan", "index"];
export const STATUSES = ["draft", "stable", "deprecated"];
export const FM_KEYS = ["id", "title", "summary", "kind", "tags", "parent", "status", "updated"];
export const WRITER_DOC = "deploy/README.md";
const PATH_PART = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;

// ---------------------------------------------------------------- bytes and tokens

export const byteLength = (s) => new TextEncoder().encode(String(s ?? "")).length;
/** Same estimate as the server (zk.estimate_tokens): bytes / 3.5, rounded half up. */
export const estimateTokens = (bytes) => Math.floor((Number(bytes) * 2 + 6) / 7);
export const budgetFor = (kind) => (kind === "index" ? BUDGET_INDEX : BUDGET_NODE);
/** LF only, as the server demands (no CR). */
export const normalizeText = (s) => String(s ?? "").replace(/\r\n?/g, "\n");
/** Short stamp of a text, used to match a validate answer to the text it was asked about. */
export function stamp(s) {
  let a = 5381;
  for (let i = 0; i < s.length; i += 1) a = ((a * 33) ^ s.charCodeAt(i)) >>> 0;
  return `${s.length}:${a.toString(36)}`;
}

// ---------------------------------------------------------------- front matter

/** One scalar of the zk's minimal parser: quoted when it has `: `, ` #`, a tab or starts with a special char. */
export function fmValue(v) {
  const s = String(v ?? "").replace(/[\r\n\t]+/g, " ").trim();
  const special = /^[&*!|>%@{}[\]'"#,?:\-<=~`]/.test(s) || /: | #|:$/.test(s);
  if (!special) return s;
  if (!s.includes('"')) return `"${s}"`;
  if (!s.includes("'")) return `'${s}'`;
  return `"${s.replace(/"/g, "'")}"`;
}

/** Front matter block from fields (the order of esquema.md). Empty values and the root's parent are left out. */
export function buildFrontMatter(meta) {
  const m = meta || {};
  const tags = Array.isArray(m.tags) ? m.tags : [];
  const lines = ["---"];
  const add = (k, v) => { if (v !== undefined && v !== null && String(v) !== "") lines.push(`${k}: ${fmValue(v)}`); };
  add("id", m.id); add("title", m.title); add("summary", m.summary); add("kind", m.kind);
  if (tags.length) lines.push(`tags: [${tags.join(", ")}]`);
  add("parent", m.parent); add("status", m.status); add("updated", m.updated);
  lines.push("---");
  return `${lines.join("\n")}\n`;
}

/** The API serves the body without the front matter: the whole file is rebuilt from the fields plus the body. */
export function composeFile(meta, body) {
  return `${buildFrontMatter(meta)}\n${String(body ?? "").replace(/^\n+/, "")}`;
}

const unquote = (v) => {
  const s = v.trim();
  return s.length >= 2 && ((s[0] === '"' && s.endsWith('"')) || (s[0] === "'" && s.endsWith("'"))) ? s.slice(1, -1) : s;
};

/** Reads a file text: { ok, fm: {key: value|string[]}, keyLine: {key: line}, bodyStart (line), lines (fm lines), error }. */
export function splitFrontMatter(text) {
  const lines = String(text ?? "").split("\n");
  if (lines[0] !== "---") return { ok: false, fm: {}, keyLine: {}, bodyStart: 1, fmLines: 0, error: "falta a linha --- na primeira linha" };
  let end = -1;
  for (let i = 1; i < lines.length; i += 1) if (lines[i] === "---") { end = i; break; }
  if (end === -1) return { ok: false, fm: {}, keyLine: {}, bodyStart: 1, fmLines: 0, error: "o front matter não fecha com ---" };
  const fm = {};
  const keyLine = {};
  const dup = [];
  const unknown = [];
  const bad = [];
  for (let i = 1; i < end; i += 1) {
    const m = /^([A-Za-z_][\w-]*):(?: (.*))?$/.exec(lines[i]);
    if (!m) { if (lines[i].trim()) bad.push(i + 1); continue; }
    const k = m[1];
    if (Object.hasOwn(fm, k)) { dup.push([k, i + 1]); continue; }
    if (!FM_KEYS.includes(k)) unknown.push([k, i + 1]);
    const raw = (m[2] ?? "").trim();
    keyLine[k] = i + 1;
    if (/^\[.*\]$/.test(raw)) fm[k] = raw.slice(1, -1).split(",").map((t) => unquote(t)).filter((t) => t !== "");
    else fm[k] = unquote(raw);
  }
  return { ok: true, fm, keyLine, bodyStart: end + 2, fmLines: end - 1, fmBytes: byteLength(lines.slice(0, end + 1).join("\n")), dup, unknown, bad, end: end + 1 };
}

/** The body of a file text (after the front matter); the whole text when there is none. */
export function bodyOf(text) {
  const s = splitFrontMatter(text);
  return s.ok ? String(text).split("\n").slice(s.end).join("\n").replace(/^\n+/, "") : String(text ?? "");
}

// ---------------------------------------------------------------- local validation (the server validates again)

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const validDate = (s) => { if (!DATE_RE.test(s)) return false; const d = new Date(`${s}T00:00:00Z`); return Number.isFinite(d.getTime()) && d.toISOString().slice(0, 10) === s; };
const problem = (level, code, msg, line) => ({ level, code, msg, line: line || null, local: true });

/** Headings outside code fences: [{ level, title, line }]. */
export function headingsOf(text) {
  const out = [];
  let fence = null;
  String(text ?? "").split("\n").forEach((l, i) => {
    const f = /^\s{0,3}(```+|~~~+)/.exec(l);
    if (f) { fence = fence ? (l.trim().startsWith(fence) ? null : fence) : f[1]; return; }
    if (fence) return;
    const m = /^(#{1,6})\s+(.+?)\s*#*\s*$/.exec(l);
    if (m) out.push({ level: m[1].length, title: m[2], line: i + 1 });
  });
  return out;
}

/**
 * Local check of a file text: [{ level: "erro"|"aviso", code, msg, line, local: true }].
 * opts: { isRoot, ids (Set of existing ids, to check the parent) }. Cheap and offline; it never replaces the server.
 */
export function localCheck(text, opts = {}) {
  const t = String(text ?? "");
  const out = [];
  const bytes = byteLength(t);
  if (bytes > MAX_CONTENT_BYTES) out.push(problem("erro", "content.too_big", `o arquivo tem ${bytes} bytes; o limite é ${MAX_CONTENT_BYTES}`, 1));
  const ctl = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.exec(t);
  if (ctl) out.push(problem("erro", "content.chars", "há caractere de controle no texto (só se aceita LF e tabulação)", t.slice(0, ctl.index).split("\n").length));
  const s = splitFrontMatter(normalizeText(t));
  if (!s.ok) { out.push(problem("erro", "fm.syntax", s.error, 1)); return out; }
  const fm = s.fm;
  if (s.fmLines > 24 || s.fmBytes > 2048) out.push(problem("erro", "fm.too_big", "o front matter passa de 24 linhas ou 2 KB", 1));
  for (const [k, ln] of s.dup) out.push(problem("erro", "fm.duplicate_key", `a chave ${k} está repetida`, ln));
  for (const [k, ln] of s.unknown) out.push(problem("erro", "fm.unknown_key", `chave fora da lista: ${k}`, ln));
  for (const ln of s.bad) out.push(problem("erro", "fm.syntax", "linha fora do formato `chave: valor`", ln));
  const need = (k) => { if (!fm[k] || (Array.isArray(fm[k]) && !fm[k].length)) { out.push(problem("erro", "fm.field", `falta o campo ${k}`, 1)); return false; } return true; };
  const at = (k) => s.keyLine[k] || 1;
  if (need("id") && (!ID_RE.test(fm.id) || fm.id.length > 80)) out.push(problem("erro", "fm.field", "id: minúsculas, dígitos, `.` e `-` (até 80)", at("id")));
  if (need("title") && fm.title.length > 120) out.push(problem("erro", "fm.field", "title: até 120 caracteres", at("title")));
  if (need("summary") && fm.summary.length > 200) out.push(problem("erro", "fm.field", `summary: até 200 caracteres (tem ${fm.summary.length})`, at("summary")));
  if (need("kind") && !KINDS.includes(fm.kind)) out.push(problem("erro", "fm.field", `kind: um de ${KINDS.join(", ")}`, at("kind")));
  if (need("status") && !STATUSES.includes(fm.status)) out.push(problem("erro", "fm.field", `status: um de ${STATUSES.join(", ")}`, at("status")));
  if (need("updated") && !validDate(fm.updated)) out.push(problem("erro", "fm.field", "updated: data válida AAAA-MM-DD", at("updated")));
  if (Object.hasOwn(fm, "tags")) {
    const tags = Array.isArray(fm.tags) ? fm.tags : null;
    if (!tags) out.push(problem("erro", "fm.field", "tags: lista no formato [a, b]", at("tags")));
    else {
      if (tags.length > 8) out.push(problem("erro", "fm.field", "tags: até 8", at("tags")));
      const bad = tags.find((x) => !TAG_RE.test(x));
      if (bad) out.push(problem("erro", "fm.field", `tag inválida: ${bad.slice(0, 40)} (minúsculas sem acento, dígitos e -)`, at("tags")));
      if (new Set(tags).size !== tags.length) out.push(problem("erro", "fm.field", "tags: sem repetir", at("tags")));
    }
  }
  if (!opts.isRoot) {
    if (need("parent") && !ID_RE.test(fm.parent)) out.push(problem("erro", "fm.field", "parent: um id existente (nunca um caminho)", at("parent")));
    else if (fm.parent && opts.ids && !opts.ids.has(fm.parent)) out.push(problem("erro", "parent.missing", `o pai ${fm.parent} não existe na árvore`, at("parent")));
  }
  const heads = headingsOf(normalizeText(t));
  const h1 = heads.find((x) => x.level === 1);
  const h2 = heads.find((x) => x.level === 2);
  if (!h1) out.push(problem("aviso", "doc.h1", "falta o `# Título`", s.bodyStart));
  if (!h2 || !/^contexto?$/i.test(h2.title)) out.push(problem("erro", "doc.context", "o primeiro `## ` precisa ser `## Contexto` (ou `## Context`)", h2 ? h2.line : s.bodyStart));
  const budget = budgetFor(fm.kind);
  if (bytes > budget && bytes <= MAX_CONTENT_BYTES) out.push(problem("erro", "budget.doc", `acima do orçamento do nível (${budget} bytes para ${fm.kind === "index" ? "índice" : "nó"}): divida em filhos`, 1));
  return out;
}

export const hasError = (list) => (list || []).some((p) => p.level === "erro" || p.level === "error");
const lvlWord = (l) => (l === "error" || l === "erro" ? "erro" : l === "warning" || l === "warn" || l === "aviso" ? "aviso" : l || "aviso");
export const levelWord = lvlWord;

/** Character offset of the start of 1-based `line` in `text`, and its length (to put the cursor there). */
export function lineRange(text, line) {
  const lines = String(text ?? "").split("\n");
  const n = Math.min(Math.max(1, Number(line) || 1), lines.length);
  let start = 0;
  for (let i = 0; i < n - 1; i += 1) start += lines[i].length + 1;
  return { start, end: start + lines[n - 1].length };
}

// ---------------------------------------------------------------- reason, slug, id, path

export function validateReason(reason) {
  const r = String(reason ?? "");
  if (/[\r\n]/.test(r)) return "O motivo cabe numa linha só.";
  const t = r.trim();
  if (t.length < REASON_MIN) return `Escreva o motivo (de ${REASON_MIN} a ${REASON_MAX} caracteres).`;
  if (t.length > REASON_MAX) return `O motivo passa de ${REASON_MAX} caracteres.`;
  return null;
}

/** "Passo a passo do zk!" -> "passo-a-passo-do-zk" (no accents, a-z0-9 and hyphen, up to 40). */
export function slugify(title) {
  return String(title ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40).replace(/-+$/g, "");
}

export const suggestId = (parentId, slug) => (parentId && slug ? `${parentId}.${slug}` : slug || "");

/** Valid path of a doc (gestao.md): .docs/..., .md, up to 4 folders, safe characters, no `_index.json`. */
export function validPath(p) {
  if (typeof p !== "string" || p.length > 200 || !p.startsWith(".docs/") || !p.endsWith(".md")) return false;
  const parts = p.split("/");
  if (parts.length > 6 || parts.length < 2) return false;
  return parts.slice(1).every((x) => PATH_PART.test(x) && !x.startsWith("_") && !x.includes("..")) && p !== ".docs/_index.json";
}

/** Where a child of `parentPath` goes: .docs/INDEX.md -> .docs/<slug>.md; .docs/a.md -> .docs/a/<slug>.md; .docs/a/INDEX.md -> .docs/a/<slug>.md. */
export function childPath(parentPath, slug) {
  if (!slug) return "";
  const parts = String(parentPath || ".docs/INDEX.md").split("/");
  const file = parts.pop();
  if (parts.length === 1 && file === "INDEX.md") return `.docs/${slug}.md`;
  if (file === "INDEX.md") return `${parts.join("/")}/${slug}.md`;
  return `${parts.join("/")}/${file.replace(/\.md$/, "")}/${slug}.md`;
}

/** Relative link from the file `from` to the file `to` (both paths from the repository root). */
export function relPath(from, to) {
  const a = String(from).split("/").slice(0, -1);
  const b = String(to).split("/");
  const file = b.pop();
  let i = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i += 1;
  return [...Array(a.length - i).fill(".."), ...b.slice(i), file].join("/");
}

export function todayISO(now = new Date()) {
  const p = (n) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

/** Parents the user can choose: the whole tree in reading order, [{ id, title, depth, path, kind }]. */
export function parentOptions(tree) {
  const out = [];
  const walk = (n, depth) => { if (!n || !n.id) return; out.push({ id: n.id, title: n.title || n.id, depth, path: n.path, kind: n.kind }); for (const c of n.children || []) walk(c, depth + 1); };
  if (tree) walk(tree.root, 0);
  return out;
}

export const TIPS = [
  ["Ideia geral primeiro", "O Contexto diz, em 3 a 6 linhas, o que é, em que estado está, quando ler e onde fica cada detalhe."],
  ["Ponto a ponto", "Uma seção, um assunto. Se a seção trata de duas coisas, vire duas seções; se o nó trata de duas áreas, vire dois nós."],
  ["Com exemplos", "Toda regra que muda comportamento traz um caso concreto: comando, payload, tabela, antes e depois."],
  ["Progressivo", "Do geral ao detalhe: o pai resume e aponta, o filho detalha. Não repita o detalhe no pai."],
];

/** Starting text for a new doc: front matter filled in and the Contexto + sections skeleton. */
export function newDocTemplate({ id, title, summary, kind, tags, parent, now = new Date() }) {
  const t = title || "Título do documento";
  const meta = { id, title: t, summary: summary || "O que é e quando ler (até 200 caracteres).", kind: kind || "guide", tags: cleanTagList(tags), parent, status: "draft", updated: todayISO(now) };
  return `${buildFrontMatter(meta)}
# ${t}

## Contexto

<O que é, em uma frase>. <Estado: proposta, no ar desde X>. <Quando ler: ao mexer em Y>. <Onde está cada detalhe: links das seções abaixo>.

## Regras

<Um assunto por seção. Escreva o ponto, depois o motivo.>

## Exemplo

<Um caso concreto: comando, payload ou tabela.>
`;
}

export const cleanTagList = (tags) => [...new Set((tags || []).map((t) => String(t).trim().toLowerCase()).filter((t) => TAG_RE.test(t)))].slice(0, 8);
export const parseTagInput = (s) => cleanTagList(String(s ?? "").split(/[\s,;]+/));

// ---------------------------------------------------------------- tree facts for delete and move

/** { isRoot, children: [{id,title}], descendants: Set } of a node of indexTree (the root has no parent). */
export function nodeFacts(index, id) {
  const node = index.byId.get(id);
  const descendants = new Set();
  const walk = (n) => { for (const c of n.children || []) { descendants.add(c.id); walk(c); } };
  if (node) walk(node);
  return { node, isRoot: !!node && !index.parentOf.has(id) && node.path === ".docs/INDEX.md", children: (node && node.children) || [], descendants };
}

/** Where the children of a deleted node may go: any node of the tree except itself and its descendants. */
export function reparentCandidates(tree, index, id) {
  const { descendants } = nodeFacts(index, id);
  return parentOptions(tree).filter((o) => o.id !== id && !descendants.has(o.id));
}

// ---------------------------------------------------------------- operations and bodies

/**
 * The ops of a change from the editor state. state: { op, project, files, newPath, moveEdit, reparentTo, hasChildren }.
 * files[0] is the primary one (create: path+text; update/move/delete: path+baseSha+text); the other files are extra `update`s
 * and only go when their text changed.
 */
export function buildOps(state) {
  const [main, ...extras] = state.files || [];
  const ops = [];
  if (main) {
    if (state.op === "create") ops.push({ op: "create", path: main.path, content: normalizeText(main.text) });
    else if (state.op === "update") { if (main.text !== main.loaded) ops.push({ op: "update", path: main.path, content: normalizeText(main.text), base_sha256: main.baseSha }); }
    else if (state.op === "delete") {
      const o = { op: "delete", path: main.path, base_sha256: main.baseSha };
      if (state.hasChildren && state.reparentTo) o.reparent_children_to = state.reparentTo;
      ops.push(o);
    } else if (state.op === "move") {
      const o = { op: "move", path: main.path, new_path: state.newPath, base_sha256: main.baseSha };
      if (state.moveEdit) o.content = normalizeText(main.text);
      ops.push(o);
    }
  }
  for (const f of extras) if (f.text !== f.loaded) ops.push({ op: "update", path: f.path, content: normalizeText(f.text), base_sha256: f.baseSha });
  return ops;
}

export const validateBody = ({ project, ops }) => ({ project, ops });
export const changeBody = ({ project, reason, ops }) => ({ project, reason: String(reason).trim(), ops });

/** Problems in the state that stop the send before asking the server: [message]. */
export function stateBlockers(state) {
  const out = [];
  const [main] = state.files || [];
  if (!main) return ["Nada carregado."];
  const ops = buildOps(state);
  if (!ops.length) out.push("Nada mudou ainda.");
  if (ops.length > MAX_OPS) out.push(`No máximo ${MAX_OPS} arquivos por mudança.`);
  if (state.op === "create" && !validPath(main.path)) out.push("O caminho do arquivo novo não vale (veja as regras de caminho).");
  if (state.op === "move" && !validPath(state.newPath)) out.push("O novo caminho não vale (veja as regras de caminho).");
  if (state.op === "move" && state.newPath === main.path) out.push("O novo caminho é igual ao atual.");
  if (state.op === "delete") {
    if (state.isRoot) out.push("A raiz da documentação nunca é apagada.");
    if (state.confirmId !== main.id) out.push("Digite o id do documento para confirmar a exclusão.");
    if (state.hasChildren && !state.reparentTo) out.push("O nó tem filhos: escolha para onde eles vão (ou cancele).");
  }
  return out;
}

// ---------------------------------------------------------------- summary before confirming

/**
 * What a change does, in rows: [{ op, word, path, newPath, auto, tokensBefore, tokensAfter, bytesAfter }].
 * `resp` is the validate answer (ops with bytes and tokens); `before` maps path -> tokens (from the tree or the loaded files).
 */
export function summaryRows(resp, before = {}) {
  const WORD = { create: "criar", update: "alterar", delete: "excluir", move: "mover" };
  return ((resp && resp.ops) || []).map((o) => ({
    op: o.op, word: WORD[o.op] || o.op, path: o.path, newPath: o.new_path || null, auto: !!o.auto, id: o.id || null,
    tokensBefore: o.op === "create" ? 0 : (Number.isFinite(before[o.path]) ? before[o.path] : null),
    tokensAfter: o.op === "delete" ? 0 : (Number.isFinite(o.tokens) ? o.tokens : null),
    bytesAfter: o.op === "delete" ? 0 : (Number.isFinite(o.bytes) ? o.bytes : null),
  }));
}

export function summaryTotals(rows) {
  let before = 0; let after = 0; let known = true;
  for (const r of rows) { if (r.tokensBefore === null || r.tokensAfter === null) known = false; else { before += r.tokensBefore; after += r.tokensAfter; } }
  return { before, after, known, files: new Set(rows.map((r) => r.newPath || r.path)).size };
}

// ---------------------------------------------------------------- access

export const ACCESS_CMD = PASSWORD_CMD;

/**
 * May this session write docs? Only the owner (`hil`) with a LOCAL session. `session` = loadAll block of GET auth/me.
 * Unlike the permissions panel, a session we could not read keeps the buttons off (reads stay intact): reason "indisponivel".
 */
export function docsAccess(session) {
  if (!session || (!session.ok && !(session.error && session.error.status === 401))) return { allowed: false, reason: "indisponivel" };
  return writeAccess(session);
}

export function accessNotice(reason) {
  if (!reason) return null;
  const why = {
    "sem-sessao": "Você não está com sessão aberta.",
    stub: "O cockpit está em modo stub (sem senha): ele não vale como autenticação para gravar docs.",
    "nao-dono": "Esta conta não é o hil: só ele grava docs.",
    indisponivel: "Não deu para confirmar a sua sessão agora.",
  }[reason] || "A sessão não permite gravar docs.";
  return { title: "Gravar docs exige a sessão local do hil", text: `${why} Rode \`${PASSWORD_CMD}\` no terminal, entre com o usuário hil e volte aqui. Ler a documentação continua livre; só criar, editar, mover e excluir ficam desligados.` };
}

// ---------------------------------------------------------------- errors

/** Problems of a validate answer or of a 409/422 detail, in one shape: [{ level, code, path, msg, line, field, introduced }]. */
export function normalizeProblems(list) {
  return (Array.isArray(list) ? list : []).filter((p) => p && typeof p === "object").map((p) => ({
    level: lvlWord(p.level || "erro"), code: typeof p.code === "string" ? p.code : "", path: typeof p.path === "string" ? p.path : "",
    msg: String(p.msg ?? p.message ?? ""), line: Number.isFinite(p.line) ? p.line : null, field: typeof p.field === "string" ? p.field : "",
    introduced: p.introduced !== false,
  }));
}

/**
 * Error of a write call -> { kind, text, problems, fields }.
 * kind: auth (401) | forbidden (403) | conflict (409 conflict.base: the file changed) | refused (409 other: rules) |
 *       gone (410) | too_big (413) | rate (429) | invalid (422) | general.
 * 413 never reads `detail` (a proxy may answer with HTML); everything else is text, never markup.
 */
export function mapChangeError(err) {
  const status = err && err.status;
  const detail = err && err.detail;
  const problems = normalizeProblems(Array.isArray(detail) ? detail : []);
  if (status === 401) return { kind: "auth", text: "Sem sessão.", problems: [], fields: {} };
  if (status === 403) return { kind: "forbidden", text: typeof detail === "string" ? detail : "O servidor recusou: só o hil com sessão local grava docs.", problems: [], fields: {} };
  if (status === 413) return { kind: "too_big", text: "O pedido ficou grande demais (o limite do corpo é 64 KB; cada arquivo, 16 KB). Divida o texto em nós menores ou tire arquivos desta mudança.", problems: [], fields: {} };
  if (status === 410) return { kind: "gone", text: "O conteúdo desta mudança já foi apagado (ela terminou ou foi rejeitada). Abra o documento e proponha de novo.", problems: [], fields: {} };
  if (status === 429) return { kind: "rate", text: "Há mudanças demais abertas neste projeto (o limite é 20). Aprove ou rejeite as pendentes em \"Mudanças recentes\" e tente de novo.", problems: [], fields: {} };
  if (status === 409) {
    if (problems.some((p) => p.code === "conflict.base")) return { kind: "conflict", text: "O arquivo mudou desde que você abriu.", problems, fields: {} };
    if (problems.length) return { kind: "refused", text: "O servidor recusou a mudança pelas regras dos docs.", problems, fields: {} };
    return { kind: "refused", text: typeof detail === "string" ? detail : "A mudança não está mais no estado esperado.", problems: [], fields: {} };
  }
  if (status === 422) {
    const fields = {};
    for (const p of problems) {
      const f = p.field || "";
      const key = f === "reason" ? "reason" : /^ops\[\d+\]\.content$/.test(f) ? "content" : /\.(path|new_path)$/.test(f) ? "path" : /base_sha256$/.test(f) ? "base" : /^ops\b/.test(f) ? "ops" : "general";
      if (!fields[key]) fields[key] = p.msg || "valor recusado";
    }
    return { kind: "invalid", text: problems.length ? "O servidor recusou os campos abaixo." : (typeof detail === "string" ? detail : "Valor recusado."), problems, fields };
  }
  return { kind: "general", text: (err && err.message) ? String(err.message) : "Falha ao falar com o servidor.", problems: [], fields: {} };
}

// ---------------------------------------------------------------- change state (words and the executor wait)

export const CHANGE_WORD = {
  proposed: "proposta: falta aprovar",
  approved: "aprovada: aguardando o executor",
  rejected: "rejeitada",
  expired: "expirada (24 h sem decisão)",
  applied: "gravada",
  failed: "falhou",
};
export const RESULT_WORD = {
  conflito: "o arquivo mudou antes de gravar",
  validacao: "o zk recusou o resultado",
  sujo: ".docs/ tem alteração não commitada",
  repositorio: "repositório indisponível para gravar",
  git: "erro do git ao commitar",
  interno: "erro interno do executor",
};
export const FINAL_STATES = ["rejected", "expired", "applied", "failed"];
export const isFinalState = (s) => FINAL_STATES.includes(s);

/** Approved and the job has not started: the executor z-cockpit-docs-writer has not picked it up. */
export function waitingExecutor(change) {
  if (!change || change.state !== "approved") return false;
  const js = change.job && change.job.state;
  return !js || js === "requested" || js === "approved";
}

/** { words, tone: null|"warn"|"fail"|"active", written, waiting }. Only `applied` with a commit counts as written. */
export function changeStatus(change) {
  const st = change && change.state;
  const written = st === "applied" && !!change.commit;
  const waiting = waitingExecutor(change);
  const tone = st === "failed" ? "fail" : waiting || st === "proposed" || st === "expired" ? "warn" : st === "approved" ? "active" : null;
  let words = CHANGE_WORD[st] || String(st || "sem estado");
  if (st === "applied" && !written) words = "marcada como gravada, sem commit: confira";
  if (st === "approved" && !waiting) words = "aprovada: o executor está gravando";
  return { words, tone, written, waiting };
}

/** Why a failed change failed, in words: "o arquivo mudou antes de gravar (conflito)" plus the redacted `error`. */
export function failureText(change) {
  if (!change || !change.result_code) return "";
  const w = RESULT_WORD[change.result_code];
  return `${w ? `${w} (${change.result_code})` : change.result_code}${change.error ? `: ${change.error}` : ""}`;
}

export const shortCommit = (c) => (typeof c === "string" && /^[0-9a-f]{7,64}$/i.test(c) ? c.slice(0, 8) : null);

// ---------------------------------------------------------------- polling a change (timers injected)

export const POLL_DELAYS = [2000, 3000, 5000, 8000, 12000, 20000];
export const POLL_MAX_TRIES = 8;

/**
 * Follows GET knowledge/changes/{id} with a light poll that stops by itself:
 * on a final state, after `maxTries` checks without ending (the executor is probably not installed: the card says so),
 * or on stop(). `get(path)` is the api reader; `timers` = { set, clear } (fakes in tests). check() asks now and re-arms.
 */
export function createTracker({ get, id, onChange, onError, timers, maxTries = POLL_MAX_TRIES, delays = POLL_DELAYS }) {
  let tries = 0;
  let handle = null;
  let stopped = false;
  let seq = 0;
  const clear = () => { if (handle !== null) { timers.clear(handle); handle = null; } };
  async function check() {
    clear();
    if (stopped) return null;
    const mine = ++seq;
    tries += 1;
    let change = null;
    try {
      change = await get(`knowledge/changes/${encodeURIComponent(id)}`, { redirectOn401: false });
    } catch (err) {
      if (mine === seq && !stopped && onError) onError(err);
    }
    if (stopped || mine !== seq) return change;
    if (change && onChange) onChange(change, { idle: false });
    if (change && isFinalState(change.state)) { stopped = true; return change; }
    if (tries >= maxTries) { stopped = true; if (onChange && change) onChange(change, { idle: true }); return change; }
    handle = timers.set(check, delays[Math.min(tries - 1, delays.length - 1)]);
    return change;
  }
  return {
    start: () => check(),
    /** Manual "check again": restarts the count. */
    again() { stopped = false; tries = 0; return check(); },
    stop() { stopped = true; seq += 1; clear(); },
    get running() { return !stopped; },
  };
}
