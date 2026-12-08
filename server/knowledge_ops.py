"""Gestão dos docs (fase 2): regras comuns da API e do executor `docs_write`. Só biblioteca padrão e `zk`.

Uma mudança é uma lista de operações sobre arquivos `.md` dentro de `.docs/` de um repositório cadastrado:

- `create` {path, content}: arquivo ausente.
- `update` {path, content, base_sha256}: conteúdo novo; `base_sha256` é o sha256 do arquivo que a tela leu.
- `delete` {path, base_sha256, reparent_children_to?}: nunca a raiz; nó com filhos só com o destino dos filhos (o
  servidor reescreve a linha `parent:` de cada filho e acrescenta essas operações com `auto: true`).
- `move`  {path, new_path, base_sha256, content?}: mesmo id, outro arquivo; `content` opcional para corrigir links.

A mesma função `evaluate` serve a validação (`POST /api/knowledge/validate`), o pedido, a aprovação e o executor:
lê o corpus do disco, aplica as operações só na memória (`zk.overlay`) e recusa se aparecer erro novo do zk ou se
algum arquivo escrito tiver erro. Nada aqui grava arquivo nem executa comando.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Optional

from server.collectors import iso
from server.collectors._util import project_dir, redact
from server.config import env_path, repos_base
from zk import core as zk

OPS = ("create", "update", "delete", "move")
FIELDS = {
    "create": ({"op", "path", "content"}, set()),
    "update": ({"op", "path", "content", "base_sha256"}, set()),
    "delete": ({"op", "path", "base_sha256"}, {"reparent_children_to"}),
    "move": ({"op", "path", "new_path", "base_sha256"}, {"content"}),
}
BODY_MAX = 65_536            # corpo JSON das rotas (o nginx corta em 16k: subir só nestas rotas é decisão do Hil)
CONTENT_MAX = 16_384         # bytes por arquivo (o orçamento do zk é 12 KB por nó e 4 KB por índice)
OPS_MAX = 10                 # operações que o cliente manda numa mudança
EXPANDED_MAX = 40            # depois de acrescentar os filhos realocados
REASON_MIN, REASON_MAX = 3, 200
PATH_MAX = 200
MAX_PENDING = 20             # mudanças abertas (proposed/approved) por projeto
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
PART_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
CONTENT_CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")       # só \n e \t
DOCS = zk.DOCS_DIR
ROOT_PATH = f"{zk.DOCS_DIR}/{zk.ROOT_FILE}"
INDEX_PATH = f"{zk.DOCS_DIR}/{zk.INDEX_FILE}"
CONFIG_PATH = f"{zk.DOCS_DIR}/{zk.CONFIG_FILE}"     # raízes extras: nunca gravado pela gestão (não é .md)

EVENT_KINDS = ("knowledge.change.proposed", "knowledge.change.approved", "knowledge.change.rejected",
               "knowledge.change.expired", "knowledge.change.applied", "knowledge.change.failed")
STATES = ("proposed", "approved", "rejected", "expired", "applied", "failed")
OPEN_STATES = ("proposed", "approved")
RESULT_CODES = ("conflito", "validacao", "sujo", "repositorio", "git", "interno")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- corpo do pedido

def path_error(value: Any) -> Optional[str]:
    """Motivo para recusar o caminho, ou None. Relativo ao repositório, dentro de `.docs/`, `.md`, até 4 pastas."""
    if not isinstance(value, str):
        return "precisa ser um texto"
    if not value or len(value) > PATH_MAX:
        return f"caminho vazio ou acima de {PATH_MAX} caracteres"
    if CTRL_RE.search(value) or "\\" in value or value.startswith("/"):
        return "caminho relativo, sem barra invertida nem caractere de controle"
    parts = value.split("/")
    if parts[0] != DOCS or len(parts) < 2:
        return f"o caminho precisa começar com {DOCS}/"
    rest = parts[1:]
    if any(p in ("", ".", "..") for p in rest):
        return "caminho sem '..', '.' ou '//'"
    if len(rest) - 1 > zk.MAX_DEPTH:
        return f"até {zk.MAX_DEPTH} pastas abaixo de {DOCS}/"
    for p in rest:
        if not PART_RE.match(p):
            return "cada parte só com [A-Za-z0-9._-], sem começar por '.' ou '_'"
    if not rest[-1].endswith(".md") or rest[-1] == ".md":
        return "só arquivos .md"
    return None


def _str_field(errors: list, field_name: str, value: Any) -> bool:
    if not isinstance(value, str):
        errors.append({"field": field_name, "message": "precisa ser um texto"})
        return False
    return True


def parse_request(data: Any, *, reason_required: bool) -> tuple[Optional[dict], list[dict]]:
    """Valida o corpo `{project, reason, ops}` (estrito). Devolve (pedido normalizado, erros por campo)."""
    errors: list[dict] = []
    if not isinstance(data, dict):
        return None, [{"field": "(corpo)", "message": "precisa ser um objeto JSON"}]
    allowed = {"project", "ops", "reason"}
    for k in data:
        if k not in allowed:
            errors.append({"field": str(k)[:60], "message": "campo desconhecido"})
    project = data.get("project")
    if "project" not in data:
        errors.append({"field": "project", "message": "campo obrigatório"})
    elif not isinstance(project, str) or not SLUG_RE.match(project):
        errors.append({"field": "project", "message": "slug de projeto inválido"})
    reason = data.get("reason")
    if "reason" not in data:
        if reason_required:
            errors.append({"field": "reason", "message": "campo obrigatório (motivo curto da mudança)"})
    elif _str_field(errors, "reason", reason):
        r = reason.strip()
        if CTRL_RE.search(r):
            errors.append({"field": "reason", "message": "motivo em uma linha, sem caractere de controle"})
        elif not REASON_MIN <= len(r) <= REASON_MAX:
            errors.append({"field": "reason", "message": f"motivo entre {REASON_MIN} e {REASON_MAX} caracteres"})
        reason = redact(r)
    raw_ops = data.get("ops")
    ops: list[dict] = []
    if "ops" not in data:
        errors.append({"field": "ops", "message": "campo obrigatório"})
    elif not isinstance(raw_ops, list):
        errors.append({"field": "ops", "message": "precisa ser uma lista de operações"})
    elif not 1 <= len(raw_ops) <= OPS_MAX:
        errors.append({"field": "ops", "message": f"de 1 a {OPS_MAX} operações"})
    else:
        seen: dict[str, int] = {}
        for i, raw in enumerate(raw_ops):
            op, errs = parse_op(raw, f"ops[{i}]")
            errors.extend(errs)
            if op is None:
                continue
            for p in (op["path"], op.get("new_path")):
                if p is None:
                    continue
                if p in seen:
                    errors.append({"field": f"ops[{i}].path", "message": f"caminho repetido na mudança (ops[{seen[p]}])"})
                seen.setdefault(p, i)
            ops.append(op)
    if errors:
        return None, errors[:30]
    return {"project": project, "reason": reason, "ops": ops}, []


def parse_op(raw: Any, prefix: str) -> tuple[Optional[dict], list[dict]]:
    errors: list[dict] = []
    if not isinstance(raw, dict):
        return None, [{"field": prefix, "message": "precisa ser um objeto JSON"}]
    kind = raw.get("op")
    if kind not in OPS:
        return None, [{"field": f"{prefix}.op", "message": f"operação fora da lista ({', '.join(OPS)})"}]
    required, optional = FIELDS[kind]
    for k in raw:
        if k not in required and k not in optional:
            errors.append({"field": f"{prefix}.{str(k)[:40]}", "message": "campo desconhecido para esta operação"})
    for k in sorted(required - set(raw)):
        errors.append({"field": f"{prefix}.{k}", "message": "campo obrigatório"})
    for k in ("path", "new_path"):
        if k in raw:
            why = path_error(raw[k])
            if why:
                errors.append({"field": f"{prefix}.{k}", "message": why})
    if "base_sha256" in raw and (not isinstance(raw["base_sha256"], str) or not SHA_RE.match(raw["base_sha256"])):
        errors.append({"field": f"{prefix}.base_sha256", "message": "sha256 em hexadecimal minúsculo (64)"})
    if "content" in raw:
        c = raw["content"]
        if not isinstance(c, str):
            errors.append({"field": f"{prefix}.content", "message": "precisa ser um texto"})
        else:
            try:
                n = len(c.encode("utf-8"))
            except UnicodeEncodeError:
                n = -1
            if n < 0:
                errors.append({"field": f"{prefix}.content", "message": "texto fora do UTF-8"})
            elif n == 0 or n > CONTENT_MAX:
                errors.append({"field": f"{prefix}.content", "message": f"conteúdo de 1 a {CONTENT_MAX} bytes"})
            elif CONTENT_CTRL_RE.search(c):
                errors.append({"field": f"{prefix}.content",
                               "message": "caractere de controle no conteúdo (use quebra de linha LF, sem CR)"})
    if "reparent_children_to" in raw:
        v = raw["reparent_children_to"]
        if not isinstance(v, str) or len(v) > zk.ID_MAX or not zk.ID_RE.match(v):
            errors.append({"field": f"{prefix}.reparent_children_to", "message": "id de nó inválido"})
    if errors:
        return None, errors
    return {"op": kind, "path": raw["path"], "new_path": raw.get("new_path"), "content": raw.get("content"),
            "base_sha256": raw.get("base_sha256"), "reparent_children_to": raw.get("reparent_children_to"),
            "auto": False}, []


# ---------------------------------------------------------------- repositório gravável

class RepoError(ValueError):
    """Repositório recusado; mensagem segura (sem caminho vindo do cliente)."""


def writable_repos(conn: Optional[sqlite3.Connection] = None) -> set[str]:
    """Slugs graváveis (COCKPIT_DOCS_WRITE_REPOS, separados por vírgula). Sem a variável: nenhum (falha fechada).

    `*` = todo projeto cadastrado (fase de conceito, decisão do Hil em 08/12/2026); as outras checagens continuam
    (pasta cadastrada, direto na base, repositório limpo). Tem de bater com os `ReadWritePaths` da unidade
    `z-cockpit-docs-writer`."""
    raw = env_path("COCKPIT_DOCS_WRITE_REPOS") or ""
    items = {s.strip() for s in raw.split(",")}
    out = {s for s in items if SLUG_RE.match(s)}
    if "*" in items and conn is not None:
        out |= {r[0] for r in conn.execute("SELECT slug FROM projects")}
    return out


def repo_root(conn: sqlite3.Connection, project_id: int, slug: str) -> Path:
    """Pasta real do repositório do projeto, se puder ser gravada pela gestão. Levanta RepoError."""
    if slug not in writable_repos(conn):
        raise RepoError("projeto fora da lista de repositórios graváveis (COCKPIT_DOCS_WRITE_REPOS)")
    acc = conn.execute("SELECT local_path FROM project_access WHERE project_id = ?", (project_id,)).fetchone()
    root = project_dir(acc["local_path"]) if acc and acc["local_path"] else None
    if root is None:
        raise RepoError("projeto sem pasta de repositório cadastrada")
    base = os.path.realpath(repos_base())
    if os.path.dirname(str(root)) != base:
        raise RepoError("a pasta do projeto precisa ficar direto na base dos repositórios")
    for rel, want_dir in ((".git", True), (DOCS, True), (ROOT_PATH, False)):
        try:
            st = os.lstat(root / rel)
        except OSError:
            raise RepoError(f"repositório sem {rel}") from None
        ok = stat.S_ISDIR(st.st_mode) if want_dir else stat.S_ISREG(st.st_mode)
        if not ok:
            raise RepoError(f"{rel} precisa ser {'pasta' if want_dir else 'arquivo'} comum (sem symlink)")
    return root


# ---------------------------------------------------------------- leitura segura de um caminho

def inspect_path(root: Path, rel: str) -> tuple[str, Optional[bytes]]:
    """('absent'|'file'|'symlink'|'other', bytes). Nenhuma parte do caminho pode ser symlink."""
    cur = root
    parts = rel.split("/")
    for i, part in enumerate(parts):
        cur = cur / part
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            return "absent", None
        except OSError:
            return "other", None
        if stat.S_ISLNK(st.st_mode):
            return "symlink", None
        last = i == len(parts) - 1
        if not last and not stat.S_ISDIR(st.st_mode):
            return "other", None
        if last and not stat.S_ISREG(st.st_mode):
            return "other", None
    try:
        fd = os.open(cur, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return "other", None
    with os.fdopen(fd, "rb") as fh:
        data = fh.read(zk.MAX_DOC_BYTES + 1)
    return "file", data


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- avaliação

@dataclass
class Evaluation:
    ops: list[dict]                               # operações concretas (com filhos realocados)
    issues: list[dict] = field(default_factory=list)
    conflict: bool = False
    blocking: bool = False
    changes: dict[str, Optional[bytes]] = field(default_factory=dict)

    @property
    def errors(self) -> list[dict]:
        return [i for i in self.issues if i["level"] == "error"]

    @property
    def warnings(self) -> list[dict]:
        return [i for i in self.issues if i["level"] == "warning"]


def _issue(level: str, code: str, path: str, msg: str, line: Optional[int] = None, op: Optional[int] = None,
           introduced: bool = True) -> dict:
    d: dict = {"level": level, "code": code, "path": path, "msg": msg, "op": op, "introduced": introduced}
    if line is not None:
        d["line"] = line
    return d


def rewrite_parent(text: str, old: str, new: str) -> Optional[str]:
    """Troca a linha `parent: <old>` do front matter por `parent: <new>`. None se não achar exatamente uma."""
    lines = text.split("\n")
    if not lines or lines[0].rstrip("\r") != "---":
        return None
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].rstrip("\r") == "---")
    except StopIteration:
        return None
    hits = [i for i in range(1, end) if re.match(r"^parent:\s*(['\"]?)" + re.escape(old) + r"\1\s*$", lines[i].rstrip("\r"))]
    if len(hits) != 1:
        return None
    lines[hits[0]] = f"parent: {new}"
    return "\n".join(lines)


def _descendants(corpus: zk.Corpus, doc_id: str) -> set[str]:
    out: set[str] = set()
    stack = [doc_id]
    while stack:
        cur = stack.pop()
        for d in corpus.nodes():
            if d.meta.get("parent") == cur and d.id not in out:
                out.add(d.id)
                stack.append(d.id)
    return out


def evaluate(root: Path, ops: list[dict], *, expand: bool) -> Evaluation:
    """Valida a mudança contra o repositório (só leitura). `expand` acrescenta a realocação dos filhos (no pedido);
    o executor e a aprovação passam as operações já concretas (`expand=False`)."""
    ev = Evaluation(ops=[dict(o) for o in ops])
    base = zk.scan(root)
    current: dict[str, bytes] = {}
    touched: set[str] = set()

    def add(level, code, path, msg, op=None, line=None):
        ev.issues.append(_issue(level, code, path, msg, line=line, op=op))

    # 1. existência, symlink, conflito por hash
    for i, op in enumerate(ev.ops):
        path = op["path"]
        state, data = inspect_path(root, path)
        if state == "symlink":
            add("error", "path.symlink", path, "parte do caminho é symlink", i)
            continue
        if state == "other":
            add("error", "path.invalid", path, "caminho não é um arquivo comum", i)
            continue
        if op["op"] == "create":
            if state != "absent":
                add("error", "path.exists", path, "o arquivo já existe (use update)", i)
            continue
        if state == "absent":
            add("error", "path.missing", path, "o arquivo não existe", i)
            continue
        current[path] = data
        if op["op"] in ("delete", "move") and path == ROOT_PATH:
            add("error", "path.root", path, "a raiz .docs/INDEX.md não pode ser excluída nem movida", i)
        if sha256(data) != op["base_sha256"]:
            add("error", "conflict.base", path, "o arquivo mudou desde a leitura (base_sha256 diferente): releia", i)
            ev.conflict = True
        if op["op"] == "move":
            st2, _ = inspect_path(root, op["new_path"])
            if st2 == "symlink":
                add("error", "path.symlink", op["new_path"], "parte do destino é symlink", i)
            elif st2 != "absent":
                add("error", "path.exists", op["new_path"], "o destino já existe", i)
        if op["op"] == "update" and op["content"].encode("utf-8") == data:
            add("error", "content.unchanged", path, "conteúdo igual ao atual", i)
    if ev.errors:
        ev.blocking = True
        return ev

    # 2. realocação dos filhos de um nó excluído (o servidor gera as operações)
    explicit = {o["path"] for o in ev.ops} | {o["new_path"] for o in ev.ops if o.get("new_path")}
    if expand:
        for i, op in enumerate(list(ev.ops)):
            dest = op.get("reparent_children_to")
            if op["op"] != "delete" or not dest:
                continue
            gone = base.by_path.get(op["path"])
            if gone is None or not gone.meta_ok or base.by_id.get(gone.id) is not gone:
                add("error", "delete.not_node", op["path"], "só um nó válido tem filhos para realocar", i)
                continue
            if dest == gone.id or dest in _descendants(base, gone.id):
                add("error", "delete.bad_destination", op["path"],
                    "o destino dos filhos não pode ser o próprio nó nem um descendente", i)
                continue
            for child in [d for d in base.nodes() if d.meta.get("parent") == gone.id]:
                if child.path in explicit:
                    continue
                if path_error(child.path) is not None:      # raiz extra (`.docs/zk.json`): somente leitura
                    add("error", "delete.read_only", child.path,
                        "filho fora de .docs/ (raiz extra, somente leitura): mude o parent dele no repositório", i)
                    continue
                state, data = inspect_path(root, child.path)
                text = rewrite_parent(data.decode("utf-8"), gone.id, dest) if state == "file" else None
                if text is None:
                    add("error", "delete.child", child.path, "não foi possível realocar este filho", i)
                    continue
                current[child.path] = data
                ev.ops.append({"op": "update", "path": child.path, "new_path": None, "content": text,
                               "base_sha256": sha256(data), "reparent_children_to": None, "auto": True})
                explicit.add(child.path)
        if len(ev.ops) > EXPANDED_MAX:
            add("error", "ops.too_many", DOCS, f"mais de {EXPANDED_MAX} arquivos numa mudança")
        if ev.errors:
            ev.blocking = True
            return ev

    # 3. corpus resultante (só na memória)
    for op in ev.ops:
        if op["op"] in ("create", "update"):
            ev.changes[op["path"]] = op["content"].encode("utf-8")
            touched.add(op["path"])
        elif op["op"] == "delete":
            ev.changes[op["path"]] = None
        else:
            ev.changes[op["path"]] = None
            ev.changes[op["new_path"]] = (op["content"].encode("utf-8") if op.get("content") is not None
                                          else current[op["path"]])
            touched.add(op["new_path"])
    try:
        after = zk.overlay(base, ev.changes)
    except UnicodeDecodeError:
        add("error", "file.encoding", DOCS, "conteúdo fora do UTF-8")
        ev.blocking = True
        return ev
    before_keys = {(i.code, i.path, i.msg) for i in base.validate(check_index=False) if i.level == "error"}
    op_of = {}
    for i, op in enumerate(ev.ops):
        op_of[op["path"]] = i
        if op.get("new_path"):
            op_of[op["new_path"]] = i
    for iss in after.validate(check_index=False):
        if iss.path not in touched and iss.level == "warning":
            continue
        introduced = (iss.code, iss.path, iss.msg) not in before_keys
        if iss.level == "error" and not introduced and iss.path not in touched:
            continue                                     # erro antigo em arquivo que a mudança não escreve
        ev.issues.append(_issue(iss.level, iss.code, iss.path, iss.msg, line=iss.line, op=op_of.get(iss.path),
                                introduced=introduced))
    for path in sorted(touched):
        d = after.by_path.get(path)
        if d is not None and d.meta is None:
            add("error", "fm.missing", path, "sem front matter: a gestão só grava nós válidos (veja o esquema)",
                op_of.get(path))
        data = ev.changes[path] or b""
        text = data.decode("utf-8", errors="replace")
        if redact(text) != text:
            add("warning", "content.secret_suspect", path,
                "o texto parece ter segredo (token, senha, chave): confira antes de gravar", op_of.get(path))
    # nó excluído não pode deixar filho para trás
    for i, op in enumerate(ev.ops):
        if op["op"] != "delete":
            continue
        gone = base.by_path.get(op["path"])
        if gone is None or not gone.id:
            continue
        left = [d.id for d in after.nodes() if d.meta.get("parent") == gone.id]
        if left:
            add("error", "delete.has_children", op["path"],
                "o nó tem filhos: use reparent_children_to ou mova os filhos na mesma mudança (" +
                ", ".join(left[:5]) + (" ..." if len(left) > 5 else "") + ")", i)
    ev.blocking = bool(ev.errors)
    return ev


# ---------------------------------------------------------------- forma guardada e hash do plano

def op_meta(ev: Evaluation) -> list[dict]:
    out = []
    for op in ev.ops:
        dest = op["new_path"] if op["op"] == "move" else op["path"]
        data = ev.changes.get(dest) if op["op"] != "delete" else None
        doc_id = None
        if data is not None:
            try:
                doc_id = zk.parse_doc(dest, data).id
            except UnicodeDecodeError:
                doc_id = None
        out.append({"op": op["op"], "path": op["path"], "new_path": op.get("new_path"),
                    "base_sha256": op.get("base_sha256"), "after_sha256": sha256(data) if data is not None else None,
                    "bytes": len(data) if data is not None else 0,
                    "tokens": zk.estimate_tokens(len(data)) if data is not None else 0, "id": doc_id,
                    "auto": bool(op.get("auto")), "reparent_children_to": op.get("reparent_children_to")})
    return out


def contents_of(ev: Evaluation) -> list[Optional[str]]:
    return [op.get("content") for op in ev.ops]


def plan_sha256(meta: list[dict], contents: list[Optional[str]]) -> str:
    """Hash do plano inteiro (operações + conteúdo). O job leva este hash; o executor confere de novo."""
    blob = json.dumps({"ops": meta, "contents": contents}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def concrete_ops(meta: list[dict], contents: list[Optional[str]]) -> list[dict]:
    """Operações concretas a partir da forma guardada (para reavaliar e gravar). Levanta ValueError se não bater."""
    if not isinstance(meta, list) or not isinstance(contents, list) or len(meta) != len(contents) or not meta:
        raise ValueError("plano guardado ilegível")
    if len(meta) > EXPANDED_MAX:
        raise ValueError("plano com operações demais")
    out = []
    seen: set[str] = set()
    for i, (m, c) in enumerate(zip(meta, contents)):
        if not isinstance(m, dict):
            raise ValueError("operação guardada ilegível")
        raw = {"op": m.get("op"), "path": m.get("path")}
        if m.get("op") == "move":
            raw["new_path"] = m.get("new_path")
            if c is not None:
                raw["content"] = c
        if m.get("op") in ("create", "update"):
            raw["content"] = c
        if m.get("op") in ("update", "delete", "move"):
            raw["base_sha256"] = m.get("base_sha256")
        op, errs = parse_op(raw, f"ops[{i}]")
        if op is None:
            raise ValueError("operação guardada fora da regra: " + "; ".join(e["message"] for e in errs)[:200])
        for p in (op["path"], op.get("new_path")):
            if p is not None:
                if p in seen:
                    raise ValueError("caminho repetido no plano guardado")
                seen.add(p)
        op["auto"] = bool(m.get("auto"))
        out.append(op)
    return out


# ---------------------------------------------------------------- eventos (só INSERT, redigidos, sem conteúdo)

def emit(conn: sqlite3.Connection, kind: str, message: str, *, severity: str = "info",
         job_id: Optional[int] = None, detail: Optional[dict] = None, now: Optional[datetime] = None) -> None:
    """Evento `knowledge.change.*` na espinha (`pipeline_events`). Sem commit; nunca leva conteúdo de doc."""
    if kind not in EVENT_KINDS or severity not in ("info", "aviso", "critico"):
        raise ValueError("evento de conhecimento inválido")
    msg = redact(" ".join(str(message).split()))[:500]
    det = None
    if detail is not None:
        clean = {str(k)[:40]: (redact(v)[:300] if isinstance(v, str) else v) for k, v in detail.items()
                 if isinstance(v, (str, int, float, bool, type(None), list))}
        det = json.dumps(clean, ensure_ascii=False, sort_keys=True, default=str)[:4000]
    conn.execute("INSERT INTO pipeline_events (ts, kind, severity, message, job_id, detail_json) VALUES (?, ?, ?, ?, ?, ?)",
                 (iso(now or utcnow()), kind, severity, msg, job_id, det))


def sync_expired(conn: sqlite3.Connection, now: Optional[datetime] = None) -> int:
    """Mudança `proposed` cujo job expirou (24 h sem aprovação) vira `expired` e perde o conteúdo. Sem commit."""
    rows = conn.execute("SELECT c.id, c.job_id, c.project_slug FROM knowledge_changes c JOIN jobs j ON j.id = c.job_id "
                        "WHERE c.state = 'proposed' AND j.state = 'expired'").fetchall()
    for r in rows:
        n = conn.execute("UPDATE knowledge_changes SET state = 'expired', content_json = NULL WHERE id = ? "
                         "AND state = 'proposed'", (r["id"],)).rowcount
        if n:
            emit(conn, "knowledge.change.expired", f"mudança de docs #{r['id']} ({r['project_slug']}) expirou sem aprovação",
                 severity="aviso", job_id=r["job_id"], detail={"mudanca": r["id"], "projeto": r["project_slug"]}, now=now)
    return len(rows)


ORPHAN_ERROR = ("executor interrompido fora do fluxo normal (job encerrado sem gravar o resultado): confira "
                "`git log` e `.docs/` do repositório antes de propor de novo")


def sync_orphaned(conn: sqlite3.Connection, now: Optional[datetime] = None) -> int:
    """Mudança `approved` cujo job terminou sem o executor fechar a mudança (runner genérico marcou abandonado,
    unidade morta no timeout, falha depois do commit) vira `failed`/`interno` e perde o conteúdo. Sem commit.
    Se o executor morreu entre gravar e mover a ref, `.docs/` fica suja e os próximos jobs falham `sujo` até o Hil
    conferir (falha fechada)."""
    rows = conn.execute("SELECT c.id, c.job_id, c.project_slug, j.state AS job_state FROM knowledge_changes c "
                        "JOIN jobs j ON j.id = c.job_id WHERE c.state = 'approved' "
                        "AND j.state IN ('done', 'failed', 'rejected', 'expired')").fetchall()
    for r in rows:
        n = conn.execute("UPDATE knowledge_changes SET state = 'failed', result_code = 'interno', error = ?, "
                         "content_json = NULL WHERE id = ? AND state = 'approved'", (ORPHAN_ERROR, r["id"])).rowcount
        if n:
            emit(conn, "knowledge.change.failed", f"mudança de docs #{r['id']} ({r['project_slug']}) ficou sem "
                 f"resultado: job {r['job_state']} fora do executor", severity="aviso", job_id=r["job_id"],
                 detail={"mudanca": r["id"], "projeto": r["project_slug"], "codigo": "interno"}, now=now)
    return len(rows)
