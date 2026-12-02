"""Coletor adr: indexa `docs/adr/*.md` de cada projeto em `decisions` (upsert por project_id + path).

Título = primeiro `# ` do arquivo (sem título: nome do arquivo), limitado a 200 caracteres.
Nunca remove linhas: ADR apagado do repo continua indexado até a tarefa 08 decidir o contrário.
"""

from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime, timezone

from server.collectors import CollectResult
from server.collectors._util import inside, project_dir, projects_with_path, read_inside

TITLE_MAX = 200
MAX_FILES = 1000
TITLE_RE = re.compile(r"^#[ \t]+(.+?)\s*#*\s*$")


def extract_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        m = TITLE_RE.match(line.rstrip())
        if m and m.group(1).strip():
            return m.group(1).strip()[:TITLE_MAX]
    return fallback[:TITLE_MAX]


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    res = CollectResult()
    for r in projects_with_path(conn):
        root = project_dir(r["local_path"])
        adr_dir = root / "docs" / "adr" if root else None
        if root is None or not adr_dir.is_dir() or not inside(root, adr_dir):
            continue
        try:
            names = sorted(e.name for e in os.scandir(adr_dir) if e.name.endswith(".md"))[:MAX_FILES]
        except OSError:
            res.warnings.append(f"{r['slug']}: docs/adr ilegível")
            continue
        for name in names:
            path = adr_dir / name
            text = read_inside(root, path)
            if text is None:
                res.warnings.append(f"{r['slug']}: ADR ignorado ({name[:60]})")
                continue
            title = extract_title(text, os.path.splitext(name)[0])
            try:
                decided = datetime.fromtimestamp(os.stat(path).st_mtime, tz=timezone.utc).strftime("%Y-%m-%d")
            except OSError:
                decided = None
            conn.execute(
                "INSERT INTO decisions (project_id, path, title, decided_at) VALUES (?,?,?,?) "
                "ON CONFLICT(project_id, path) DO UPDATE SET title = excluded.title",
                (r["id"], f"docs/adr/{name}", title, decided),
            )
            res.items += 1
    conn.commit()
    res.warnings = res.warnings[:20]
    return res
