"""Renomeia um projeto: identificador, nome, pasta e referências das tarefas, numa transação só.

Uso (como o dono do banco, depois de renomear a pasta):
  python -m server.project_rename <slug atual> <slug novo> --name "Nome" [--remote URL] [--apply]

Sem `--apply` só mostra o que mudaria. Textos livres, jobs e alertas antigos são história e ficam como estavam.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from typing import Optional

from server import scaffold
from server.db import connect

PROJECT_SLUG_MAX = 64


class RenameError(ValueError):
    pass


def rename_project(conn: sqlite3.Connection, old: str, new: str, *, name: Optional[str] = None,
                   remote: Optional[str] = None, actor: str = "cli", apply: bool = False) -> dict:
    """Troca o identificador do projeto `old` por `new`. A pasta nova já precisa existir. Levanta RenameError."""
    if len(new) > PROJECT_SLUG_MAX:
        raise RenameError("identificador novo longo demais")
    try:
        path = scaffold.project_dir(new)
    except ValueError as exc:
        raise RenameError(str(exc)) from None
    if not os.path.isdir(path):
        raise RenameError(f"a pasta {path} não existe")
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT id, name FROM projects WHERE slug = ?", (old,)).fetchone()
        if row is None:
            raise RenameError("projeto não encontrado")
        if conn.execute("SELECT 1 FROM projects WHERE slug = ?", (new,)).fetchone():
            raise RenameError("já existe um projeto com esse identificador")
        pid = row["id"]
        conn.execute("UPDATE projects SET slug = ?, name = ?, updated_at = datetime('now') WHERE id = ?",
                     (new, name or row["name"], pid))
        conn.execute("UPDATE project_access SET local_path = ?, git_remote = COALESCE(?, git_remote) WHERE project_id = ?",
                     (path, remote, pid))
        # `#` na comparação: `abc` não pode alcançar as tarefas de `abc-bots`
        refs = conn.execute("UPDATE task_events SET task_ref = ? || substr(task_ref, ?) WHERE substr(task_ref, 1, ?) = ?",
                            (new, len(old) + 1, len(old) + 1, old + "#")).rowcount
        base = os.path.dirname(path)
        before = f"{base}/{old}/"
        dbs = conn.execute("UPDATE databases SET path = ? || substr(path, ?), updated_at = datetime('now') "
                           "WHERE substr(path, 1, ?) = ?",
                           (f"{base}/{new}/", len(before) + 1, len(before), before)).rowcount
        out = {"project_id": pid, "slug": new, "name": name or row["name"], "local_path": path,
               "task_refs": refs, "databases": dbs, "applied": apply, "actor": actor}
        conn.execute("COMMIT" if apply else "ROLLBACK")
        return out
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def main() -> int:
    p = argparse.ArgumentParser(description="Renomeia um projeto do cockpit.")
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("--name")
    p.add_argument("--remote")
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    conn = connect()
    try:
        print(json.dumps(rename_project(conn, a.old, a.new, name=a.name, remote=a.remote, apply=a.apply), ensure_ascii=False))
    except RenameError as exc:
        print(f"erro: {exc}")
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
