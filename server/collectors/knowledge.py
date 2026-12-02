"""Coletor knowledge: índice de metadados de ADRs, `.docs/` e runbooks de cada projeto.

Fontes por projeto (`project_access.local_path`):
- adr:     docs/adr/*.md
- doc:     .docs/**/*.md e raízes extras de `.docs/zk.json` (recursivo, pela mesma regra de caminhada do zk: até 4 pastas, sem pasta symlink,
           nomes começados por '.' ou '_' ficam de fora)
- runbook: docs/runbooks/*.md e RUNBOOK*.md na raiz

Só metadados (título, mtime, tamanho e, nos `.docs/`, o front matter do zk, o mapa de seções e os problemas
do `zk validate`): o corpo nunca é guardado. Mesmas defesas do coletor todo: não segue symlink que sai do
projeto, ignora arquivo acima de 1 MB, fora de UTF-8 ou que não é regular (FIFO, device), e usa só caminho
relativo. Título, summary, títulos de seção e mensagens passam por `redact`. Upsert por (project_id, path);
arquivo que sumiu do disco sai do índice (só quando a listagem da pasta funcionou, para uma falha passageira
não esvaziar o índice). O índice `.docs/_index.json` do repositório nunca é lido: o front matter é relido.
"""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import json

from server.collectors import CollectResult, iso
from server.collectors._util import MAX_FILE, inside, project_dir, projects_with_path, redact
from zk import core as zk

TITLE_MAX = 200
SUMMARY_MAX = 200
MAX_FILES = 1000
ISSUES_MAX = 10
SECTIONS_MAX = 200
PATH_MAX = 300
TITLE_RE = re.compile(r"^#[ \t]+(.+?)\s*#*\s*$")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")

# (kind, pasta relativa, aceita nome)
SOURCES = (
    ("adr", "docs/adr", lambda n: n.endswith(".md")),
    ("doc", ".docs", lambda n: n.endswith(".md")),
    ("runbook", "docs/runbooks", lambda n: n.endswith(".md")),
    ("runbook", "", lambda n: n.startswith("RUNBOOK") and n.endswith(".md")),
)


def extract_title(text: str, fallback: str) -> str:
    fence = None
    for line in text.splitlines():
        if re.match(r"^\s{0,3}(```|~~~)", line):
            marker = line.strip()[:3]
            fence = marker if fence is None else (None if fence == marker else fence)
            continue
        if fence:
            continue
        m = TITLE_RE.match(line.rstrip())
        if m:
            t = redact(m.group(1)).strip()
            if t:
                return t[:TITLE_MAX]
    return (redact(fallback).strip() or "sem título")[:TITLE_MAX]


def read_utf8(root: Path, entry: Path) -> Optional[tuple[str, os.stat_result]]:
    """Texto e stat de um arquivo regular dentro de `root`, até 1 MB e UTF-8 válido; senão None."""
    try:
        real = Path(os.path.realpath(entry))
        real.relative_to(root)
        st = os.stat(real)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE:
            return None
        with open(real, "rb") as fh:
            data = fh.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            return None
        return data.decode("utf-8"), st
    except (OSError, ValueError):
        return None


def _mtime(st: os.stat_result) -> Optional[str]:
    try:
        return iso(datetime.fromtimestamp(st.st_mtime, tz=timezone.utc))
    except (OverflowError, OSError, ValueError):
        return None


def _issues_by_path(corpus: Optional[zk.Corpus]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    if corpus is None:
        return out
    for i in corpus.validate(check_index=False):
        lst = out.setdefault(i.path, [])
        if len(lst) < ISSUES_MAX:
            lst.append({"level": i.level, "code": i.code, "msg": redact(i.msg)[:200]})
    return out


def _node_fields(corpus: Optional[zk.Corpus], rel: str) -> Optional[dict]:
    """Campos do front matter quando o arquivo é um nó válido (id único); senão None (legado ou inválido)."""
    if corpus is None:
        return None
    d = corpus.by_path.get(rel)
    if d is None or not d.meta_ok or not d.id or corpus.by_id.get(d.id) is not d:
        return None
    m = d.meta
    parent = m.get("parent") or None
    order = None
    if parent:
        sibs = corpus.children(parent)
        order = sibs.index(d.id) if d.id in sibs else None
    return {"doc_id": d.id, "doc_kind": m.get("kind"), "title": redact(m.get("title") or "").strip()[:TITLE_MAX],
            "summary": redact(m.get("summary") or "").strip()[:SUMMARY_MAX],
            "tags_json": json.dumps(list(m.get("tags") or [])), "parent_id": parent, "status": m.get("status"),
            "updated": m.get("updated"), "child_order": order}


def _sections(corpus: Optional[zk.Corpus], rel: str) -> list[tuple]:
    d = corpus.by_path.get(rel) if corpus is not None else None
    if d is None:
        return []
    out = []
    for n, s in enumerate(d.toc()[:SECTIONS_MAX]):
        title = redact(s.title).strip()[:TITLE_MAX]
        anchor = s.anchor if title == s.title.strip()[:TITLE_MAX] else zk.slugify(title)   # âncora não vaza segredo
        b = s.bytes_in(d.body)
        out.append((n, anchor[:zk.ANCHOR_MAX], title or "?", s.level, b, zk.estimate_tokens(b)))
    return out


# Pastas de outros kinds: numa raiz extra (`docs`), `docs/adr` e `docs/runbooks` seguem como adr e runbook.
RESERVED = tuple(f"{rel_dir}/" for kind, rel_dir, _ in SOURCES if rel_dir and kind != "doc")


def _doc_entries(root: Path) -> tuple[Optional[list[tuple[str, Path]]], int]:
    """(entradas de .docs/ e das raízes extras de `.docs/zk.json`, ignorados). None = listagem falhou (não apagar
    nada deste kind)."""
    d = root / zk.DOCS_DIR
    if not d.is_dir() or not inside(root, d):
        return [], 0
    files, issues, _ = zk.walk_all(root)
    if any(i.code == "walk.unreadable" for i in issues):
        return None, 0
    skipped = sum(1 for i in issues if i.code in ("file.name", "file.symlink_outside", "walk.depth", "walk.symlink_dir"))
    files = [(rel, p) for rel, p in files if zk.in_docs_dir(rel) or not rel.startswith(RESERVED)]
    return files, skipped


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict, only: Optional[int] = None) -> CollectResult:
    """`only` = id de um projeto: usado logo após uma gravação, para o índice não esperar a coleta."""
    ts = iso(now)
    res = CollectResult()
    for r in projects_with_path(conn):
        if only is not None and r["id"] != only:
            continue
        root = project_dir(r["local_path"])
        if root is None:
            continue
        seen: dict[str, set[str]] = {}        # kind -> paths vistos; só kinds cuja listagem funcionou
        skipped = 0
        # .docs/ só é tocado se a leitura do zk E a listagem deram certo: falha passageira não esvazia o índice
        # (nem os ids, nem o mapa de seções da coleta anterior).
        corpus: Optional[zk.Corpus] = None
        try:
            corpus = zk.scan(root)
        except Exception as exc:
            res.warnings.append(f"{r['slug']}: zk falhou ({type(exc).__name__}); .docs mantido da coleta anterior")
        entries, sk = _doc_entries(root)
        if entries is None:
            res.warnings.append(f"{r['slug']}: .docs ilegível; mantido da coleta anterior")
        docs_ok = corpus is not None and entries is not None
        issues = _issues_by_path(corpus) if docs_ok else {}
        if docs_ok:
            skipped += sk
            # ids mudam de arquivo entre coletas: solta todos antes, o índice único volta no upsert
            conn.execute("UPDATE knowledge_docs SET doc_id = NULL WHERE project_id = ? AND kind = 'doc'", (r["id"],))
        for kind, rel_dir, accept in SOURCES:
            if kind == "doc":
                if not docs_ok:
                    continue                    # sem entrada em `seen`: nada deste kind é apagado
                listing = [(rel, p) for rel, p in entries if accept(rel)]
            else:
                d = root / rel_dir if rel_dir else root
                if rel_dir and (not d.is_dir() or not inside(root, d)):
                    seen.setdefault(kind, set())        # ausente ou symlink para fora: nada deste kind aqui
                    continue
                try:
                    names = sorted(e.name for e in os.scandir(d) if accept(e.name))[:MAX_FILES]
                except OSError:
                    res.warnings.append(f"{r['slug']}: {rel_dir or 'raiz'} ilegível")
                    continue
                listing = [(f"{rel_dir}/{n}" if rel_dir else n, d / n) for n in names]
            paths = seen.setdefault(kind, set())
            for rel, entry in listing[:MAX_FILES]:
                if CTRL_RE.search(rel) or len(rel) > PATH_MAX:
                    skipped += 1
                    continue
                got = read_utf8(root, entry)
                if got is None:
                    skipped += 1
                    continue
                text, st = got
                node = _node_fields(corpus, rel) if kind == "doc" else None
                title = node["title"] if node and node["title"] else extract_title(text, os.path.splitext(os.path.basename(rel))[0])
                f = node or {}
                doc_issues = issues.get(rel) if kind == "doc" else None
                sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
                conn.execute(
                    "INSERT INTO knowledge_docs (project_id, kind, path, title, mtime, size, seen_at, doc_id, doc_kind, "
                    "summary, tags_json, parent_id, status, updated, tokens, sha256, issues_json, child_order) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(project_id, path) DO UPDATE SET "
                    "kind=excluded.kind, title=excluded.title, mtime=excluded.mtime, size=excluded.size, "
                    "seen_at=excluded.seen_at, doc_id=excluded.doc_id, doc_kind=excluded.doc_kind, "
                    "summary=excluded.summary, tags_json=excluded.tags_json, parent_id=excluded.parent_id, "
                    "status=excluded.status, updated=excluded.updated, tokens=excluded.tokens, sha256=excluded.sha256, "
                    "issues_json=excluded.issues_json, child_order=excluded.child_order",
                    (r["id"], kind, rel, title, _mtime(st), st.st_size, ts, f.get("doc_id"), f.get("doc_kind"),
                     f.get("summary"), f.get("tags_json"), f.get("parent_id"), f.get("status"), f.get("updated"),
                     zk.estimate_tokens(st.st_size), sha, json.dumps(doc_issues, ensure_ascii=False) if doc_issues else None,
                     f.get("child_order")))
                row_id = conn.execute("SELECT id FROM knowledge_docs WHERE project_id = ? AND path = ?",
                                      (r["id"], rel)).fetchone()["id"]
                conn.execute("DELETE FROM knowledge_sections WHERE doc_row_id = ?", (row_id,))
                if kind == "doc":
                    conn.executemany(
                        "INSERT INTO knowledge_sections (doc_row_id, ord, anchor, title, level, bytes, tokens) "
                        "VALUES (?,?,?,?,?,?,?)", [(row_id, *s) for s in _sections(corpus, rel)])
                paths.add(rel)
                res.items += 1
        # remove do índice o que sumiu do disco (por kind com listagem completa)
        for kind, paths in seen.items():
            rows = conn.execute("SELECT id, path FROM knowledge_docs WHERE project_id = ? AND kind = ?",
                                (r["id"], kind)).fetchall()
            for row in rows:
                if row["path"] not in paths:
                    conn.execute("DELETE FROM knowledge_docs WHERE id = ?", (row["id"],))
        if skipped:
            res.warnings.append(f"{r['slug']}: {skipped} arquivo(s) de conhecimento ignorado(s)")
        nerr = sum(1 for lst in issues.values() for i in lst if i["level"] == "error")
        if nerr:
            res.warnings.append(f"{r['slug']}: {nerr} erro(s) de conhecimento (rode 'zk validate' no repositório)")
    conn.commit()
    res.warnings = res.warnings[:20]
    return res


def refresh_project(conn: sqlite3.Connection, project_id: Optional[int], now: datetime) -> str:
    """Atualiza o índice de um projeto sem nunca derrubar quem gravou; a coleta periódica continua valendo."""
    if project_id is None:
        return ""
    try:
        run(conn, now=now, sources={}, only=project_id)
    except Exception as exc:  # noqa: BLE001
        if conn.in_transaction:
            conn.rollback()
        return f"índice não atualizado agora ({type(exc).__name__}); fica para a coleta"
    return ""


def changed_projects(conn: sqlite3.Connection) -> list[int]:
    """Projetos cujo `.docs/` mudou depois da última indexação (agente, terminal, git pull). Só olha datas e
    existência, para caber no ciclo de um minuto; a coleta completa continua conferindo o resto."""
    changed: list[int] = []
    for r in projects_with_path(conn):
        root = project_dir(r["local_path"])
        if root is None:
            continue
        rows = conn.execute("SELECT path, seen_at FROM knowledge_docs WHERE project_id = ? AND kind = 'doc'",
                            (r["id"],)).fetchall()
        seen = max((row["seen_at"] or "" for row in rows), default="")
        try:
            entries, _ = _doc_entries(root)
            if entries is None:
                continue
            present = {rel for rel, _p in entries}
            if any(row["path"] not in present for row in rows) or any((_mtime(p.stat()) or "") >= seen for _r, p in entries):
                changed.append(r["id"])
        except OSError:
            continue
    return changed
