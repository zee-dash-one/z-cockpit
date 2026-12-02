"""Coletor de notificações: contagem e última notificação do `notifications.db`, só leitura.

Abre em `file:...?mode=ro` com `PRAGMA query_only=1`; arquivo ausente, ilegível ou corrompido = `unavailable`.
Só lê id, data, nome e estado (nunca o corpo da mensagem).
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from urllib.parse import quote

from server.collectors import CollectResult, clip
from server.config import notifications_db


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    path = sources["notifications_db"] if "notifications_db" in sources else notifications_db()
    if not path:
        return CollectResult(status="unavailable", error="COCKPIT_NOTIFICATIONS_DB não configurado")
    if not os.path.isfile(path) or not os.access(path, os.R_OK):
        return CollectResult(status="unavailable", error="notifications.db ausente ou ilegível")
    ro = None
    try:
        ro = sqlite3.connect(f"file:{quote(os.path.abspath(path))}?mode=ro", uri=True, timeout=2)
        ro.execute("PRAGMA query_only = 1")
        count = ro.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]
        last = ro.execute(
            "SELECT id, created_at, name, state FROM notifications ORDER BY id DESC LIMIT 1"
        ).fetchone()
        try:
            unread = ro.execute(
                "SELECT COUNT(*) FROM notifications WHERE read_at IS NULL AND hidden_at IS NULL"
            ).fetchone()[0]
        except sqlite3.Error:
            unread = None
    except sqlite3.Error as exc:
        return CollectResult(status="unavailable", error=f"notifications.db ilegível ({type(exc).__name__})")
    finally:
        if ro is not None:
            ro.close()
    detail = {"count": int(count), "unread": unread,
              "last": None if last is None else {
                  "id": last[0], "created_at": clip(last[1], 40), "name": clip(last[2] or "", 80),
                  "state": clip(last[3] or "", 20)}}
    return CollectResult(items=int(count), detail=detail)
