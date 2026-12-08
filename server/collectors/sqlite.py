"""Coletor `sqlite`: saúde e tamanho dos bancos SQLite registrados em `databases`. Só leitura.

Abre cada arquivo em `file:<path>?mode=ro` (URI) com `PRAGMA query_only=ON` e `busy_timeout`.
Nunca `mode=rw`, nunca `immutable=1` (esconderia o WAL), nunca VACUUM, checkpoint ou escrita.
Lê só catálogo (`sqlite_master`) e pragmas; nenhum dado de tabela.

- `quick_check(1)` só na janela da régua do usuário (`thresholds.database`): banco pequeno a cada
  `quick_check_small_days`, acima de `quick_check_large_mb` a cada `quick_check_large_days`, acima de
  `skip_check_above_mb` nunca ("não verificado"). Pedido de check força, salvo acima do limite de pulo.
- Arquivo ausente, não SQLite, travado, ou WAL sem `-shm` e sem permissão para criá-lo: `ok=0` com a
  mensagem. Nunca inventa verde.
- `schema_hash` diferente do último medido gera um evento (só o banco e os hashes truncados; nomes do
  schema nunca entram no texto).

`sources`: `sqlite_database_id` (mede só esse banco) e `sqlite_force_check` (pedido de check).
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import stat
import time
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import quote

from server import thresholds as thr
from server.collectors import CollectResult, clip, iso, parse_iso
from server.config import host_snapshot_dir
from server.db import db_path
from server.collectors._util import read_snapshot as read_snapshot,  redact

BUSY_MS = 1500
DEADLINE_S = 45.0           # o executor corta o coletor em 60 s; paramos antes e avisamos
SQLITE_MAGIC = b"SQLite format 3\x00"
MB = 1024 * 1024


def clean(text: object, limit: int = 200) -> str:
    """Texto seguro para gravar: sem ANSI/controle, sem segredo, truncado."""
    return clip(redact(str(text)).replace("\n", " ").strip(), limit)


def valid_path(path: object) -> Optional[str]:
    """Motivo da recusa do caminho; None se está ok (absoluto, sem NUL, sem `..`)."""
    if not isinstance(path, str) or not path:
        return "caminho vazio"
    if "\x00" in path:
        return "caminho com NUL"
    if not os.path.isabs(path):
        return "caminho precisa ser absoluto"
    if ".." in path.split("/"):
        return "caminho com '..'"
    return None


def is_own_database(path: str) -> bool:
    """True se `path` é o banco do próprio cockpit (ou seu -wal/-shm), por qualquer nome.

    NUNCA abrir esses arquivos por fora do SQLite: fechar qualquer descritor derruba todas as travas POSIX do processo
    sobre o arquivo, e outro processo apaga o WAL em uso (corrompeu o cockpit.db em 06 e 07/12/2026). Só `stat`.
    """
    try:
        st = os.stat(path)
    except OSError:
        return False
    base = db_path()
    for own in (base, f"{base}-wal", f"{base}-shm"):
        try:
            if os.path.samestat(st, os.stat(own)):
                return True
        except OSError:
            continue
    return False


def has_sqlite_header(path: str) -> bool:
    """Lê os 16 primeiros bytes sem seguir symlink nem bloquear em FIFO."""
    if is_own_database(path):
        return True
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except OSError:
        return False
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return False
        return os.read(fd, 16) == SQLITE_MAGIC
    except OSError:
        return False
    finally:
        os.close(fd)


def _size(path: str) -> Optional[int]:
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return st.st_size if stat.S_ISREG(st.st_mode) else None


def _mtime(path: str) -> Optional[float]:
    try:
        return os.lstat(path).st_mtime
    except OSError:
        return None


def is_wal_header(path: str) -> bool:
    """Bytes 18 e 19 do cabeçalho valem 2 em banco WAL."""
    if is_own_database(path):
        return True  # `server.db.connect` sempre liga o WAL
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except OSError:
        return False
    try:
        head = os.read(fd, 20)
    except OSError:
        return False
    finally:
        os.close(fd)
    return len(head) >= 20 and head[18] == 2 and head[19] == 2


def open_ro(path: str) -> sqlite3.Connection:
    """ÚNICO ponto de abertura de banco de projeto: URI `mode=ro`, `query_only`, `busy_timeout`."""
    uri = f"file:{quote(path)}?mode=ro"
    c = sqlite3.connect(uri, uri=True, timeout=BUSY_MS / 1000)
    c.execute("PRAGMA query_only = ON")
    c.execute(f"PRAGMA busy_timeout = {int(BUSY_MS)}")
    return c


def schema_hash(c: sqlite3.Connection) -> str:
    h = hashlib.sha256()
    for typ, name, sql in c.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name, sql"):
        for part in (typ, name, sql):
            h.update(str(part if part is not None else "").encode("utf-8", errors="replace"))
            h.update(b"\x00")
        h.update(b"\x01")
    return h.hexdigest()


def check_interval_days(size_bytes: int, c: thr.Database) -> Optional[float]:
    """Dias entre quick_checks para um banco desse tamanho; None = nunca (acima do limite de pulo)."""
    mb = size_bytes / MB
    if mb > c.skip_check_above_mb:
        return None
    return c.quick_check_large_days if mb > c.quick_check_large_mb else c.quick_check_small_days


def check_due(last_check_at: Optional[str], size_bytes: int, c: thr.Database, now: datetime, force: bool) -> bool:
    interval = check_interval_days(size_bytes, c)
    if interval is None:
        return False
    if force:
        return True
    last = parse_iso(last_check_at)
    if last is None:
        return True
    age = (now - last).total_seconds()
    return age < 0 or age >= interval * 86400      # relógio que voltou: confere de novo


def _error_row(msg: str, sizes: dict) -> dict:
    return {**sizes, "ok": 0, "error": clean(msg)}


def _snapshot_meta(path: str) -> Optional[dict]:
    """Tamanho e mtime do banco, do -wal e do -shm vistos pelo root (retrato do host, `db-meta.tsv`).

    Usado no modo só metadados quando o zcockpit não tem acesso à pasta do banco. None se não houver retrato
    recente ou se o caminho não estiver nele.
    """
    snap = host_snapshot_dir()
    if not snap:
        return None
    try:
        text = read_snapshot(os.path.join(snap, "db-meta.tsv"))
    except (OSError, TimeoutError):
        return None
    seen: dict[str, Optional[tuple[int, float]]] = {}
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        f, size, mtime = parts
        if size == "-" or not size.isdigit() or not mtime.isdigit():
            seen[f] = None
        else:
            seen[f] = (int(size), float(mtime))
    if path not in seen:
        return None
    return {"db": seen.get(path), "wal": seen.get(path + "-wal"), "shm": seen.get(path + "-shm")}


def _measure_from_snapshot(path: str) -> dict:
    meta = _snapshot_meta(path)
    if meta is None:
        return _error_row("sem acesso à pasta e sem retrato do host para este banco (só metadados)", {})
    if meta["db"] is None:
        return _error_row("arquivo não existe (retrato do host)", {})
    size, mt = meta["db"]
    mts = [mt] + ([meta["wal"][1]] if meta["wal"] else [])
    sizes = {"size_bytes": size, "wal_bytes": meta["wal"][0] if meta["wal"] else 0,
             "shm_bytes": meta["shm"][0] if meta["shm"] else 0,
             "last_write_at": iso(datetime.fromtimestamp(max(mts), tz=timezone.utc))}
    return {**sizes, "ok": 1, "error": None, "quick_check_ok": None, "quick_check_ms": None,
            "quick_check_msg": "não verificado (só metadados, via retrato do host)"}


def measure(path: str, c: thr.Database, now: datetime, last_check_at: Optional[str], force: bool,
            metadata_only: bool = False) -> dict:
    """Mede um banco. Nunca levanta: qualquer falha vira `ok=0` com a mensagem.

    metadata_only: só `lstat` do arquivo, do -wal e do -shm (tamanho e última escrita). O banco nunca é
    aberto nem lido (nem o cabeçalho): para bancos sensíveis, como o anima.db do CUBU.
    """
    why = valid_path(path)
    if why:
        return _error_row(why, {})
    try:
        lst = os.lstat(path)
    except FileNotFoundError:
        return _error_row("arquivo não existe", {})
    except PermissionError:
        if metadata_only:
            return _measure_from_snapshot(path)
        return _error_row("arquivo ilegível (PermissionError)", {})
    except OSError as exc:
        return _error_row(f"arquivo ilegível ({type(exc).__name__})", {})
    if stat.S_ISLNK(lst.st_mode):
        return _error_row("caminho é um symlink; registre o arquivo real", {})
    if not stat.S_ISREG(lst.st_mode):
        return _error_row("não é arquivo regular", {})
    size = lst.st_size
    wal, shm = _size(path + "-wal"), _size(path + "-shm")
    mt = [m for m in (lst.st_mtime, _mtime(path + "-wal")) if m is not None]
    sizes = {"size_bytes": size, "wal_bytes": wal or 0, "shm_bytes": shm or 0,
             "last_write_at": iso(datetime.fromtimestamp(max(mt), tz=timezone.utc))}
    if size == 0:
        # Vazio não é banco quebrado: é candidato a limpeza. Nunca é aberto (abrir criaria um banco).
        return {**sizes, "ok": 1, "error": None, "quick_check_ok": None, "quick_check_ms": None,
                "quick_check_msg": "não verificado (arquivo vazio)"}
    if metadata_only:
        return {**sizes, "ok": 1, "error": None, "quick_check_ok": None, "quick_check_ms": None,
                "quick_check_msg": "não verificado (só metadados)"}
    if not has_sqlite_header(path):
        return _error_row("não é um banco SQLite (cabeçalho inválido)", sizes)
    if is_wal_header(path) and shm is None and not os.access(os.path.dirname(path) or "/", os.W_OK):
        return _error_row("banco em WAL sem -shm e sem permissão para criá-lo na pasta", sizes)

    row: dict = {**sizes, "ok": 1, "error": None, "quick_check_ok": None, "quick_check_ms": None,
                 "quick_check_msg": None}
    do_check = check_due(last_check_at, size, c, now, force)
    if check_interval_days(size, c) is None:
        row["quick_check_msg"] = clean(f"não verificado (acima de {c.skip_check_above_mb:g} MB)")
    ro: Optional[sqlite3.Connection] = None
    t0 = time.monotonic()
    try:
        ro = open_ro(path)
        row["page_size"] = ro.execute("PRAGMA page_size").fetchone()[0]
        row["page_count"] = ro.execute("PRAGMA page_count").fetchone()[0]
        row["open_ms"] = int((time.monotonic() - t0) * 1000)
        row["freelist_count"] = ro.execute("PRAGMA freelist_count").fetchone()[0]
        row["journal_mode"] = clean(ro.execute("PRAGMA journal_mode").fetchone()[0], 20)
        row["user_version"] = ro.execute("PRAGMA user_version").fetchone()[0]
        row["table_count"] = ro.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchone()[0]
        row["schema_hash"] = schema_hash(ro)
    except sqlite3.Error as exc:
        row["ok"], row["error"] = 0, clean(_explain(exc))
        row.setdefault("open_ms", int((time.monotonic() - t0) * 1000))
        locked = isinstance(exc, sqlite3.OperationalError) and ("locked" in str(exc) or "busy" in str(exc))
        if locked:
            do_check = False          # banco ocupado: não insiste
    if do_check and ro is not None:
        t1 = time.monotonic()
        try:
            rows = ro.execute("PRAGMA quick_check(1)").fetchall()
            msg = str(rows[0][0]) if rows else "sem resposta"
            row["quick_check_ok"] = 1 if msg == "ok" else 0
            row["quick_check_msg"] = clean(msg)
        except sqlite3.Error as exc:
            row["quick_check_ok"], row["quick_check_msg"] = 0, clean(_explain(exc))
        row["quick_check_ms"] = int((time.monotonic() - t1) * 1000)
    if ro is not None:
        try:
            ro.close()
        except sqlite3.Error:
            pass
    return row


def _explain(exc: sqlite3.Error) -> str:
    text = str(exc)
    if "locked" in text or "busy" in text:
        return f"banco travado por outra conexão ({text})"
    if "not a database" in text or "malformed" in text:
        return f"banco corrompido ou inválido ({text})"
    return f"{type(exc).__name__}: {text}"


COLUMNS = ("ok", "error", "size_bytes", "wal_bytes", "shm_bytes", "page_size", "page_count", "freelist_count",
           "journal_mode", "user_version", "table_count", "schema_hash", "last_write_at", "quick_check_ok",
           "quick_check_ms", "quick_check_msg", "open_ms")


def _last_check_at(conn: sqlite3.Connection, db_id: int) -> Optional[str]:
    r = conn.execute("SELECT ts FROM db_stats WHERE database_id = ? AND quick_check_ok IS NOT NULL "
                     "ORDER BY id DESC LIMIT 1", (db_id,)).fetchone()
    return r["ts"] if r else None


def _store(conn: sqlite3.Connection, db: sqlite3.Row, row: dict, now: datetime) -> None:
    prev = conn.execute("SELECT schema_hash FROM db_stats WHERE database_id = ? AND schema_hash IS NOT NULL "
                        "ORDER BY id DESC LIMIT 1", (db["id"],)).fetchone()
    conn.execute(
        f"INSERT INTO db_stats (database_id, ts, {', '.join(COLUMNS)}) VALUES (?, ?, {', '.join('?' * len(COLUMNS))})",
        (db["id"], iso(now), *(row.get(k) for k in COLUMNS)))
    new = row.get("schema_hash")
    if prev is not None and new and prev["schema_hash"] != new:
        body = (f"Schema do banco {clean(db['label'], 80)} (id {db['id']}) mudou: "
                f"{prev['schema_hash'][:12]} -> {new[:12]}")
        conn.execute("INSERT INTO events (project_id, ts, kind, severity, body) VALUES (?, ?, 'note', 'warning', ?)",
                     (db["project_id"], iso(now), body))
    conn.commit()


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    only = sources.get("sqlite_database_id")
    force = bool(sources.get("sqlite_force_check"))
    sql = "SELECT * FROM databases WHERE engine = 'sqlite'" + (" AND id = ?" if only is not None else "") + " ORDER BY id"
    dbs = conn.execute(sql, (only,) if only is not None else ()).fetchall()
    if only is not None and not dbs:
        return CollectResult(status="failed", error="banco não registrado ou não é SQLite")
    cfg = thr.load(conn).database
    t0, done, bad, skipped = time.monotonic(), 0, [], 0
    for db in dbs:
        if time.monotonic() - t0 > DEADLINE_S:
            skipped += 1
            continue
        metadata_only = (db["monitor"] if "monitor" in db.keys() else "full") == "metadata"
        row = measure(db["path"], cfg, now, _last_check_at(conn, db["id"]), force, metadata_only)
        _store(conn, db, row, now)
        done += 1
        if not row["ok"]:
            bad.append(f"{clean(db['label'], 40)}: {row['error']}")
    warnings = [f"{len(bad)} banco(s) com erro: " + "; ".join(bad[:3])] if bad else []
    if skipped:
        warnings.append(f"{skipped} banco(s) não medidos (tempo esgotado)")
    detail = {"databases": done, "errors": len(bad), "skipped": skipped}
    if only is not None and bad:
        return CollectResult(status="failed", items=done, error=bad[0], detail=detail)
    return CollectResult(items=done, warnings=warnings, detail=detail)
