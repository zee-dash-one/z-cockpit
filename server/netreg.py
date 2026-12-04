"""Registro dos alvos de sonda de rede (`net_targets`). Validação só de SINTAXE: nenhuma resolução de nome aqui.

Quem define o que é sondado é o usuário (nada fixo no código). A API e o coletor `rede` usam as mesmas regras:

- host: nome DNS (rótulos RFC 1123, ASCII; IDN precisa vir em punycode) ou IP literal, tamanho máximo 253, sem
  espaço, controle, `/`, `@`, `:` fora de IPv6, escopo `%`, colchetes nem `..`;
- recusa `localhost`, `*.localhost`, IP de loopback, link-local (169.254.x, fe80::, inclui o endpoint de metadados
  de nuvem), não especificado, multicast e reservado. Faixas privadas (10/8, 192.168/16, 100.64/10 do Tailscale) são
  permitidas: sonda de saída existe para medir a rede;
- recusa último rótulo numérico ou hexadecimal (`2130706433`, `0x7f000001`, `127.1`): o `getaddrinfo` da glibc os lê
  como IPv4;
- tcp exige porta 1..65535 (inteiro de verdade, não `true` nem `"443"`); dns não tem porta e só aceita nome;
- no máximo 20 alvos (conferido dentro de `BEGIN IMMEDIATE`: dois POSTs simultâneos não passam de 20).

O coletor repete a checagem de IP depois de resolver o nome (DNS rebinding), porque o nome pode apontar para
`127.0.0.1` depois do registro.
"""

from __future__ import annotations

import ipaddress
import re
import sqlite3
from typing import Optional

from server.collectors.http import _forbidden_ip
from server.dbreg import RegError

MAX_TARGETS = 20
HOST_MAX = 253
LABEL_MAX = 80
KINDS = ("tcp", "dns")

_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_NUMERIC_TLD_RE = re.compile(r"^(?:0[xX][0-9a-fA-F]*|[0-9]+)$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f  ]")


def forbidden_ip(ip: str) -> bool:
    """True para loopback, link-local, não especificado, multicast e reservado (e IPv4 mapeado em IPv6)."""
    if _forbidden_ip(ip):
        return True
    try:
        addr = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return True
    if isinstance(addr, ipaddress.IPv6Address) and addr.sixtofour is not None:     # 2002:7f00:1::, 6to4 de IP local
        return _forbidden_ip(str(addr.sixtofour))
    return False


def validate_label(label: object) -> str:
    if not isinstance(label, str):
        raise RegError("label precisa ser texto")
    label = label.strip()
    if not label or len(label) > LABEL_MAX or _CTRL_RE.search(label):
        raise RegError(f"label vazio, longo demais ({LABEL_MAX}) ou com caracteres de controle")
    return label


def validate_host(host: object, kind: str) -> str:
    """Host normalizado (minúsculo, sem ponto final). Levanta RegError."""
    if not isinstance(host, str) or not host:
        raise RegError("host vazio")
    if len(host) > HOST_MAX:
        raise RegError("host longo demais")
    if not host.isascii() or any(c.isspace() or ord(c) < 0x20 or ord(c) == 0x7F for c in host):
        raise RegError("host com espaço, controle ou caractere fora de ASCII (use punycode)")
    if any(c in host for c in "/\\@?#%[]\"'<>"):
        raise RegError("host precisa ser só um nome ou IP (sem esquema, credenciais, caminho ou escopo)")
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        addr = None
    if addr is not None:
        if kind == "dns":
            raise RegError("alvo dns precisa de um nome, não de um IP")
        if forbidden_ip(host):
            raise RegError("IP de loopback, link-local, reservado ou não especificado não é aceito")
        return str(addr)
    if ":" in host:
        raise RegError("host inválido")
    name = host[:-1] if host.endswith(".") else host
    if not name:
        raise RegError("host vazio")
    name = name.lower()
    labels = name.split(".")
    if any(not _LABEL_RE.match(lb) for lb in labels):
        raise RegError("nome de host inválido (rótulos de letras, números e hífen, de 1 a 63 caracteres)")
    if name == "localhost" or labels[-1] == "localhost":
        raise RegError("localhost não é aceito")
    if _NUMERIC_TLD_RE.match(labels[-1]):
        raise RegError("nome terminado em número não é aceito (pode ser lido como IPv4)")
    return name


def validate_port(port: object, kind: str) -> Optional[int]:
    if kind == "dns":
        if port is not None:
            raise RegError("alvo dns não tem porta")
        return None
    if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
        raise RegError("tcp exige porta inteira de 1 a 65535")
    return port


def _public(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "label": row["label"], "kind": row["kind"], "host": row["host"], "port": row["port"],
            "enabled": bool(row["enabled"]), "created_at": row["created_at"]}


def _begin(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        raise RegError("banco ocupado, tente de novo", 503) from exc


def add_target(conn: sqlite3.Connection, *, label: object, kind: object, host: object, port: object = None,
               enabled: bool = True) -> dict:
    if kind not in KINDS:
        raise RegError("kind deve ser tcp ou dns")
    label = validate_label(label)
    host = validate_host(host, kind)
    port = validate_port(port, kind)
    _begin(conn)
    try:
        n = conn.execute("SELECT COUNT(*) FROM net_targets").fetchone()[0]
        if n >= MAX_TARGETS:
            raise RegError(f"limite de {MAX_TARGETS} alvos atingido", 409)
        try:
            cur = conn.execute("INSERT INTO net_targets (label, kind, host, port, enabled) VALUES (?,?,?,?,?)",
                               (label, kind, host, port, 1 if enabled else 0))
        except sqlite3.IntegrityError:
            raise RegError("alvo já registrado (mesmo tipo, host e porta)", 409) from None
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return get_target(conn, cur.lastrowid)


def get_target(conn: sqlite3.Connection, target_id: int) -> dict:
    row = conn.execute("SELECT * FROM net_targets WHERE id = ?", (target_id,)).fetchone()
    if row is None:
        raise RegError("alvo não encontrado", 404)
    return _public(row)


def list_targets(conn: sqlite3.Connection) -> list[dict]:
    return [_public(r) for r in conn.execute("SELECT * FROM net_targets ORDER BY id")]


def update_target(conn: sqlite3.Connection, target_id: int, changes: dict) -> dict:
    """Altera label, host, port e enabled (o tipo não muda). Trocar host ou porta apaga as medições do alvo."""
    _begin(conn)
    try:
        row = conn.execute("SELECT * FROM net_targets WHERE id = ?", (target_id,)).fetchone()
        if row is None:
            raise RegError("alvo não encontrado", 404)
        kind = row["kind"]
        label = validate_label(changes["label"]) if "label" in changes else row["label"]
        host = validate_host(changes["host"], kind) if "host" in changes else row["host"]
        port = validate_port(changes["port"], kind) if "port" in changes else row["port"]
        enabled = row["enabled"] if "enabled" not in changes else (1 if changes["enabled"] else 0)
        moved = host != row["host"] or port != row["port"]
        try:
            conn.execute("UPDATE net_targets SET label = ?, host = ?, port = ?, enabled = ? WHERE id = ?",
                         (label, host, port, enabled, target_id))
        except sqlite3.IntegrityError:
            raise RegError("alvo já registrado (mesmo tipo, host e porta)", 409) from None
        if moved:
            conn.execute("DELETE FROM net_samples WHERE target_id = ?", (target_id,))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return get_target(conn, target_id)


def remove_target(conn: sqlite3.Connection, target_id: int) -> bool:
    _begin(conn)
    try:
        cur = conn.execute("DELETE FROM net_targets WHERE id = ?", (target_id,))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return cur.rowcount == 1
