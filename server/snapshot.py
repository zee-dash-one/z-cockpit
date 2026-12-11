"""`snapshot.json`: retrato estático do painel Hoje, servido pelo nginx quando a API está fora.

Gravado ao fim de cada ciclo do `z-cockpit-collect.timer` no diretório publicado (`COCKPIT_WWW`,
padrão `/opt/data/z-cockpit/www`). O conteúdo é o mesmo de `/api/today` (fonte única: server/today.py)
mais o `sampled_at` do próprio arquivo. A escrita é atômica: o nginx nunca lê um arquivo pela metade.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from datetime import datetime
from typing import Optional

from server import today
from server.config import www_dir

SNAPSHOT_NAME = "snapshot.json"


def snapshot_path(directory: Optional[str] = None) -> str:
    return os.path.join(directory or www_dir(), SNAPSHOT_NAME)


def build_payload(conn: sqlite3.Connection, now: Optional[datetime] = None) -> dict:
    """O JSON do snapshot: o painel Hoje inteiro, com o horário da amostra no topo e dentro."""
    panel = today.build_today(conn, now)
    return {"sampled_at": panel["sampled_at"], "today": panel}


def write_snapshot(conn: sqlite3.Connection, now: Optional[datetime] = None,
                   directory: Optional[str] = None, path: Optional[str] = None) -> str:
    """Grava o snapshot de forma atômica e devolve o caminho final.

    Não cria o diretório: sem a pasta publicada (erro de instalação), a falha sobe e o ciclo
    registra `failed` em vez de inventar um caminho. Nunca sobrescreve nada além do snapshot.
    """
    dest = path or snapshot_path(directory)
    data = (json.dumps(build_payload(conn, now), ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    folder = os.path.dirname(dest) or "."
    fd, tmp = tempfile.mkstemp(prefix=".snapshot.", dir=folder)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return dest
