"""Coletor de backups: mtime e tamanho dos arquivos em COCKPIT_BACKUP_DIR.

O serviço vem do nome (`z-cockpit-20261202.db` -> `z-cockpit`). Uma linha por arquivo em `backups`
(idempotente por serviço + instante + nome); serviço sem nenhum arquivo na pasta sai da tabela. Só lê metadados; symlink é ignorado.
"""

from __future__ import annotations

import os
import re
import sqlite3
import stat
from datetime import datetime, timezone

from server.collectors import CollectResult, iso
from server.config import backup_dir

MAX_FILES = 5000
SERVICE_RE = re.compile(r"[-_.]?(\d{8}|\d{4}-\d{2}-\d{2})([-_T.].*)?$")


def service_of(filename: str) -> str:
    stem = SERVICE_RE.sub("", filename)
    if not stem or stem == filename:
        stem = filename.split(".")[0]
    return (stem or "backup")[:80]


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    directory = sources["backup_dir"] if "backup_dir" in sources else backup_dir()
    if not directory:
        return CollectResult(status="unavailable", error="COCKPIT_BACKUP_DIR não configurado")
    res = CollectResult()
    try:
        entries = list(os.scandir(directory))[:MAX_FILES]
    except OSError as exc:
        return CollectResult(status="unavailable", error=f"pasta de backup ilegível ({type(exc).__name__})")
    present: set[str] = set()
    for e in entries:
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        ts = iso(datetime.fromtimestamp(st.st_mtime, tz=timezone.utc))
        service = service_of(e.name)
        present.add(service)
        if not conn.execute("SELECT 1 FROM backups WHERE service=? AND ts=? AND path=?",
                            (service, ts, e.name)).fetchone():
            conn.execute("INSERT INTO backups (service, ts, path, size, ok) VALUES (?,?,?,?,?)",
                         (service, ts, e.name, st.st_size, 1 if st.st_size > 0 else 0))
        res.items += 1
    if present:
        # Serviço cujos arquivos sumiram da pasta (movidos ou apagados à mão) não pode alertar "backup
        # atrasado" para sempre. Pasta vazia ou ilegível não apaga nada: pode ser montagem caída.
        marks = ",".join("?" for _ in present)
        conn.execute(f"DELETE FROM backups WHERE service NOT IN ({marks})", tuple(present))
    conn.commit()
    return res
