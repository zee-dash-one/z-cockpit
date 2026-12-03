"""Hash de senha com scrypt (stdlib). Formato: scrypt$log2n$r$p$salt_b64$hash_b64."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import unicodedata

LOG2_N = 15          # n = 2**15
R = 8
P = 1
SALT_BYTES = 16
DKLEN = 32
MAX_LOG2_N = 17      # teto para um hash vindo do banco (evita custo absurdo)
MAX_PASSWORD_BYTES = 1024   # recusado ANTES do scrypt: senha gigante não pode virar DoS
MIN_PASSWORD_CHARS = 12

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


def password_bytes(password: str) -> bytes:
    """NFKC + UTF-8: a mesma senha digitada em teclados diferentes gera o mesmo hash."""
    return unicodedata.normalize("NFKC", password).encode("utf-8")


def _scrypt(pw: bytes, salt: bytes, log2n: int, r: int, p: int) -> bytes:
    n = 1 << log2n
    return hashlib.scrypt(pw, salt=salt, n=n, r=r, p=p, dklen=DKLEN, maxmem=128 * n * r * 2 + (1 << 20))


def hash_password(password: str) -> str:
    pw = password_bytes(password)
    if len(pw) > MAX_PASSWORD_BYTES:
        raise ValueError("senha acima do limite")
    salt = os.urandom(SALT_BYTES)
    digest = _scrypt(pw, salt, LOG2_N, R, P)
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return f"scrypt${LOG2_N}${R}${P}${b64(salt)}${b64(digest)}"


def verify_password(stored: str, password: str) -> bool:
    pw = password_bytes(password)
    if len(pw) > MAX_PASSWORD_BYTES:
        return False
    try:
        scheme, log2n, r, p, salt_b64, hash_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        log2n, r, p = int(log2n), int(r), int(p)
        if not (1 <= log2n <= MAX_LOG2_N and 1 <= r <= 32 and 1 <= p <= 8):
            return False
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(hash_b64)
        digest = _scrypt(pw, salt, log2n, r, p)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, expected)


_DUMMY: list[str] = []


def dummy_hash() -> str:
    """Hash descartável: usuário inexistente gasta o mesmo scrypt, para não vazar existência pelo tempo."""
    if not _DUMMY:
        _DUMMY.append(hash_password("senha-descartavel-sem-uso"))
    return _DUMMY[0]
