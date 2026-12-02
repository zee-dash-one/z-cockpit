"""Coletor knowledge: índice de metadados de ADRs, `.docs/` e runbooks de cada projeto.

Fontes por projeto (`project_access.local_path`):
- adr:     docs/adr/*.md
- doc:     .docs/*.md
- runbook: docs/runbooks/*.md e RUNBOOK*.md na raiz

Só metadados (título, mtime, tamanho): o conteúdo nunca é guardado. Mesmas defesas do coletor todo:
não segue symlink que sai do projeto, ignora arquivo acima de 1 MB, fora de UTF-8 ou que não é regular
(FIFO, device), e usa só caminho relativo. Upsert por (project_id, path); arquivo que sumiu do disco
sai do índice (só quando a listagem da pasta funcionou, para uma falha passageira não esvaziar o índice).
"""

from __future__ import annotations

import os
import re
import sqlite3
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from server.collectors import CollectResult, iso
from server.collectors._util import MAX_FILE, inside, project_dir, projects_with_path, redact

TITLE_MAX = 200
MAX_FILES = 1000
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


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    ts = iso(now)
    res = CollectResult()
    for r in projects_with_path(conn):
        root = project_dir(r["local_path"])
        if root is None:
            continue
        seen: dict[str, set[str]] = {}        # kind -> paths vistos; só kinds cuja listagem funcionou
        skipped = 0
        for kind, rel_dir, accept in SOURCES:
            d = root / rel_dir if rel_dir else root
            if rel_dir and (not d.is_dir() or not inside(root, d)):
                seen.setdefault(kind, set())        # ausente ou symlink para fora: nada deste kind aqui
                continue
            try:
                names = sorted(e.name for e in os.scandir(d) if accept(e.name))[:MAX_FILES]
            except OSError:
                res.warnings.append(f"{r['slug']}: {rel_dir or 'raiz'} ilegível")
                continue
            paths = seen.setdefault(kind, set())
            for name in names:
                rel = f"{rel_dir}/{name}" if rel_dir else name
                if CTRL_RE.search(name) or len(rel) > PATH_MAX:
                    skipped += 1
                    continue
                got = read_utf8(root, d / name)
                if got is None:
                    skipped += 1
                    continue
                text, st = got
                title = extract_title(text, os.path.splitext(name)[0])
                conn.execute(
                    "INSERT INTO knowledge_docs (project_id, kind, path, title, mtime, size, seen_at) "
                    "VALUES (?,?,?,?,?,?,?) ON CONFLICT(project_id, path) DO UPDATE SET kind=excluded.kind, "
                    "title=excluded.title, mtime=excluded.mtime, size=excluded.size, seen_at=excluded.seen_at",
                    (r["id"], kind, rel, title, _mtime(st), st.st_size, ts))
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
    conn.commit()
    res.warnings = res.warnings[:20]
    return res
