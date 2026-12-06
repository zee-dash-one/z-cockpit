"""Conhecimento em níveis (leitura). Desenho em .docs/conhecimento.md (id `cockpit.conhecimento`).

- GET /api/knowledge: índice plano de ADRs, `.docs/` e runbooks (rota antiga; ganhou os campos do front matter).
- GET /api/knowledge/tree: árvore dos nós (`parent`) por projeto, com tokens; `depth` corta a descida.
- GET /api/knowledge/search: busca por texto, tag, kind e status. O catálogo também considera a automação ao vivo.
- GET /api/knowledge/automation: inventário consultável de rotinas e scripts.
- GET /api/knowledge/doc/{id}?project=&section=&toc=: um nó inteiro, uma seção ou só o mapa de seções.
- GET /api/knowledge/doc?project=&path=&section=&toc=: o mesmo por caminho (docs legados, ADRs e runbooks).

Nenhuma rota escreve. O índice e a árvore usam o cache do coletor. A consulta de automação lê também a
configuração dos alvos do runner. Para as rotas `doc` (ver .docs/conhecimento/decisoes.md), o caminho vem da linha do
índice, nunca do cliente; é recusado se for absoluto, tiver `..` ou sair do projeto depois de resolvido; o arquivo
precisa ser regular, até 256 KB e UTF-8. Se o front matter relido não tiver o id pedido: 409 (índice desatualizado).
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import PurePosixPath
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from server import derive, script_catalog
from server.collectors import iso
from server.collectors._util import project_dir
from server.deps import get_conn, project_row
from zk import core as zk

router = APIRouter(prefix="/api/knowledge", tags=["conhecimento"])

CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
SLUG = r"^[a-z0-9][a-z0-9._-]{0,63}$"
ID_PATTERN = r"^[a-z0-9]+(?:[.-][a-z0-9]+)*$"
SEARCH_ROWS = 5000
TREE_DEPTH_MAX = 12

DocKind = Literal["index", "guide", "reference", "decision", "runbook", "plan"]
DocStatus = Literal["draft", "stable", "deprecated"]


def _like_escape(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _tags(raw: Optional[str]) -> list[str]:
    try:
        v = json.loads(raw) if raw else []
    except ValueError:
        return []
    return [t for t in v if isinstance(t, str)] if isinstance(v, list) else []


def _issues(raw: Optional[str]) -> list[dict]:
    try:
        v = json.loads(raw) if raw else []
    except ValueError:
        return []
    return v if isinstance(v, list) else []


def _no_ctrl(value: Optional[str], what: str) -> None:
    if value and CTRL_RE.search(value):
        raise HTTPException(status_code=422, detail=f"{what} com caracteres de controle")


# ---------------------------------------------------------------- índice plano (rota antiga)

@router.get("", summary="Índice de ADRs, .docs e runbooks (só metadados)")
def knowledge(project: Optional[str] = Query(default=None, pattern=SLUG),
              kind: Optional[Literal["adr", "doc", "runbook"]] = None,
              q: Optional[str] = Query(default=None, max_length=100),
              limit: int = Query(default=200, ge=1, le=500),
              conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    where, args = [], []
    if project:
        where.append("k.project_id = ?")
        args.append(project_row(conn, project)["id"])
    if kind:
        where.append("k.kind = ?")
        args.append(kind)
    _no_ctrl(q, "busca")
    if q and q.strip():
        like = f"%{_like_escape(q.strip())}%"
        where.append("(k.title LIKE ? ESCAPE '\\' OR k.summary LIKE ? ESCAPE '\\' OR k.doc_id LIKE ? ESCAPE '\\')")
        args.extend([like, like, like])
    sql = ("SELECT p.slug project, k.kind, k.path, k.title, k.mtime, k.size, k.seen_at, k.doc_id, k.doc_kind, "
           "k.summary, k.tags_json, k.parent_id, k.status, k.updated, k.tokens FROM knowledge_docs k "
           "JOIN projects p ON p.id = k.project_id" + (" WHERE " + " AND ".join(where) if where else "") +
           " ORDER BY p.slug, k.kind, k.path LIMIT ?")
    docs = []
    for r in conn.execute(sql, (*args, limit)).fetchall():
        d = dict(r)
        d["tags"] = _tags(d.pop("tags_json"))
        d["parent"] = d.pop("parent_id")
        docs.append(d)
    return {"sampled_at": iso(derive._utcnow()), "count": len(docs), "docs": docs}


# ---------------------------------------------------------------- árvore

def _node(r: sqlite3.Row) -> dict:
    return {"id": r["doc_id"], "path": r["path"], "title": r["title"], "summary": r["summary"], "kind": r["doc_kind"],
            "status": r["status"], "tags": _tags(r["tags_json"]), "updated": r["updated"], "bytes": r["size"],
            "tokens": r["tokens"], "issues": len(_issues(r["issues_json"]))}


def _project_tree(rows: list[sqlite3.Row], depth: int) -> dict:
    nodes = {r["doc_id"]: r for r in rows if r["doc_id"]}
    kids: dict[str, list[sqlite3.Row]] = {}
    for r in nodes.values():
        if r["parent_id"] and r["parent_id"] in nodes and r["parent_id"] != r["doc_id"]:
            kids.setdefault(r["parent_id"], []).append(r)
    for lst in kids.values():
        lst.sort(key=lambda x: (x["child_order"] if x["child_order"] is not None else 10**6, x["doc_id"]))
    root = next((r for r in nodes.values() if r["path"] == f"{zk.DOCS_DIR}/{zk.ROOT_FILE}" and not r["parent_id"]), None)
    placed: set[str] = set()

    def build(r: sqlite3.Row, level: int) -> dict:
        placed.add(r["doc_id"])
        n = _node(r)
        children = [c for c in kids.get(r["doc_id"], []) if c["doc_id"] not in placed]
        n["children_count"] = len(children)
        n["children"] = [build(c, level + 1) for c in children] if level < depth else []
        if level >= depth:
            for c in children:                     # cortados pela profundidade: contam como alcançados
                _mark(c)
        return n

    def _mark(r: sqlite3.Row) -> None:
        if r["doc_id"] in placed:
            return
        placed.add(r["doc_id"])
        for c in kids.get(r["doc_id"], []):
            _mark(c)

    tree = build(root, 0) if root is not None else None
    orphans = [_node(r) for r in sorted(nodes.values(), key=lambda x: x["doc_id"]) if r["doc_id"] not in placed]
    legacy = [{"path": r["path"], "title": r["title"], "bytes": r["size"], "tokens": r["tokens"]}
              for r in sorted(rows, key=lambda x: x["path"]) if not r["doc_id"]]
    return {"root": tree, "orphans": orphans, "legacy": legacy, "count": len(nodes),
            "tokens_total": sum(r["tokens"] or 0 for r in nodes.values())}


@router.get("/tree", summary="Árvore dos nós de conhecimento por projeto (com tokens)")
def tree(project: Optional[str] = Query(default=None, pattern=SLUG),
         depth: int = Query(default=TREE_DEPTH_MAX, ge=0, le=TREE_DEPTH_MAX),
         conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    where, args = ["k.kind = 'doc'"], []
    if project:
        where.append("k.project_id = ?")
        args.append(project_row(conn, project)["id"])
    rows = conn.execute("SELECT p.slug project, k.* FROM knowledge_docs k JOIN projects p ON p.id = k.project_id "
                        "WHERE " + " AND ".join(where) + " ORDER BY p.slug, k.path LIMIT ?",
                        (*args, SEARCH_ROWS)).fetchall()
    by_project: dict[str, list[sqlite3.Row]] = {}
    for r in rows:
        by_project.setdefault(r["project"], []).append(r)
    return {"sampled_at": iso(derive._utcnow()),
            "projects": [{"project": slug, **_project_tree(lst, depth)} for slug, lst in sorted(by_project.items())]}


# ---------------------------------------------------------------- busca

@router.get("/automation", summary="Consultar rotinas e scripts por nome, caminho ou projeto")
def automation(q: str = Query(default="", max_length=100),
               conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    _no_ctrl(q, "busca")
    return script_catalog.inventory(conn, q)


@router.get("/search", summary="Busca nos nós (texto sem acento, tags, kind, status), com tokens por resultado")
def search(q: Optional[str] = Query(default=None, max_length=100),
           tag: Optional[list[str]] = Query(default=None),
           project: Optional[str] = Query(default=None, pattern=SLUG),
           kind: Optional[DocKind] = None,
           status: Optional[DocStatus] = None,
           limit: int = Query(default=50, ge=1, le=200),
           conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    _no_ctrl(q, "busca")
    tags = tag or []
    if len(tags) > zk.TAGS_MAX or any(not zk.TAG_RE.match(t) for t in tags):
        raise HTTPException(status_code=422, detail=f"tag: até {zk.TAGS_MAX}, minúsculas, dígitos e '-'")
    where, args = ["k.kind = 'doc'"], []
    if project:
        where.append("k.project_id = ?")
        args.append(project_row(conn, project)["id"])
    rows = conn.execute("SELECT p.slug project, k.* FROM knowledge_docs k JOIN projects p ON p.id = k.project_id "
                        "WHERE " + " AND ".join(where) + " ORDER BY p.slug, k.path LIMIT ?",
                        (*args, SEARCH_ROWS)).fetchall()
    secs: dict[int, list[sqlite3.Row]] = {}
    if rows and q and q.strip():
        ids = [r["id"] for r in rows]
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            for s in conn.execute(f"SELECT doc_row_id, anchor, title, level, tokens FROM knowledge_sections "
                                  f"WHERE doc_row_id IN ({','.join('?' * len(chunk))}) ORDER BY doc_row_id, ord", chunk):
                secs.setdefault(s["doc_row_id"], []).append(s)
    terms = [zk.norm_text(t) for t in (q or "").split() if t.strip()]
    results = []
    for r in rows:
        dtags = _tags(r["tags_json"])
        if tags and not all(t in dtags for t in tags):
            continue
        if kind and r["doc_kind"] != kind:
            continue
        if status and r["status"] != status:
            continue
        hit_secs: list[sqlite3.Row] = []
        score = 0
        if terms:
            head = zk.norm_text(" ".join([r["doc_id"] or "", r["title"] or "", r["path"]]))
            rest = zk.norm_text(" ".join([r["summary"] or "", " ".join(dtags)]))
            doc_match = all(t in head or t in rest for t in terms)
            for s in secs.get(r["id"], []):
                st = zk.norm_text(f"{s['title']} {s['anchor']}")
                if any(t in st for t in terms) and all(t in st or t in head or t in rest for t in terms):
                    hit_secs.append(s)
            if not doc_match and not hit_secs:
                if r["doc_id"] != script_catalog.KNOWLEDGE_ID:
                    continue
                live = script_catalog.inventory(conn, q or "")
                if not live["routines"] and not live["scripts"]:
                    continue
            score = sum(3 if t in head else 1 for t in terms) if doc_match else 1
        results.append((score, r, hit_secs))
    results.sort(key=lambda x: (-x[0], x[1]["project"], x[1]["doc_id"] or "~" + x[1]["path"]))
    out = []
    for score, r, hit_secs in results[:limit]:
        out.append({"project": r["project"], "id": r["doc_id"], "path": r["path"], "title": r["title"],
                    "summary": r["summary"], "kind": r["doc_kind"], "status": r["status"], "tags": _tags(r["tags_json"]),
                    "parent": r["parent_id"], "bytes": r["size"], "tokens": r["tokens"], "score": score,
                    "sections": [{"anchor": s["anchor"], "title": s["title"], "level": s["level"],
                                  "tokens": s["tokens"]} for s in hit_secs[:5]]})
    return {"sampled_at": iso(derive._utcnow()), "count": len(out), "total": len(results), "results": out}


# ---------------------------------------------------------------- documento

def _safe_rel(rel: str) -> bool:
    if not rel or len(rel) > 300 or CTRL_RE.search(rel) or rel.startswith("/") or "\\" in rel:
        return False
    return ".." not in PurePosixPath(rel).parts


def _serve(conn: sqlite3.Connection, row: sqlite3.Row, *, want_id: Optional[str], section: Optional[str],
           toc_only: bool) -> dict:
    acc = conn.execute("SELECT local_path FROM project_access WHERE project_id = ?", (row["project_id"],)).fetchone()
    root = project_dir(acc["local_path"]) if acc else None
    if root is None:
        raise HTTPException(status_code=404, detail="repositório do projeto indisponível")
    rel = row["path"]
    if not _safe_rel(rel):
        raise HTTPException(status_code=409, detail="índice com caminho inválido: rode a coleta")
    data, err = zk.read_file(root, root / rel)
    if err == "file.too_big":
        raise HTTPException(status_code=409, detail=f"documento acima de {zk.MAX_DOC_BYTES} bytes: dividir em nós")
    if data is None:
        raise HTTPException(status_code=404, detail="arquivo ausente ou recusado (symlink para fora, especial)")
    try:
        doc = zk.parse_doc(rel, data)
    except UnicodeDecodeError:
        raise HTTPException(status_code=409, detail="arquivo não é UTF-8")
    if want_id is not None and doc.id != want_id:
        raise HTTPException(status_code=409, detail="índice desatualizado: o arquivo não tem mais este id; rode a coleta")
    content: Optional[str] = None
    if section:
        content = doc.section_text(section)
        if content is None:
            raise HTTPException(status_code=404, detail="seção não encontrada (veja `toc`)")
    elif not toc_only:
        content = doc.body.lstrip("\n")
    if toc_only:
        content = None
    m = doc.meta or {}
    cbytes = len(content.encode("utf-8")) if content else 0
    return {
        "project": row["project"], "id": doc.id if doc.meta_ok else None, "path": rel, "source": row["kind"],
        "writable": row["kind"] == "doc" and zk.in_docs_dir(rel),      # raiz extra: somente leitura
        "title": doc.title, "summary": m.get("summary"), "kind": m.get("kind"), "tags": list(m.get("tags") or []),
        "parent": m.get("parent") or None, "status": m.get("status"), "updated": m.get("updated"),
        "bytes": doc.nbytes, "tokens": doc.tokens, "sha256": doc.sha256, "mtime": row["mtime"],
        "indexed_at": row["seen_at"], "stale_index": doc.sha256 != row["sha256"], "issues": _issues(row["issues_json"]),
        "toc": [{"anchor": s.anchor, "title": s.title, "level": s.level,
                 "tokens": zk.estimate_tokens(s.bytes_in(doc.body)), "summary": s.summary} for s in doc.toc()],
        "section": section, "content": content, "content_bytes": cbytes, "content_tokens": zk.estimate_tokens(cbytes),
    }


def _section_param(section: Optional[str]) -> Optional[str]:
    if section is None:
        return None
    _no_ctrl(section, "seção")
    return section


@router.get("/doc/{doc_id}", summary="Um nó por id: inteiro, uma seção (?section=) ou só o mapa (?toc=1)")
def doc_by_id(doc_id: str = Path(max_length=zk.ID_MAX, pattern=ID_PATTERN),
              project: str = Query(pattern=SLUG),
              section: Optional[str] = Query(default=None, max_length=zk.ANCHOR_MAX),
              toc: bool = False,
              conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    section = _section_param(section)
    pid = project_row(conn, project)["id"]
    row = conn.execute("SELECT p.slug project, k.* FROM knowledge_docs k JOIN projects p ON p.id = k.project_id "
                       "WHERE k.project_id = ? AND k.doc_id = ? AND k.kind = 'doc'", (pid, doc_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="nó não encontrado neste projeto")
    return _serve(conn, row, want_id=doc_id, section=section, toc_only=toc)


@router.get("/doc", summary="Um documento indexado por caminho (legado, ADR, runbook): inteiro, seção ou mapa")
def doc_by_path(project: str = Query(pattern=SLUG),
                path: str = Query(max_length=300),
                section: Optional[str] = Query(default=None, max_length=zk.ANCHOR_MAX),
                toc: bool = False,
                conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    section = _section_param(section)
    _no_ctrl(path, "caminho")
    pid = project_row(conn, project)["id"]
    row = conn.execute("SELECT p.slug project, k.* FROM knowledge_docs k JOIN projects p ON p.id = k.project_id "
                       "WHERE k.project_id = ? AND k.path = ?", (pid, path)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="documento não está no índice")
    return _serve(conn, row, want_id=None, section=section, toc_only=toc)
