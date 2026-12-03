"""Registro e descoberta de bancos SQLite. CLI: `python -m server.dbreg {scan|add|list|remove}`.

- `scan [raiz ...]`: só LISTA candidatos (`*.db`, `*.sqlite`, `*.sqlite3` com cabeçalho SQLite). Nunca grava.
  Ignora pastas de artefato (.wrangler, .mypy_cache, node_modules, backups, .git, ...) e symlinks (arquivo
  ou pasta; não segue link, então não há laço nem fuga da raiz).
- `add`/`remove`/`list`: operam em `databases` (banco do cockpit). O registro é curado; nada é auto-registrado.

A validação do caminho (`validate_sqlite_path`) é a mesma da API: absoluto, sem NUL, sem `..`, arquivo
regular (não FIFO, não symlink) com o cabeçalho `SQLite format 3\\0` no momento do registro.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import stat
import sys
from typing import Optional

from server.collectors.sqlite import has_sqlite_header, valid_path
from server.db import connect

SUFFIXES = (".db", ".sqlite", ".sqlite3")
IGNORE_DIRS = frozenset({".wrangler", ".mypy_cache", "node_modules", "backups", ".git", ".turbo", "dist", "venv",
                         ".venv", "__pycache__", ".pytest_cache", ".cache", ".tox", ".ruff_cache", ".next"})
DEFAULT_ROOTS = ("/data/git/z-one",)
PROJECTS_ROOT = "/data/git/z-one"
MAX_ENTRIES = 500_000
ENGINES = ("sqlite", "d1", "convex", "supabase", "postgres", "outro")
SCOPES = ("production", "staging", "local", "dev", "test")
ROLES = ("app", "queue", "cache", "analytics", "auth")


class RegError(ValueError):
    """Pedido recusado; a mensagem vai para o usuário (CLI) ou vira 4xx (API)."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def validate_sqlite_path(path: object, allow_unreadable: bool = False) -> str:
    """Caminho normalizado de um banco SQLite registrável; levanta RegError se não servir."""
    why = valid_path(path)
    if why:
        raise RegError(why)
    assert isinstance(path, str)
    if re.search(r"[\x00-\x1f\x7f]", path):
        raise RegError("caminho com caracteres de controle")
    if len(path) > 1024:
        raise RegError("caminho longo demais")
    norm = os.path.normpath(path)
    try:
        st = os.lstat(norm)
    except FileNotFoundError:
        raise RegError("arquivo não existe") from None
    except PermissionError:
        if allow_unreadable:
            # Só metadados: o zcockpit não precisa (nem deve) ter acesso à pasta; o retrato do host,
            # feito pelo root, confere existência, tamanho e mtime.
            return norm
        raise RegError("arquivo ilegível (PermissionError)") from None
    except OSError as exc:
        raise RegError(f"arquivo ilegível ({type(exc).__name__})") from None
    if stat.S_ISLNK(st.st_mode):
        raise RegError("symlink não aceito; registre o arquivo real")
    if not stat.S_ISREG(st.st_mode):
        raise RegError("não é arquivo regular")
    # Arquivo de 0 bytes é aceito: aparece como 'vazio, candidato a limpeza' (decisão do Hil: é bom saber
    # que existe). Fora isso, exige o cabeçalho SQLite.
    if st.st_size > 0 and not has_sqlite_header(norm):
        raise RegError("não é um banco SQLite (cabeçalho 'SQLite format 3' ausente)")
    return norm


def suggest_project(path: str) -> Optional[str]:
    prefix = PROJECTS_ROOT.rstrip("/") + "/"
    if path.startswith(prefix):
        slug = path[len(prefix):].split("/", 1)[0]
        return slug or None
    return None


def scan(roots: list[str]) -> list[dict]:
    """Candidatos sob as raízes. Só lê metadados e 16 bytes de cabeçalho; nunca grava."""
    found: dict[str, dict] = {}
    seen = 0
    for root in roots:
        if valid_path(root) or not os.path.isdir(root):
            raise RegError(f"raiz inválida: {root!r} (precisa ser uma pasta com caminho absoluto, sem '..')")
        real_root = os.path.realpath(root)
        for dirpath, dirnames, filenames in os.walk(real_root, followlinks=False):
            dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS and not os.path.islink(os.path.join(dirpath, d))]
            for name in filenames:
                seen += 1
                if seen > MAX_ENTRIES:
                    raise RegError("varredura interrompida: arquivos demais")
                if not name.lower().endswith(SUFFIXES):
                    continue
                full = os.path.join(dirpath, name)
                try:
                    st = os.lstat(full)
                except OSError:
                    continue
                if not stat.S_ISREG(st.st_mode) or not has_sqlite_header(full):
                    continue
                found[full] = {"path": full, "size_bytes": st.st_size, "suggested_project": suggest_project(full)}
    return sorted(found.values(), key=lambda c: c["path"])


def add_database(conn: sqlite3.Connection, *, path: Optional[str], engine: str = "sqlite", label: Optional[str] = None,
                 project: Optional[str] = None, scope: str = "local", role: Optional[str] = None,
                 critical: bool = False, budget_mb: Optional[int] = None, monitor: str = "full") -> dict:
    if monitor not in ("full", "metadata"):
        raise RegError("monitor deve ser full ou metadata")
    if engine not in ENGINES or scope not in SCOPES or (role is not None and role not in ROLES):
        raise RegError("engine, scope ou role fora da lista")
    if budget_mb is not None and not (1 <= budget_mb <= 10_000_000):
        raise RegError("budget_mb fora da faixa (1 a 10000000)")
    if engine == "sqlite":
        norm = validate_sqlite_path(path, allow_unreadable=(monitor == "metadata"))
    else:
        if path:
            raise RegError("só banco sqlite tem caminho; os outros motores aparecem como 'não monitorado'")
        norm = None
        if not label:
            raise RegError("informe --label para motor que não é sqlite")
    label = (label or os.path.basename(norm or "")).strip()
    if not label or len(label) > 80 or re.search(r"[\x00-\x1f\x7f]", label):
        raise RegError("label vazio, longo demais (80) ou com caracteres de controle")
    project_id = None
    if project:
        row = conn.execute("SELECT id FROM projects WHERE slug = ?", (project,)).fetchone()
        if row is None:
            raise RegError("projeto não encontrado", 404)
        project_id = row["id"]
    try:
        cur = conn.execute(
            "INSERT INTO databases (project_id, label, engine, scope, path, role, critical, budget_mb, monitor) "
            "VALUES (?,?,?,?,?,?,?,?,?)", (project_id, label, engine, scope, norm, role, 1 if critical else 0, budget_mb,
                                         monitor))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise RegError("banco já registrado (mesmo caminho)", 409) from None
    return {"id": cur.lastrowid, "label": label, "engine": engine, "scope": scope, "path": norm, "project": project,
            "role": role, "critical": bool(critical), "budget_mb": budget_mb, "monitor": monitor}


def remove_database(conn: sqlite3.Connection, db_id: int) -> bool:
    cur = conn.execute("DELETE FROM databases WHERE id = ?", (db_id,))
    conn.commit()
    return cur.rowcount == 1


def list_databases(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT d.id, d.label, d.engine, d.scope, d.role, d.critical, d.budget_mb, d.monitor, d.path, p.slug project "
                        "FROM databases d LEFT JOIN projects p ON p.id = d.project_id ORDER BY d.id").fetchall()
    return [{**dict(r), "critical": bool(r["critical"])} for r in rows]


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m server.dbreg", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("scan", help="lista candidatos; nunca grava")
    sp.add_argument("roots", nargs="*")
    sp.add_argument("--json", action="store_true")
    sa = sub.add_parser("add", help="registra um banco")
    sa.add_argument("path", nargs="?")
    sa.add_argument("--engine", default="sqlite", choices=ENGINES)
    sa.add_argument("--project")
    sa.add_argument("--label")
    sa.add_argument("--scope", default="local", choices=SCOPES)
    sa.add_argument("--role", choices=ROLES)
    sa.add_argument("--critical", action="store_true")
    sa.add_argument("--budget-mb", type=int)
    sa.add_argument("--metadata-only", action="store_true",
                    help="só tamanho e última escrita; nunca abre o banco (para bancos sensíveis)")
    sub.add_parser("list", help="lista o registro")
    sr = sub.add_parser("remove", help="remove do registro (não toca no arquivo)")
    sr.add_argument("id", type=int)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "scan":
            cands = scan(args.roots or list(DEFAULT_ROOTS))
            if args.json:
                print(json.dumps(cands, ensure_ascii=False))
            else:
                for c in cands:
                    print(f"{c['path']}\t{c['size_bytes']}\t{c['suggested_project'] or '-'}")
                print(f"{len(cands)} candidato(s); nada foi gravado.", file=sys.stderr)
            return 0
        conn = connect()
        try:
            if args.cmd == "add":
                print(json.dumps(add_database(conn, path=args.path, engine=args.engine, label=args.label,
                                              project=args.project, scope=args.scope, role=args.role,
                                              critical=args.critical, budget_mb=args.budget_mb,
                                              monitor="metadata" if args.metadata_only else "full"), ensure_ascii=False))
            elif args.cmd == "list":
                for d in list_databases(conn):
                    print(json.dumps(d, ensure_ascii=False))
            else:
                if not remove_database(conn, args.id):
                    print("banco não encontrado", file=sys.stderr)
                    return 1
                print(f"removido {args.id}")
        finally:
            conn.close()
    except RegError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
