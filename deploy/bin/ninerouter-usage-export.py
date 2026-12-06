#!/usr/bin/python3 -I
"""Exportador de uso do 9router (OpenRouter por conta) para o retrato do host do z-cockpit.

Roda como root (o volume do Docker só o root lê), por `z-cockpit-ninerouter-export.timer`, sem rede.
Abre o banco do 9router SOMENTE LEITURA e conta requisições por conta e por dia UTC. Grava um JSON atômico
(tmp + rename), modo 0640, dono `zcockpit`, na pasta que o cockpit já lê (`/opt/data/z-cockpit/host`).

Privacidade (ver .docs/seguranca.md):
- só consulta `providerConnections(name, isActive)` e `usageHistory(timestamp, status)`; as colunas `data` (guarda
  as chaves), `email` e qualquer `apiKey` nunca são lidas. O `set_authorizer` abaixo NEGA a leitura de qualquer outra
  coluna, então um erro futuro na consulta vira falha, não vazamento;
- o JSON não leva id de conexão, e-mail nem chave: só nome da conta, ativa ou não e contagens.

Contagem: linhas de `usageHistory` com `provider` da conta e status `ok` ou `success` (sem diferença de caixa);
dia UTC = os 10 primeiros caracteres de `timestamp` (ISO UTC `YYYY-MM-DDTHH:MM:SS.mmmZ`). Janela: hoje e os 6 dias
anteriores (7 dias). Dia sem uso vale 0.

Erros (banco ausente, ilegível, corrompido, sem nenhuma conta do provedor, saída fora da pasta permitida) saem com
código != 0 e mensagem curta no stderr, e NÃO tocam o JSON anterior (que envelhece e vira "desatualizado" no cockpit).

Estender para outro provedor: acrescente o nome a PROVIDERS (aqui e em server/collectors/ninerouter.py).
"""

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

PROVIDERS = ("openrouter",)           # provedores do 9router que entram (Hil, 06/12/2026: só OpenRouter)
DAYS = 7                              # hoje + 6 anteriores
OK_STATUS = ("ok", "success")
DEFAULT_DB = "/var/lib/docker/volumes/9router-data/_data/db/data.sqlite"
DEFAULT_ALLOWED_DIR = "/opt/data/z-cockpit/host"
DEFAULT_OWNER = "zcockpit"
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")   # nome fora disto (ex.: e-mail) é descartado, nunca exportado

# Consulta única e fixa. Não acrescentar colunas sem rever .docs/seguranca.md (e o ALLOWED_READS abaixo).
QUERY = (
    "SELECT c.name, c.isActive, substr(u.timestamp, 1, 10), COUNT(u.id) "
    "FROM providerConnections c "
    "LEFT JOIN usageHistory u ON u.connectionId = c.id AND u.provider = c.provider "
    "AND lower(u.status) IN ('ok', 'success') AND u.timestamp >= ? AND u.timestamp < ? "
    "WHERE c.provider = ? "
    "GROUP BY c.id, substr(u.timestamp, 1, 10)"
)
# (tabela, coluna) que a consulta pode ler. `id` só serve de junção/contagem e nunca sai na saída.
ALLOWED_READS = {
    ("providerConnections", "id"), ("providerConnections", "name"), ("providerConnections", "isActive"),
    ("providerConnections", "provider"),
    ("providerConnections", ""), ("usageHistory", ""),       # "" = varredura sem ler coluna (ex.: COUNT)
    ("usageHistory", "id"), ("usageHistory", "timestamp"), ("usageHistory", "status"),
    ("usageHistory", "provider"), ("usageHistory", "connectionId"),
}


class ExportError(Exception):
    pass


def authorizer(action, arg1, arg2, dbname, source):
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ:
        return sqlite3.SQLITE_OK if (arg1, arg2) in ALLOWED_READS else sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_DENY


def connect_ro(path):
    """Abre só leitura. `mode=ro` lê também o WAL; se o SQLite não conseguir (volume só leitura sem -shm), cai para
    `immutable=1` (lê só o arquivo principal, pode estar até o último checkpoint atrás)."""
    if not os.path.isabs(path) or "\x00" in path:
        raise ExportError("caminho do banco precisa ser absoluto")
    try:
        st = os.stat(path)
    except OSError:
        raise ExportError("banco do 9router ausente ou ilegível") from None
    if not os.path.isfile(path) or st.st_size == 0:
        raise ExportError("banco do 9router não é um arquivo utilizável")
    last = None
    for flags in ("mode=ro", "mode=ro&immutable=1"):
        try:
            conn = sqlite3.connect(f"file:{quote(path)}?{flags}", uri=True, timeout=5)
            conn.execute("PRAGMA query_only = ON")
            conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
            conn.set_authorizer(authorizer)
            return conn
        except sqlite3.Error as exc:
            last = exc
    raise ExportError(f"banco do 9router ilegível ({type(last).__name__})")


def collect(conn, provider, today):
    days = [(today - timedelta(days=i)).isoformat() for i in range(DAYS - 1, -1, -1)]
    start, end = days[0], (today + timedelta(days=1)).isoformat()
    try:
        rows = conn.execute(QUERY, (start, end, provider)).fetchall()
    except sqlite3.Error as exc:
        raise ExportError(f"consulta ao banco do 9router falhou ({type(exc).__name__})") from None
    accounts = {}
    for name, active, day, n in rows:
        if not isinstance(name, str) or not NAME_RE.match(name):
            continue
        acc = accounts.setdefault(name, {"name": name, "active": False, "today": 0, "days": {d: 0 for d in days}})
        acc["active"] = acc["active"] or bool(active)
        if day in acc["days"] and isinstance(n, int) and n > 0:
            acc["days"][day] += n
    if not accounts:
        raise ExportError(f"nenhuma conta {provider} encontrada no banco (não sobrescrevo o anterior)")
    out = sorted(accounts.values(), key=lambda a: a["name"])
    for a in out:
        a["today"] = a["days"][today.isoformat()]
    return out


def check_out_path(out, allowed_dir):
    if not os.path.isabs(out) or "\x00" in out:
        raise ExportError("caminho de saída precisa ser absoluto")
    folder, base = os.path.split(out)
    if not base or base.startswith(".") or not re.match(r"^[A-Za-z0-9_.-]{1,80}$", base):
        raise ExportError("nome do arquivo de saída inválido")
    if os.path.realpath(folder) != os.path.realpath(allowed_dir):
        raise ExportError("saída fora da pasta permitida")
    if os.path.islink(out):
        raise ExportError("saída é um link simbólico")
    return os.path.realpath(folder), base


def write_atomic(folder, base, text, owner):
    uid = gid = None
    if os.geteuid() == 0:
        import pwd
        try:
            pw = pwd.getpwnam(owner)
        except KeyError:
            raise ExportError(f"usuário {owner} não existe") from None
        uid, gid = pw.pw_uid, pw.pw_gid
    fd, tmp = tempfile.mkstemp(prefix=f".{base}.", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            os.fchmod(fh.fileno(), 0o640)
            if uid is not None:
                os.fchown(fh.fileno(), uid, gid)
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, os.path.join(folder, base))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def build(accounts, provider, now):
    return {"v": 1, "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "provider": provider, "accounts": accounts}


def main(argv=None, now=None):
    ap = argparse.ArgumentParser(prog="ninerouter-usage-export")
    ap.add_argument("--db", default=os.environ.get("NINEROUTER_DB", DEFAULT_DB))
    ap.add_argument("--provider", default="openrouter", choices=PROVIDERS)
    ap.add_argument("--out", default=None, help="padrão: <pasta permitida>/ninerouter-<provedor>.json")
    ap.add_argument("--allowed-dir", default=os.environ.get("NINEROUTER_EXPORT_ALLOWED_DIR", DEFAULT_ALLOWED_DIR))
    ap.add_argument("--owner", default=os.environ.get("NINEROUTER_EXPORT_OWNER", DEFAULT_OWNER))
    args = ap.parse_args(argv)
    now = now or datetime.now(timezone.utc)
    try:
        out = args.out or os.path.join(args.allowed_dir, f"ninerouter-{args.provider}.json")
        folder, base = check_out_path(out, args.allowed_dir)
        conn = connect_ro(args.db)
        try:
            accounts = collect(conn, args.provider, now.astimezone(timezone.utc).date())
        finally:
            conn.close()
        write_atomic(folder, base, json.dumps(build(accounts, args.provider, now), ensure_ascii=True,
                                              separators=(",", ":")) + "\n", args.owner)
    except ExportError as exc:
        print(f"ninerouter-usage-export: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"ninerouter-usage-export: erro de arquivo ({type(exc).__name__})", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
