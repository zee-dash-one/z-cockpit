"""Cliente do broker do zvault (socket UNIX), só leitura. Não importa o pacote `zvault`.

O venv do cockpit não tem `cryptography` e o cockpit não precisa dela: este módulo fala o protocolo do broker
(4 bytes de tamanho big-endian + JSON, um pedido por conexão) e repete as checagens do cliente do zvault antes de
mandar o token: socket real (não symlink), diretório não gravável por grupo/outros e processo do outro lado
(`SO_PEERCRED`) dono do socket. Assim um socket plantado no caminho não recebe o `consumer_token`.

Operações usadas: `meta` (metadados, sem valor; coletor) e `get` (um valor; reveal de dev/homol).
Erros têm mensagens fixas: nunca carregam token, valor ou o pedido.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import socket
import stat
import struct

TOKEN_LEN = 32
MAX_TOKEN_FILE = 256
MAX_MSG = 16 * 1024
TIMEOUT = 5.0
MAX_PAGES = 1000
_HDR = struct.Struct(">I")


class VaultClientError(Exception):
    """Base. A mensagem é fixa e segura para tela e log."""

    message = "cofre indisponível"

    def __init__(self, message: str | None = None):
        super().__init__(message or self.message)


class VaultNotConfigured(VaultClientError):
    message = "cofre não configurado no cockpit (COCKPIT_ZVAULT_TOKEN_FILE)"


class VaultTokenError(VaultClientError):
    message = "arquivo do consumer_token ausente, inseguro ou inválido"


class VaultUnavailable(VaultClientError):
    message = "broker do zvault indisponível"


class VaultUnsafe(VaultClientError):
    message = "socket do zvault inseguro; nada foi enviado"


class VaultLocked(VaultClientError):
    message = "cofre trancado; destranque com `zvault unlock` no terminal"


class VaultForbidden(VaultClientError):
    message = "broker do zvault recusou (usuário ou token)"


class VaultNotFound(VaultClientError):
    message = "chave não encontrada no cofre"


class VaultIntegrity(VaultClientError):
    message = "falha de integridade no cofre"


_ERRORS = {
    "locked": VaultLocked,
    "wrong_key": VaultLocked,
    "forbidden": VaultForbidden,
    "not_found": VaultNotFound,
    "integrity": VaultIntegrity,
}


def read_token(path: str | None) -> bytes:
    """Lê o consumer_token: arquivo regular, sem symlink, do usuário do processo, sem bits de grupo/outros."""
    if not path:
        raise VaultNotConfigured()
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        raise VaultTokenError() from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise VaultTokenError()
        raw = os.read(fd, MAX_TOKEN_FILE + 1)
    finally:
        os.close(fd)
    if len(raw) > MAX_TOKEN_FILE:
        raise VaultTokenError()
    try:
        tok = base64.b64decode(raw.strip(), validate=True)
    except (binascii.Error, ValueError):
        raise VaultTokenError() from None
    if len(tok) != TOKEN_LEN:
        raise VaultTokenError()
    return tok


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _recv_exact(s: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = s.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("short read")
        buf += chunk
    return bytes(buf)


def _peer_uid(s: socket.socket) -> int:
    raw = s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    return struct.unpack("3i", raw)[1]


def _check_socket(path: str) -> os.stat_result:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        raise VaultUnavailable("broker do zvault não está rodando (socket ausente)") from None
    except OSError:
        raise VaultUnavailable() from None
    if not stat.S_ISSOCK(st.st_mode):
        raise VaultUnsafe()
    try:
        dst = os.lstat(os.path.dirname(os.path.abspath(path)))
    except OSError:
        raise VaultUnsafe() from None
    if stat.S_ISLNK(dst.st_mode) or not stat.S_ISDIR(dst.st_mode) or dst.st_mode & 0o022:
        raise VaultUnsafe()
    if dst.st_uid not in (0, st.st_uid):
        raise VaultUnsafe()
    return st


def request(path: str, obj: dict, *, timeout: float = TIMEOUT) -> dict:
    """Um pedido ao broker. Confere o socket e o processo do outro lado antes de enviar qualquer byte."""
    st = _check_socket(path)
    data = json.dumps(obj, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    if len(data) > MAX_MSG:
        raise VaultClientError("pedido grande demais")
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        try:
            s.connect(path)
        except OSError:
            raise VaultUnavailable() from None
        if _peer_uid(s) != st.st_uid:
            raise VaultUnsafe()
        try:
            s.sendall(_HDR.pack(len(data)) + data)
            (n,) = _HDR.unpack(_recv_exact(s, _HDR.size))
            if n == 0 or n > MAX_MSG:
                raise ValueError
            resp = json.loads(_recv_exact(s, n).decode("utf-8"))
        except (OSError, ValueError, ConnectionError, UnicodeError):
            raise VaultUnavailable() from None
    finally:
        s.close()
        del data
    if not isinstance(resp, dict):
        raise VaultUnavailable()
    return resp


def _raise_for(resp: dict) -> None:
    if resp.get("ok") is True:
        return
    raise _ERRORS.get(resp.get("error"), VaultUnavailable)()


def meta(path: str, token: bytes) -> list[dict]:
    """Todas as páginas de metadados. Levanta se a listagem mudou de tamanho no meio (lista parcial não vale)."""
    out: list[dict] = []
    offset, total = 0, None
    for _ in range(MAX_PAGES):
        resp = request(path, {"op": "meta", "token": _b64(token), "offset": offset})
        _raise_for(resp)
        t, entries, nxt = resp.get("total"), resp.get("entries"), resp.get("next")
        if not isinstance(t, int) or not isinstance(entries, list):
            raise VaultUnavailable("resposta inesperada do broker")
        if total is None:
            total = t
        elif t != total:
            raise VaultUnavailable("listagem do cofre mudou durante a leitura")
        out.extend(e for e in entries if isinstance(e, dict))
        if nxt is None:
            break
        if not isinstance(nxt, int) or isinstance(nxt, bool) or nxt <= offset:
            raise VaultUnavailable("resposta inesperada do broker")
        offset = nxt
    else:
        raise VaultUnavailable("listagem do cofre longa demais")
    if len(out) != total:
        raise VaultUnavailable("listagem do cofre incompleta")
    return out


def get(path: str, token: bytes, namespace: str, env: str, key: str) -> str:
    """Um valor. Quem chama decide se pode revelar; o erro nunca traz o valor."""
    resp = request(path, {"op": "get", "token": _b64(token), "namespace": namespace, "env": env, "key": key})
    _raise_for(resp)
    value = resp.get("value")
    if not isinstance(value, str):
        raise VaultUnavailable("resposta inesperada do broker")
    return value
