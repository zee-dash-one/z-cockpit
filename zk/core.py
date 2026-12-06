"""zk: conhecimento em níveis sobre arquivos Markdown versionados (só biblioteca padrão, sem rede).

Lê `.docs/` de um repositório, valida o front matter estrito de cada nó, monta a árvore pelos `parent`,
mede bytes/tokens por documento e por seção e gera `.docs/_index.json`. Nunca executa nada do conteúdo,
nunca segue symlink para fora do repositório e nunca usa um carregador YAML genérico: o front matter é um
subconjunto mínimo (`chave: valor` e `tags: [a, b]`) lido por um parser próprio.

Desenho e regras: `.docs/conhecimento.md` (id `cockpit.conhecimento`) no z-cockpit.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable, Iterable, Optional
from urllib.parse import unquote

VERSION = "0.1.0"
FORMAT = "zk-index/1"
DOCS_DIR = ".docs"
ROOT_FILE = "INDEX.md"
INDEX_FILE = "_index.json"
CONFIG_FILE = "zk.json"         # `.docs/zk.json`: raízes extras, só leitura (ver `load_config`)
CONFIG_MAX_BYTES = 4096
EXTRA_ROOTS_MAX = 4

# Limites de leitura (defesa) e orçamentos de tamanho (escrita).
MAX_DOC_BYTES = 262_144        # acima disso o arquivo nem é lido como nó
MAX_FM_BYTES = 2048
MAX_FM_LINES = 24
MAX_FILES = 500
MAX_DEPTH = 4                  # pastas abaixo de .docs/
BUDGET_INDEX = 4096            # nó `index` (raiz e áreas)
BUDGET_DOC = 12_288            # demais nós
BUDGET_SECTION = 6144          # aviso: seção grande demais
BUDGET_CONTEXT = 1200          # aviso: Contexto longo demais
TOC_LEVELS = (2, 3)

KINDS = ("index", "guide", "reference", "decision", "runbook", "plan")
STATUSES = ("draft", "stable", "deprecated")
KEYS = ("id", "title", "summary", "kind", "tags", "parent", "status", "updated")
REQUIRED = ("id", "title", "summary", "kind", "status", "updated")
ID_RE = re.compile(r"^[a-z0-9]+(?:[.-][a-z0-9]+)*$")
ID_MAX = 80
TAG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
TAGS_MAX = 8
TITLE_MAX = 120
SUMMARY_MAX = 200
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
ANCHOR_MAX = 120

_KEY_LINE = re.compile(r"^([a-z_]+):(?: (.*))?$")
_PLAIN_BAD_START = set("&*!|>%@`{}[]'\"#,?:-<=~")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
_LINK = re.compile(r"!?\[([^\[\]\n]{0,500})\]\(([^()\s]{1,500})(?:[ \t]+\"[^\"\n]{0,200}\")?\)")
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_MD_LINK_TEXT = re.compile(r"\[([^\[\]\n]*)\]\([^()\n]*\)")
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_CONTEXT_TITLE = re.compile(r"contexto?\b", re.I)      # docs em português ou em inglês
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


# ------------------------------------------------------------------ tipos

@dataclass(frozen=True)
class Issue:
    level: str          # error | warning
    code: str
    path: str
    msg: str
    line: Optional[int] = None

    def as_dict(self) -> dict:
        d = {"level": self.level, "code": self.code, "path": self.path, "msg": self.msg}
        if self.line is not None:
            d["line"] = self.line
        return d


class FrontMatterError(ValueError):
    def __init__(self, code: str, msg: str, line: Optional[int] = None):
        super().__init__(msg)
        self.code, self.msg, self.line = code, msg, line


@dataclass
class Section:
    level: int
    title: str
    anchor: str
    line: int           # linha no arquivo (1-based)
    start: int          # deslocamento no corpo
    end: int
    summary: str = ""

    def bytes_in(self, body: str) -> int:
        return len(body[self.start:self.end].encode("utf-8"))


@dataclass
class Doc:
    path: str                       # relativo à raiz do repo, com "/"
    text: str
    meta: Optional[dict]            # None = legado (sem front matter)
    body: str
    body_line: int
    sections: list[Section]
    nbytes: int
    sha256: str
    issues: list[Issue] = field(default_factory=list)
    meta_ok: bool = False           # front matter lido e campos válidos

    @property
    def id(self) -> Optional[str]:
        return self.meta.get("id") if self.meta and isinstance(self.meta.get("id"), str) else None

    @property
    def tokens(self) -> int:
        return estimate_tokens(self.nbytes)

    @property
    def title(self) -> str:
        if self.meta and isinstance(self.meta.get("title"), str) and self.meta["title"]:
            return self.meta["title"]
        for s in self.sections:
            if s.level == 1:
                return s.title
        return Path(self.path).stem

    def anchors(self) -> set[str]:
        return {s.anchor for s in self.sections}

    def section(self, anchor: str) -> Optional[Section]:
        for s in self.sections:
            if s.anchor == anchor:
                return s
        return None

    def section_text(self, anchor: str) -> Optional[str]:
        s = self.section(anchor)
        return None if s is None else self.body[s.start:s.end]

    def toc(self) -> list[Section]:
        return [s for s in self.sections if s.level in TOC_LEVELS]


def estimate_tokens(nbytes: int) -> int:
    """Estimativa conservadora: 1 token a cada 3,5 bytes de UTF-8 (português acentuado erra para cima)."""
    return (nbytes * 2 + 6) // 7


# ------------------------------------------------------------------ front matter

def _scalar(raw: str, line: int) -> str:
    v = raw.strip()
    if not v:
        return ""
    if v[0] in "\"'":
        q = v[0]
        if len(v) < 2 or v[-1] != q or q in v[1:-1] or "\\" in v[1:-1]:
            raise FrontMatterError("fm.syntax", "aspas inválidas (sem escape, sem aspas internas)", line)
        return v[1:-1]
    if v[0] in _PLAIN_BAD_START:
        raise FrontMatterError("fm.syntax", f"valor começa com '{v[0]}': use aspas (sem âncora, tag ou bloco)", line)
    if ": " in v or v.endswith(":") or " #" in v or "\t" in v:
        raise FrontMatterError("fm.syntax", "valor com ': ', ' #' ou tab precisa de aspas", line)
    return v


def _flow_list(raw: str, line: int) -> list[str]:
    v = raw.strip()
    inner = v[1:-1].strip()
    if not v.endswith("]") or "[" in inner or "]" in inner or "{" in inner or "}" in inner:
        raise FrontMatterError("fm.syntax", "lista só no formato [a, b], sem aninhar", line)
    if not inner:
        return []
    return [_scalar(item, line) for item in inner.split(",")]


def parse_front_matter(text: str) -> tuple[Optional[dict], str, int]:
    """(meta, corpo, linha do corpo). Sem front matter: (None, texto, 1). Erro: FrontMatterError."""
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        if text.startswith("﻿---"):
            raise FrontMatterError("fm.syntax", "BOM antes do front matter", 1)
        return None, text, 1
    lines = text.split("\n")
    closes = [i for i in range(1, len(lines)) if lines[i].rstrip("\r") == "---"]
    if not closes:
        raise FrontMatterError("fm.syntax", "front matter sem a linha de fechamento '---'", 1)
    end = closes[0]
    if end - 1 > MAX_FM_LINES:
        raise FrontMatterError("fm.too_big", f"front matter acima de {MAX_FM_LINES} linhas", 1)
    head = "\n".join(lines[1:end])
    if len(head.encode("utf-8")) > MAX_FM_BYTES:
        raise FrontMatterError("fm.too_big", f"front matter acima de {MAX_FM_BYTES} bytes", 1)
    meta: dict = {}
    for n, raw in enumerate(lines[1:end], start=2):
        ln = raw.rstrip("\r")
        if not ln.strip():
            continue
        if _CTRL.search(ln.replace("\t", " ")):
            raise FrontMatterError("fm.syntax", "caractere de controle no front matter", n)
        m = _KEY_LINE.match(ln)
        if m is None:
            raise FrontMatterError("fm.syntax", "linha fora do formato 'chave: valor' (sem aninhar, sem bloco)", n)
        key, raw_val = m.group(1), (m.group(2) or "")
        if key not in KEYS:
            raise FrontMatterError("fm.unknown_key", f"chave desconhecida: {key}", n)
        if key in meta:
            raise FrontMatterError("fm.duplicate_key", f"chave repetida: {key}", n)
        meta[key] = _flow_list(raw_val, n) if raw_val.strip().startswith("[") else _scalar(raw_val, n)
    body = "\n".join(lines[end + 1:])
    return meta, body, end + 2


def validate_meta(meta: dict, path: str) -> list[Issue]:
    out: list[Issue] = []

    def bad(msg: str) -> None:
        out.append(Issue("error", "fm.field", path, msg))

    for k in REQUIRED:
        if not meta.get(k):
            bad(f"campo obrigatório ausente: {k}")
    for k in ("id", "title", "summary", "kind", "parent", "status", "updated"):
        if k in meta and not isinstance(meta[k], str):
            bad(f"{k} precisa ser texto, não lista")
    i = meta.get("id")
    if isinstance(i, str) and i and (len(i) > ID_MAX or not ID_RE.match(i)):
        bad(f"id inválido: minúsculas, dígitos, '.' e '-', até {ID_MAX}")
    p = meta.get("parent")
    if isinstance(p, str) and p and (len(p) > ID_MAX or not ID_RE.match(p)):
        bad("parent inválido: tem de ser um id (não caminho)")
    t = meta.get("title")
    if isinstance(t, str) and len(t) > TITLE_MAX:
        bad(f"title acima de {TITLE_MAX} caracteres")
    s = meta.get("summary")
    if isinstance(s, str) and len(s) > SUMMARY_MAX:
        bad(f"summary acima de {SUMMARY_MAX} caracteres")
    if meta.get("kind") and meta.get("kind") not in KINDS:
        bad(f"kind fora da lista: {', '.join(KINDS)}")
    if meta.get("status") and meta.get("status") not in STATUSES:
        bad(f"status fora da lista: {', '.join(STATUSES)}")
    u = meta.get("updated")
    if isinstance(u, str) and u:
        ok = bool(DATE_RE.match(u))
        if ok:
            try:
                date.fromisoformat(u)
            except ValueError:
                ok = False
        if not ok:
            bad("updated inválido: AAAA-MM-DD")
    if "tags" in meta:
        tags = meta["tags"]
        if not isinstance(tags, list):
            bad("tags precisa ser lista [a, b]")
        elif len(tags) > TAGS_MAX or any(not TAG_RE.match(x) for x in tags) or len(set(tags)) != len(tags):
            bad(f"tags: até {TAGS_MAX}, sem repetir, minúsculas/dígitos/'-' (sem acento)")
    return out


# ------------------------------------------------------------------ Markdown

def slugify(title: str) -> str:
    """Âncora no padrão do GitHub: minúsculas, mantém letras acentuadas, tira pontuação, espaço vira '-'."""
    t = _MD_LINK_TEXT.sub(r"\1", title).lower()
    keep = []
    for ch in t:
        cat = unicodedata.category(ch)
        if ch in " -" or cat[0] in "LMN" or cat == "Pc":
            keep.append(ch)
    return "".join(keep).replace(" ", "-")


def _clean_line(s: str) -> str:
    s = s.replace("**", "").replace("`", "")
    s = re.sub(r"^\s*(?:[>*+-]|\d+\.|\|)\s*", "", s).replace("|", " ")
    s = re.sub(r"\s+", " ", _MD_LINK_TEXT.sub(r"\1", s)).strip()
    return s if len(s) <= 120 else s[:119].rstrip() + "…"


def parse_sections(body: str, line_offset: int = 1) -> list[Section]:
    """Títulos fora de bloco de código, com âncora única e o trecho que cada um cobre."""
    heads: list[tuple[int, str, int, int]] = []   # level, title, line, offset
    fence: Optional[str] = None
    pos = 0
    for n, line in enumerate(body.split("\n")):
        fm_ = _FENCE.match(line)
        if fm_:
            mark = fm_.group(1)
            if fence is None:
                fence = mark[0] * 3
            elif mark.startswith(fence):
                fence = None
        elif fence is None and len(line) <= 600:
            m = _HEADING.match(line)
            if m:
                heads.append((len(m.group(1)), m.group(2).strip(), n + line_offset, pos))
        pos += len(line) + 1
    out: list[Section] = []
    seen: dict[str, int] = {}
    for idx, (level, title, line, start) in enumerate(heads):
        end = len(body)
        for lv2, _, _, st2 in heads[idx + 1:]:
            if lv2 <= level:
                end = st2
                break
        base = slugify(title)
        n = seen.get(base, 0)
        anchor = base if n == 0 else f"{base}-{n}"
        seen[base] = n + 1
        nxt = heads[idx + 1][3] if idx + 1 < len(heads) else len(body)
        summary = ""
        for ln in body[start:nxt].split("\n")[1:]:
            if ln.strip() and not _FENCE.match(ln) and not re.match(r"^\s*\|?\s*:?-{3,}", ln):
                summary = _clean_line(ln)
                if summary:
                    break
        out.append(Section(level, title, anchor, line, start, min(end, len(body)), summary))
    return out


def extract_links(body: str, line_offset: int = 1) -> list[tuple[str, int]]:
    """Alvos de links Markdown fora de código (bloco ou inline)."""
    out = []
    fence: Optional[str] = None
    for n, line in enumerate(body.split("\n")):
        fm_ = _FENCE.match(line)
        if fm_:
            mark = fm_.group(1)
            if fence is None:
                fence = mark[0] * 3
            elif mark.startswith(fence):
                fence = None
            continue
        if fence is not None or "](" not in line:
            continue
        for m in _LINK.finditer(_INLINE_CODE.sub("", line)):
            out.append((m.group(2), n + line_offset))
    return out


# ------------------------------------------------------------------ leitura do repositório

def find_root(start: Path) -> Optional[Path]:
    p = start.resolve()
    for cand in (p, *p.parents):
        if (cand / DOCS_DIR).is_dir():
            return cand
    return None


def _inside(root: Path, p: Path) -> bool:
    try:
        Path(os.path.realpath(p)).relative_to(root)
        return True
    except (OSError, ValueError):
        return False


def _walk_tree(root: Path, top: Path, top_rel: str, files: list[tuple[str, Path]], issues: list[Issue]) -> bool:
    """Acrescenta os `.md` de `top` (pasta já conferida) em `files`. Devolve False se o limite total estourou.

    Pasta symlink nunca é seguida (evita laço e fuga). Arquivo symlink só vale se o alvo resolvido continua
    dentro do repositório. Nomes começados por '.' ou '_' ficam de fora (rascunho, índice gerado).
    `MAX_FILES` é o total de todas as raízes (`files` já traz o que as anteriores acharam)."""
    limit_hit = False

    def rec(d: Path, rel: str, depth: int) -> None:
        nonlocal limit_hit
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError:
            issues.append(Issue("warning", "walk.unreadable", rel, "pasta ilegível"))
            return
        for e in entries:
            if limit_hit:
                return
            name = e.name
            if name.startswith((".", "_")):
                continue
            r = f"{rel}/{name}"
            if not NAME_RE.match(name) or _CTRL.search(name):
                issues.append(Issue("warning", "file.name", _safe(r), "nome com caractere fora de [A-Za-z0-9._-]"))
                continue
            try:
                is_link = e.is_symlink()
                is_dir = e.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if is_dir:
                if depth >= MAX_DEPTH:
                    issues.append(Issue("warning", "walk.depth", r, f"pasta além de {MAX_DEPTH} níveis: ignorada"))
                    continue
                rec(Path(e.path), r, depth + 1)
                continue
            if not name.endswith(".md"):
                continue
            if is_link:
                if os.path.isdir(e.path):
                    issues.append(Issue("warning", "walk.symlink_dir", r, "pasta symlink não é seguida"))
                    continue
                if not _inside(root, Path(e.path)):
                    issues.append(Issue("error", "file.symlink_outside", r, "symlink para fora do repositório"))
                    continue
            if len(files) >= MAX_FILES:
                issues.append(Issue("error", "walk.limit", top_rel, f"mais de {MAX_FILES} arquivos: o resto ficou de fora"))
                limit_hit = True
                return
            files.append((r, Path(e.path)))

    rec(top, top_rel, 0)
    # pasta symlink na lista do scandir aparece como não-diretório com follow_symlinks=False: tratada acima.
    return not limit_hit


def walk(root: Path) -> tuple[list[tuple[str, Path]], list[Issue]]:
    """Arquivos `.md` de `.docs/` (relativos à raiz), ordenados, com os limites de nome, profundidade e quantidade.

    Só `.docs/`: as raízes extras ficam em `walk_all` (o executor de gestão usa esta para achar arquivo novo em
    `.docs/`)."""
    root = Path(os.path.realpath(root))
    docs = root / DOCS_DIR
    issues: list[Issue] = []
    files: list[tuple[str, Path]] = []
    if not docs.is_dir() or not _inside(root, docs):
        return files, issues
    _walk_tree(root, docs, DOCS_DIR, files, issues)
    return files, issues


def _no_dup_keys(pairs: list) -> dict:
    out: dict = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("chave repetida")
        out[k] = v
    return out


def _reject_constant(name: str):
    raise ValueError(f"constante não aceita: {name}")


def load_config(root: Path) -> tuple[list[str], list[Issue]]:
    """Raízes extras declaradas em `.docs/zk.json` (`{"extra_roots": ["docs"]}`), já conferidas.

    Fecha em caso de dúvida: qualquer problema vira um erro `config.invalid` e NENHUMA raiz extra vale. Regras:
    arquivo regular (sem symlink), até 4 KB, UTF-8 sem BOM, JSON objeto só com `extra_roots` (sem chave repetida,
    sem NaN), lista de 1 a 4 nomes simples sem repetir (sem '/', '..', nem começar por '.' ou '_'; nunca `.docs`
    ou `.git`), cada um uma pasta comum (sem symlink) que continua dentro do repositório depois de resolvida.
    As raízes extras são só de leitura: a gestão do cockpit grava apenas em `.docs/`."""
    root = Path(os.path.realpath(root))
    rel = f"{DOCS_DIR}/{CONFIG_FILE}"
    docs = root / DOCS_DIR
    try:                                    # mesma guarda do `walk`: `.docs` symlink nunca é seguido
        if not stat.S_ISDIR(os.lstat(docs).st_mode) or not _inside(root, docs):
            return [], []
    except OSError:
        return [], []
    p = docs / CONFIG_FILE

    def bad(msg: str) -> tuple[list[str], list[Issue]]:
        return [], [Issue("error", "config.invalid", rel, f"{msg}: nenhuma raiz extra lida")]

    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return [], []
    except OSError:
        return bad("ilegível")
    if not stat.S_ISREG(st.st_mode):
        return bad("precisa ser arquivo comum (sem symlink)")
    if st.st_size > CONFIG_MAX_BYTES:
        return bad(f"acima de {CONFIG_MAX_BYTES} bytes")
    try:
        fd = os.open(p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as fh:
            data = fh.read(CONFIG_MAX_BYTES + 1)
    except OSError:
        return bad("ilegível")
    if len(data) > CONFIG_MAX_BYTES:
        return bad(f"acima de {CONFIG_MAX_BYTES} bytes")
    try:
        cfg = json.loads(data.decode("utf-8"), object_pairs_hook=_no_dup_keys, parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return bad("JSON inválido (UTF-8 sem BOM, sem chave repetida)")
    if not isinstance(cfg, dict) or set(cfg) != {"extra_roots"}:
        return bad('precisa ser {"extra_roots": [...]} e nada mais')
    roots = cfg["extra_roots"]
    if not isinstance(roots, list) or not 1 <= len(roots) <= EXTRA_ROOTS_MAX:
        return bad(f"extra_roots: lista de 1 a {EXTRA_ROOTS_MAX} nomes")
    if any(not isinstance(r, str) for r in roots) or len(set(roots)) != len(roots):
        return bad("extra_roots: só textos, sem repetir")
    for r in roots:
        if not NAME_RE.match(r) or _CTRL.search(r) or r in (DOCS_DIR, ".git") or ".." in r:
            return bad(f"raiz extra inválida: {_safe(r)[:40]!r} (um nome de pasta da raiz, sem '/', '..', '.' ou '_' no início)")
        d = root / r
        try:
            dst = os.lstat(d)
        except OSError:
            return bad(f"raiz extra não existe: {r}")
        if not stat.S_ISDIR(dst.st_mode):
            return bad(f"raiz extra precisa ser pasta comum (sem symlink): {r}")
        if not _inside(root, d) or Path(os.path.realpath(d)) == root:
            return bad(f"raiz extra fora do repositório: {r}")
    return list(roots), []


def walk_all(root: Path) -> tuple[list[tuple[str, Path]], list[Issue], list[str]]:
    """`.docs/` e depois cada raiz extra válida de `.docs/zk.json`, com as mesmas defesas e limite total.
    (arquivos, problemas, raízes extras). Configuração inválida: erro e só `.docs/`."""
    root = Path(os.path.realpath(root))
    files, issues = walk(root)
    docs = root / DOCS_DIR
    if not docs.is_dir() or not _inside(root, docs):
        return files, issues, []
    extra, cfg_issues = load_config(root)
    issues.extend(cfg_issues)
    if any(i.code == "walk.limit" for i in issues):
        return files, issues, extra
    for r in extra:
        if not _walk_tree(root, root / r, r, files, issues):
            break
    return files, issues, extra


def in_docs_dir(path: str) -> bool:
    """Caminho (relativo à raiz) dentro de `.docs/`: o único lugar onde a gestão do cockpit grava."""
    return path.startswith(DOCS_DIR + "/")


def _safe(s: str) -> str:
    return _CTRL.sub("?", s)


def read_file(root: Path, p: Path, max_bytes: int = MAX_DOC_BYTES) -> tuple[Optional[bytes], Optional[str]]:
    """(bytes, None) ou (None, código do erro). Confere de novo: alvo dentro da raiz, arquivo regular, tamanho."""
    try:
        real = Path(os.path.realpath(p))
        real.relative_to(Path(os.path.realpath(root)))
        st = os.stat(real)
        if not stat.S_ISREG(st.st_mode):
            return None, "file.special"
        if st.st_size > max_bytes:
            return None, "file.too_big"
        with open(real, "rb") as fh:
            data = fh.read(max_bytes + 1)
    except ValueError:
        return None, "file.symlink_outside"
    except OSError:
        return None, "file.unreadable"
    if len(data) > max_bytes:
        return None, "file.too_big"
    return data, None


def parse_doc(rel: str, data: bytes) -> Doc:
    """Doc a partir dos bytes (já lidos com as defesas). Levanta UnicodeDecodeError se não for UTF-8."""
    text = data.decode("utf-8")
    issues: list[Issue] = []
    meta: Optional[dict] = None
    body, body_line = text, 1
    try:
        meta, body, body_line = parse_front_matter(text)
    except FrontMatterError as exc:
        issues.append(Issue("error", exc.code, rel, exc.msg, exc.line))
        meta = {}
        body = text
    doc = Doc(rel, text, meta, body, body_line, parse_sections(body, body_line), len(data),
              hashlib.sha256(data).hexdigest(), issues)
    if meta is not None and not issues:
        field_issues = validate_meta(meta, rel)
        doc.issues.extend(field_issues)
        doc.meta_ok = not field_issues
    return doc


# ------------------------------------------------------------------ corpus

class Corpus:
    def __init__(self, root: Path, docs: list[Doc], walk_issues: list[Issue],
                 exists: Optional[Callable[[str], Optional[bool]]] = None, extra_roots: Iterable[str] = ()):
        self.root = Path(os.path.realpath(root))
        self.docs = docs
        self.extra_roots: list[str] = list(extra_roots)     # só leitura (ver `load_config`)
        self.walk_issues = walk_issues
        # Existência de um caminho (relativo à raiz) para a checagem de links; None = olha o disco. Usado por
        # `overlay` para validar um corpus proposto (criar, mover, excluir) sem gravar nada.
        self._exists = exists
        self.by_path: dict[str, Doc] = {d.path: d for d in docs}
        self.by_id: dict[str, Doc] = {}
        self.dup_paths: set[str] = set()
        for d in docs:                      # ordem do caminho: o primeiro fica com o id
            if d.meta_ok and d.id:
                if d.id in self.by_id:
                    self.dup_paths.add(d.path)
                else:
                    self.by_id[d.id] = d
        root_doc = self.by_path.get(f"{DOCS_DIR}/{ROOT_FILE}")
        self.root_doc = root_doc if root_doc is not None and root_doc.meta_ok else None
        self.root_id: Optional[str] = self.root_doc.id if self.root_doc else None
        self._children: dict[str, list[str]] = {}
        for d in self.nodes():
            p = d.meta.get("parent")
            if p:
                self._children.setdefault(p, []).append(d.id)
        for pid, kids in self._children.items():
            parent = self.by_id.get(pid)
            order = self._link_order(parent) if parent else []
            pos = {k: i for i, k in enumerate(order)}
            kids.sort(key=lambda k: (pos.get(k, len(pos)), k))

    def nodes(self) -> list[Doc]:
        """Nós válidos (front matter ok, id único), na ordem do caminho."""
        return [d for d in self.docs if d.meta_ok and d.id and self.by_id.get(d.id) is d]

    def legacy(self) -> list[Doc]:
        return [d for d in self.docs if d.meta is None]

    def children(self, doc_id: str) -> list[str]:
        return list(self._children.get(doc_id, []))

    def _resolve_link(self, doc: Doc, target: str) -> Optional[str]:
        path = unquote(target.split("#", 1)[0])
        if not path:
            return doc.path
        norm = os.path.normpath(os.path.join(os.path.dirname(doc.path), path)).replace(os.sep, "/")
        return norm

    def _link_order(self, doc: Doc) -> list[str]:
        out = []
        for target, _ in extract_links(doc.body):
            if _SCHEME.match(target) or target.startswith(("/", "#")):
                continue
            t = self.by_path.get(self._resolve_link(doc, target) or "")
            if t is not None and t.id and t.id not in out:
                out.append(t.id)
        return out

    def resolve(self, ref: str) -> tuple[Optional[Doc], Optional[str]]:
        """id, id#âncora, caminho relativo à raiz ou a .docs/. Só consulta o corpus: nunca abre arquivo."""
        anchor = None
        if "#" in ref:
            ref, anchor = ref.split("#", 1)
        d = self.by_id.get(ref) or self.by_path.get(ref) or self.by_path.get(f"{DOCS_DIR}/{ref}")
        return d, anchor

    # -------------------------------------------------------------- validação

    def validate(self, *, check_index: bool = True) -> list[Issue]:
        out: list[Issue] = list(self.walk_issues)
        for d in self.docs:
            out.extend(d.issues)
        has_nodes = any(d.meta is not None for d in self.docs)
        root_path = f"{DOCS_DIR}/{ROOT_FILE}"
        if self.root_doc is None and has_nodes:
            out.append(Issue("error", "root.missing", root_path, "nós com front matter exigem a raiz .docs/INDEX.md válida"))
        if self.root_doc is not None:
            if self.root_doc.meta.get("parent"):
                out.append(Issue("error", "root.parent", root_path, "a raiz não tem parent"))
            if self.root_doc.meta.get("kind") != "index":
                out.append(Issue("error", "root.kind", root_path, "a raiz é kind: index"))
        for p in sorted(self.dup_paths):
            out.append(Issue("error", "id.duplicate", p, f"id repetido: {self.by_path[p].id}"))
        for d in self.docs:
            if d.meta is None:
                out.append(Issue("warning", "fm.missing", d.path, "sem front matter (legado): converter"))
        for d in self.nodes():
            out.extend(self._check_node(d))
        for d in self.docs:
            out.extend(self._check_budget(d))
            out.extend(self._check_links(d))
        if check_index:
            out.extend(self._check_index())
        return out

    def _check_node(self, d: Doc) -> list[Issue]:
        out: list[Issue] = []
        is_root = self.root_doc is d
        if self.root_id and not is_root and not d.id.startswith(self.root_id + "."):
            out.append(Issue("error", "id.namespace", d.path, f"id fora do espaço da raiz: comece com '{self.root_id}.'"))
        p = d.meta.get("parent")
        if not is_root:
            if not p:
                out.append(Issue("error", "parent.missing", d.path, "nó sem parent (só a raiz não tem)"))
            elif p not in self.by_id:
                out.append(Issue("error", "parent.missing", d.path, f"parent não existe: {p}"))
            else:
                seen = {d.id}
                cur = p
                while cur:
                    if cur in seen:
                        out.append(Issue("error", "parent.cycle", d.path, "ciclo de parent"))
                        break
                    seen.add(cur)
                    nxt = self.by_id.get(cur)
                    cur = nxt.meta.get("parent") if nxt else None
                    if len(seen) > len(self.by_id) + 1:
                        break
        h2 = [s for s in d.sections if s.level == 2]
        if not h2 or not _CONTEXT_TITLE.match(h2[0].title):
            out.append(Issue("error", "doc.context", d.path, "o primeiro '## ' do nó tem de ser '## Contexto' (ou '## Context', em docs em inglês)"))
        elif h2[0].bytes_in(d.body) > BUDGET_CONTEXT:
            out.append(Issue("warning", "budget.context", d.path, f"Contexto acima de {BUDGET_CONTEXT} bytes"))
        if not any(s.level == 1 for s in d.sections):
            out.append(Issue("warning", "doc.h1", d.path, "sem título '# '"))
        kids = self.children(d.id)
        if kids:
            linked = set(self._link_order(d))
            for k in kids:
                if k not in linked:
                    out.append(Issue("warning", "index.unlinked_child", d.path, f"filho sem link no corpo: {k}"))
        return out

    def _check_budget(self, d: Doc) -> list[Issue]:
        out: list[Issue] = []
        is_index = bool(d.meta) and d.meta.get("kind") == "index"
        budget = BUDGET_INDEX if is_index else BUDGET_DOC
        level = "error" if d.meta_ok else "warning"
        if d.nbytes > budget:
            out.append(Issue(level, "budget.doc", d.path, f"{d.nbytes} bytes > {budget}: dividir em nós filhos"))
        for s in d.sections:
            if s.level == 2 and s.bytes_in(d.body) > BUDGET_SECTION:
                out.append(Issue("warning", "budget.section", d.path, f"seção '{s.anchor}' acima de {BUDGET_SECTION} bytes", s.line))
        return out

    def _check_links(self, d: Doc) -> list[Issue]:
        out: list[Issue] = []
        level = "error" if d.meta_ok else "warning"
        for target, line in extract_links(d.body, d.body_line):
            if _SCHEME.match(target):
                continue
            if target.startswith("/"):
                out.append(Issue(level, "link.outside", d.path, "link absoluto: use caminho relativo", line))
                continue
            path_part, _, anchor = target.partition("#")
            anchor = unquote(anchor)
            norm = self._resolve_link(d, target)
            if norm is None or norm == ".." or norm.startswith("../"):
                out.append(Issue(level, "link.outside", d.path, "link para fora do repositório", line))
                continue
            dest = self.root / norm
            if not _inside(self.root, dest):
                out.append(Issue(level, "link.outside", d.path, "link resolve para fora do repositório", line))
                continue
            present = self._exists(norm) if self._exists is not None else None
            if not (os.path.lexists(dest) if present is None else present):
                out.append(Issue(level, "link.broken", d.path, f"alvo não existe: {_safe(norm)[:200]}", line))
                continue
            if anchor:
                t = self.by_path.get(norm)
                if t is not None and anchor not in t.anchors():
                    out.append(Issue(level, "link.anchor", d.path, f"âncora não existe: {_safe(norm)[:150]}#{_safe(anchor)[:80]}", line))
        return out

    def _check_index(self) -> list[Issue]:
        if not self.nodes():
            return []
        p = self.root / DOCS_DIR / INDEX_FILE
        want = dump_index(build_index(self))
        try:
            st = os.lstat(p)
            if not stat.S_ISREG(st.st_mode) or st.st_size > 4 * MAX_DOC_BYTES:
                raise OSError
            with open(p, "rb") as fh:
                have = fh.read().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return [Issue("error", "index.stale", f"{DOCS_DIR}/{INDEX_FILE}", "índice ausente ou ilegível: rode 'zk build'")]
        if have != want:
            return [Issue("error", "index.stale", f"{DOCS_DIR}/{INDEX_FILE}", "índice desatualizado: rode 'zk build'")]
        return []


def scan(root: Path) -> Corpus:
    root = Path(os.path.realpath(root))
    files, issues, extra = walk_all(root)
    docs: list[Doc] = []
    for rel, p in files:
        data, err = read_file(root, p)
        if data is None:
            if err == "file.too_big":
                issues.append(Issue("error", err, rel, f"arquivo acima de {MAX_DOC_BYTES} bytes: não lido"))
            elif err == "file.symlink_outside":
                issues.append(Issue("error", err, rel, "symlink para fora do repositório"))
            else:
                issues.append(Issue("warning", err or "file.unreadable", rel, "arquivo ignorado"))
            continue
        try:
            docs.append(parse_doc(rel, data))
        except UnicodeDecodeError:
            issues.append(Issue("error", "file.encoding", rel, "não é UTF-8"))
    return Corpus(root, docs, issues, extra_roots=extra)


def overlay(base: Corpus, changes: dict[str, Optional[bytes]]) -> Corpus:
    """Corpus de `base` com as mudanças aplicadas só na memória: caminho -> bytes novos, ou None (excluído).

    Nada é lido nem gravado no disco além do que `base` já leu; os links passam a enxergar os caminhos criados e
    a não enxergar os excluídos. Levanta UnicodeDecodeError se algum conteúdo novo não for UTF-8.
    """
    docs = [d for d in base.docs if d.path not in changes]
    docs.extend(parse_doc(p, data) for p, data in changes.items() if data is not None)
    docs.sort(key=lambda d: d.path)
    created = {p for p, data in changes.items() if data is not None}

    def exists(norm: str) -> Optional[bool]:
        if norm in changes:
            return changes[norm] is not None
        if any(p.startswith(norm.rstrip("/") + "/") for p in created):
            return True                     # pasta que passa a existir com um arquivo novo
        return base._exists(norm) if base._exists is not None else None

    return Corpus(base.root, docs, list(base.walk_issues), exists=exists, extra_roots=base.extra_roots)


# ------------------------------------------------------------------ índice

def doc_entry(corpus: Corpus, d: Doc) -> dict:
    m = d.meta
    return {
        "id": d.id, "path": d.path, "title": m.get("title"), "summary": m.get("summary"), "kind": m.get("kind"),
        "status": m.get("status"), "tags": list(m.get("tags") or []), "parent": m.get("parent") or None,
        "children": corpus.children(d.id), "updated": m.get("updated"), "bytes": d.nbytes, "tokens": d.tokens,
        "sections": [{"anchor": s.anchor, "title": s.title, "level": s.level, "tokens": estimate_tokens(s.bytes_in(d.body)),
                      "summary": s.summary} for s in d.toc()],
    }


def build_index(corpus: Corpus) -> dict:
    nodes = sorted(corpus.nodes(), key=lambda d: d.id)
    tags: dict[str, list[str]] = {}
    for d in nodes:
        for t in d.meta.get("tags") or []:
            tags.setdefault(t, []).append(d.id)
    head: dict = {"format": FORMAT, "generator": f"zk {VERSION}", "root": corpus.root_id, "docs_dir": DOCS_DIR}
    if corpus.extra_roots:                  # só com raiz extra: sem ela o índice fica igual byte a byte
        head["extra_roots"] = list(corpus.extra_roots)
    return {
        **head,
        "budgets": {"index_bytes": BUDGET_INDEX, "doc_bytes": BUDGET_DOC, "section_bytes": BUDGET_SECTION},
        "count": len(nodes), "tokens_total": sum(d.tokens for d in nodes),
        "tags": {k: tags[k] for k in sorted(tags)},
        "docs": [doc_entry(corpus, d) for d in nodes],
    }


INDEX_LINE_MAX = 200           # linha preferida: objeto/lista que cabe nela fica inline, senão um item por linha
INDEX_STR_MAX = 214            # teto de um valor texto já escapado em JSON (aspas incluídas): o `summary` de 200 cabe inteiro
INDEX_TITLE_MAX = 80           # título de seção no índice: acima disso vira os 79 primeiros caracteres + "…"
# (a âncora acima de ANCHOR_MAX, que o `zk show` nem aceita, é cortada do mesmo jeito)
_EXPAND_KEYS = ("docs", "sections", "tags")     # sempre um item por linha, qualquer que seja o tamanho


def _fit_str(s: str, limit: int) -> str:
    """Trunca com "…" até o texto escapado caber em `limite`. Determinístico; só age em valor anormalmente longo."""
    if len(json.dumps(s, ensure_ascii=False)) <= limit:
        return s
    n = min(len(s), limit)
    while n > 0 and len(json.dumps(s[:n - 1] + "…", ensure_ascii=False)) > limit:
        n -= 1
    return s[:max(n - 1, 0)] + "…"


def _index_prepare(v, key=None):
    """Copia do valor com textos longos truncados (título de seção em 80; qualquer texto no teto escapado)."""
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            x = _index_prepare(x, k)
            if k == "title" and isinstance(x, str) and "anchor" in v and len(x) > INDEX_TITLE_MAX:
                x = x[:INDEX_TITLE_MAX - 1] + "…"
            if k == "anchor" and isinstance(x, str) and len(x) > ANCHOR_MAX:   # `zk show --section` já recusa acima disso
                x = x[:ANCHOR_MAX - 1] + "…"
            out[k] = x
        return out
    if isinstance(v, list):
        return [_index_prepare(x, key) for x in v]
    if isinstance(v, str):
        return _fit_str(v, INDEX_STR_MAX)
    return v


def _render(v, depth: int, prefix: str, force: bool, tail: str, out: list[str]) -> None:
    """Acrescenta em `out` as linhas de `prefix + valor + tail`. Indentação: 1 espaço por nível."""
    pad = " " * depth
    flat = json.dumps(v, ensure_ascii=False)
    if not isinstance(v, (dict, list)) or not v or (not force and len(pad + prefix + flat + tail) <= INDEX_LINE_MAX):
        out.append(pad + prefix + flat + tail)
        return
    op, cl = ("{", "}") if isinstance(v, dict) else ("[", "]")
    out.append(pad + prefix + op)
    items = list(v.items()) if isinstance(v, dict) else [(None, x) for x in v]
    for i, (k, x) in enumerate(items):
        pre = json.dumps(k, ensure_ascii=False) + ": " if k is not None else ""
        # `docs` (raiz), `tags` (mapa) e `sections` (lista) abrem; cada documento também abre (um campo por linha)
        sub_force = (k in _EXPAND_KEYS and isinstance(x, (dict, list))) or (k is None and isinstance(x, dict) and "id" in x)
        _render(x, depth + 1, pre, sub_force, "," if i < len(items) - 1 else "", out)
    out.append(pad + cl + tail)


def dump_index(index: dict) -> str:
    """JSON válido e determinístico, de linhas curtas: um campo por linha (indentação de 1 espaço), listas curtas
    (tags, filhos) numa linha só, cada seção numa linha própria. Assim `grep -r` imprime só a linha que casou,
    nunca o nó inteiro. Textos longos são truncados com "…" (ver `_index_prepare`)."""
    out: list[str] = []
    _render(_index_prepare(index), 0, "", True, "", out)
    return "\n".join(out) + "\n"


def write_index(corpus: Corpus) -> Path:
    """Grava `.docs/_index.json` de forma atômica. Recusa se o destino existir e não for arquivo regular."""
    p = corpus.root / DOCS_DIR / INDEX_FILE
    try:
        st = os.lstat(p)
        if not stat.S_ISREG(st.st_mode):
            raise PermissionError(f"{DOCS_DIR}/{INDEX_FILE} existe e não é arquivo regular (symlink?)")
    except FileNotFoundError:
        pass
    tmp = p.with_name(f".{INDEX_FILE}.tmp-{os.getpid()}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o664)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(dump_index(build_index(corpus)))
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return p


# ------------------------------------------------------------------ busca

def norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.casefold())
    return "".join(ch for ch in s if not unicodedata.combining(ch))


QUERY_MAX_CHARS = 200
QUERY_MAX_TERMS = 12
TERM_MIN = 2
SNIPPET_MAX = 100
HITS_PER_NODE = 3
W_HEAD, W_MID, W_BODY = 5, 3, 1     # título/id/tags > summary/títulos de seção > corpo

_CLEAN = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_WS = re.compile(r"\s+")


def clean_line(s: str, limit: Optional[int] = None) -> str:
    """Uma linha só: controles (inclui ESC e NUL) viram espaço, espaços se juntam."""
    s = _WS.sub(" ", _CLEAN.sub(" ", s)).strip()
    return s if limit is None or len(s) <= limit else s[:max(limit - 1, 0)] + "…"


def parse_query(q: str) -> tuple[list[str], list[str]]:
    """(termos normalizados, avisos). Palavras >= 2 caracteres, sem repetição, até 12; consulta até 200 caracteres."""
    warns: list[str] = []
    q = _CLEAN.sub(" ", q or "")
    if len(q) > QUERY_MAX_CHARS:
        q = q[:QUERY_MAX_CHARS]
        warns.append(f"consulta truncada em {QUERY_MAX_CHARS} caracteres")
    terms: list[str] = []
    for w in q.split():
        t = norm_text(w)
        if len(t) >= TERM_MIN and t not in terms:
            terms.append(t)
    if len(terms) > QUERY_MAX_TERMS:
        terms = terms[:QUERY_MAX_TERMS]
        warns.append(f"consulta truncada em {QUERY_MAX_TERMS} termos")
    return terms, warns


def _term_weight(t: str, head: str, mid: str, body: str) -> int:
    if t in head:
        return W_HEAD
    if t in mid:
        return W_MID
    if t in body:
        return W_BODY + (1 if body.count(t) >= 3 else 0)
    return 0


def _snippet(lines: list[str], terms: list[str], fallback: str) -> str:
    """Linha que contém mais termos (a primeira em empate; a que tem a frase inteira ganha), em uma linha só,
    com até 100 caracteres em volta do primeiro termo."""
    phrase = " ".join(terms) if len(terms) > 1 else ""
    best: Optional[tuple[int, str, str]] = None
    for raw in lines:
        if not raw.strip():
            continue
        line = clean_line(raw)
        n = norm_text(line)
        k = sum(1 for t in terms if t in n) + (len(terms) if phrase and phrase in n else 0)
        if k and (best is None or k > best[0]):
            best = (k, line, n)
    if best is None:
        return clean_line(fallback, SNIPPET_MAX)
    _, line, n = best
    pos = [n.find(t) for t in terms if t in n]
    start = 0
    if len(n) == len(line) and min(pos) > SNIPPET_MAX - 40:
        start = min(pos) - 30
    out = line[start:start + SNIPPET_MAX]
    if start:
        out = "…" + out[1:]
    if start + SNIPPET_MAX < len(line):
        out = out[:SNIPPET_MAX - 1] + "…"
    return out


def _section_hits(d: Doc, terms: list[str]) -> list[dict]:
    """Seções (## e ###) cujo título ou texto próprio contém termos; mais termos primeiro, depois a menor."""
    allsecs = d.sections
    phrase = " ".join(terms) if len(terms) > 1 else ""
    rows = []
    for idx, s in enumerate(allsecs):
        if s.level not in TOC_LEVELS:
            continue
        end = allsecs[idx + 1].start if idx + 1 < len(allsecs) else len(d.body)
        own = d.body[s.start:end]
        first_nl = own.find("\n")
        text = own[first_nl + 1:] if first_nl >= 0 else ""
        ntitle = norm_text(s.title + " " + s.anchor)
        ntext = norm_text(text)
        found = [t for t in terms if t in ntitle or t in ntext]
        if not found:
            continue
        score = sum(W_MID if t in ntitle else W_BODY for t in found)
        pr = 1 if phrase and (phrase in _WS.sub(" ", ntitle) or phrase in _WS.sub(" ", ntext)) else 0
        tokens = estimate_tokens(s.bytes_in(d.body))
        rows.append((-pr, -len(found), -score, tokens, idx, s, score, text))
    rows.sort(key=lambda r: r[:5])
    out = []
    for _, _, _, tokens, _, s, score, text in rows[:HITS_PER_NODE]:
        out.append({"section": s, "score": score, "tokens": tokens,
                    "snippet": _snippet(text.split("\n"), terms, s.title)})
    return out


def search(corpus: Corpus, *, q: str = "", tags: Iterable[str] = (), kind: Optional[str] = None,
           status: Optional[str] = None, sections: bool = False, legacy: bool = False) -> list[dict]:
    """Busca em termos (E; se nada casar, OU) em título/id/tags > summary/títulos de seção > corpo.

    Só lê o texto já carregado no Corpus. `sections` é aceito por compatibilidade: com termos, as seções que
    casam sempre vêm em "hits" (e em "sections"). Cada resultado: doc, score, sections, hits, partial.
    """
    terms, _ = parse_query(q)
    blank = not _CLEAN.sub(" ", q or "").strip()
    if not terms and not blank:
        return []
    want_tags = list(tags)
    pool = corpus.nodes() + (corpus.legacy() if legacy else [])
    cands = []
    for d in pool:
        m = d.meta or {}
        dtags = list(m.get("tags") or [])
        if want_tags and not all(t in dtags for t in want_tags):
            continue
        if kind and m.get("kind") != kind:
            continue
        if status and m.get("status") != status:
            continue
        cands.append(d)
    if not terms:
        out = [{"doc": d, "score": 0, "sections": [], "hits": [], "partial": False} for d in cands]
        out.sort(key=lambda r: r["doc"].id or "~" + r["doc"].path)
        return out
    weights = []
    for d in cands:
        m = d.meta or {}
        head = norm_text(" ".join([d.id or "", d.title, d.path, " ".join(m.get("tags") or [])]))
        mid = norm_text(" ".join([m.get("summary") or ""] + [s.title for s in d.sections]))
        body = _WS.sub(" ", norm_text(d.body))
        weights.append((d, [_term_weight(t, head, mid, body) for t in terms]))
    ranked = [(d, sum(w)) for d, w in weights if all(w)]
    partial = False
    if not ranked and len(terms) > 1:
        ranked = [(d, sum(w)) for d, w in weights if any(w)]
        partial = True
    ranked.sort(key=lambda r: (-r[1], r[0].tokens, r[0].id or "~" + r[0].path))
    out = []
    for d, score in ranked:
        hits = _section_hits(d, terms)
        out.append({"doc": d, "score": score, "sections": [h["section"] for h in hits], "hits": hits,
                    "partial": partial})
    return out
