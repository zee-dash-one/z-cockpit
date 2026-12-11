"""Leitura das linhas de um banco SQLite registrado, para a tela Bancos (pedido do Hil, 11/12/2026).

Só leitura, pelo único ponto de abertura do coletor (`open_ro`). Colunas de segredo saem mascaradas e ficam fora do
filtro e da ordenação (senão o filtro revelaria o valor caractere a caractere). Consulta longa é interrompida, para não
segurar a trava de leitura de um banco em uso.
"""

from __future__ import annotations

import re
import sqlite3
import time
from contextlib import contextmanager
from typing import Optional

from server.collectors import sqlite as sq

MASK = "••••"
SECRET = re.compile(r"passw|senha|secret|token|totp|api_?key|private_?key|_key_enc|cipher|encrypted|credential|cookie|salt|pin_hash", re.I)
QUERY_SECONDS = 2.0
CELL_CHARS = 4000


class ViewError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


@contextmanager
def opened(row: sqlite3.Row):
    """Conexão só leitura ao banco registrado, depois das mesmas recusas do coletor."""
    if row["engine"] != "sqlite" or not row["path"]:
        raise ViewError(400, "Leitura disponível apenas para bancos SQLite.")
    if row["monitor"] == "metadata":
        raise ViewError(403, "Este banco é monitorado só por metadados: o cockpit nunca o abre.")
    path = row["path"]
    if sq.valid_path(path) is not None or not sq._size(path):
        raise ViewError(400, "Arquivo ausente, vazio ou que não é um arquivo comum.")
    if not sq.has_sqlite_header(path):
        raise ViewError(400, "O arquivo não tem cabeçalho SQLite ou o cockpit não pode lê-lo.")
    conn = None
    try:
        conn = sq.open_ro(path)
        deadline = time.monotonic() + QUERY_SECONDS
        conn.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
        yield conn
    except sqlite3.OperationalError as exc:
        if "interrupted" in str(exc):
            raise ViewError(504, "A consulta passou de 2 s e foi interrompida. Filtre menos ou ordene por outra coluna.")
        raise ViewError(503, f"Não foi possível ler o banco: {sq.clean(exc)}")
    except sqlite3.DatabaseError as exc:
        raise ViewError(503, f"Não foi possível ler o banco: {sq.clean(exc)}")
    finally:
        if conn is not None:
            conn.close()


def tables(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def _cell(value: object) -> object:
    if isinstance(value, (bytes, bytearray)):
        return f"<blob {len(value)} bytes>"
    if isinstance(value, str) and len(value) > CELL_CHARS:
        return value[:CELL_CHARS] + f"… (+{len(value) - CELL_CHARS} caracteres)"
    return value


def rows(conn: sqlite3.Connection, table: str, *, limit: int, offset: int, sort: Optional[str], direction: str, q: str) -> dict:
    if table not in tables(conn):
        raise ViewError(404, "Tabela não encontrada.")
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({quote_ident(table)})")]
    masked = [c for c in cols if SECRET.search(c)]
    open_cols = [c for c in cols if c not in masked]
    where, args = "", []
    if q:
        needle = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        terms = [f"CAST({quote_ident(c)} AS TEXT) LIKE ? ESCAPE '\\'" for c in open_cols]
        where = f" WHERE {' OR '.join(terms) or '0'}"
        args = [needle] * len(terms)
    order = ""
    if sort:
        if sort not in open_cols:
            raise ViewError(422, "Coluna de ordenação inválida.")
        order = f" ORDER BY {quote_ident(sort)} {'DESC' if direction == 'desc' else 'ASC'}"
    source = quote_ident(table)
    total = conn.execute(f"SELECT COUNT(*) FROM {source}{where}", args).fetchone()[0]
    cur = conn.execute(f"SELECT * FROM {source}{where}{order} LIMIT ? OFFSET ?", [*args, limit, offset])
    names = [d[0] for d in cur.description]
    out = [{c: (MASK if c in masked and v is not None else _cell(v)) for c, v in zip(names, r)} for r in cur]
    return {"table": table, "columns": names, "masked": masked, "rows": out, "total": total, "limit": limit, "offset": offset}
