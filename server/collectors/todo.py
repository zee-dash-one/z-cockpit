"""Coletor todo: conta `- [ ]` e `- [x]` em `.todo/*.md` de cada projeto.

Ignora caixas dentro de blocos cercados (``` ou ~~~), arquivo acima de 1 MB, symlink que sai da pasta
do projeto e arquivo que não é regular. Texto fora de UTF-8 é lido com substituição.
"""

from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime

from server.collectors import CollectResult, iso
from server.collectors._util import inside, project_dir, projects_with_path, read_inside

BOX_RE = re.compile(r"^\s*[-*+]\s+\[( |x|X)\]")
FENCE_RE = re.compile(r"^\s{0,3}(```|~~~)")
MAX_FILES = 500


def count_boxes(text: str) -> tuple[int, int]:
    open_n = done_n = 0
    fence = None
    for line in text.splitlines():
        m = FENCE_RE.match(line)
        if m:
            marker = m.group(1)
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
            continue
        if fence is not None:
            continue
        b = BOX_RE.match(line)
        if b:
            if b.group(1) == " ":
                open_n += 1
            else:
                done_n += 1
    return open_n, done_n


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    ts = iso(now)
    res = CollectResult()
    for r in projects_with_path(conn):
        root = project_dir(r["local_path"])
        todo_dir = root / ".todo" if root else None
        if root is None or not todo_dir.is_dir() or not inside(root, todo_dir):
            continue
        open_n = done_n = files = skipped = 0
        try:
            names = sorted(e.name for e in os.scandir(todo_dir) if e.name.endswith(".md"))[:MAX_FILES]
        except OSError:
            res.warnings.append(f"{r['slug']}: .todo ilegível")
            continue
        for name in names:
            text = read_inside(root, todo_dir / name)
            if text is None:
                skipped += 1
                continue
            o, d = count_boxes(text)
            open_n += o
            done_n += d
            files += 1
        conn.execute(
            "INSERT INTO todo_state (project_id, ts, open_count, done_count, files, skipped) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(project_id) DO UPDATE SET ts=excluded.ts, open_count=excluded.open_count, "
            "done_count=excluded.done_count, files=excluded.files, skipped=excluded.skipped",
            (r["id"], ts, open_n, done_n, files, skipped),
        )
        res.items += 1
        if skipped:
            res.warnings.append(f"{r['slug']}: {skipped} arquivo(s) .todo ignorado(s)")
    conn.commit()
    res.warnings = res.warnings[:20]
    return res
