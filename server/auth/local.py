"""Provedor `local`: usuário e senha (scrypt), sessão em tabela, cookie zc_session.

- Cookie HttpOnly, Secure, SameSite=Strict, Path=/cockpit/. Validade deslizante de 12h, teto absoluto de 7 dias.
- Só o sha256 do token de sessão fica no banco.
- Rate limit de login guardado no banco: 5 falhas por usuário e por IP a cada 15 min; a 6ª tentativa é
  bloqueada mesmo com a senha certa. Erro genérico (não revela se o usuário existe).
- Login sempre emite um token novo (nunca aceita id de sessão vindo do cliente).
"""

from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
from datetime import timedelta
from typing import Optional

from fastapi import HTTPException, Request, Response

from server.auth import clock, passwords
from server.auth.base import HumanAuthProvider
from server.auth.principal import Principal
from server.db import connect

COOKIE_NAME = "zc_session"
COOKIE_PATH = "/cockpit/"
IDLE_TTL = timedelta(hours=12)
ABSOLUTE_TTL = timedelta(days=7)
TOUCH_EVERY = timedelta(seconds=60)

MAX_FAILURES = 5
ATTEMPT_WINDOW = timedelta(minutes=15)
GENERIC_LOGIN_ERROR = "usuário ou senha inválidos"
TOKEN_SHAPE = re.compile(r"^[A-Za-z0-9_-]{20,128}$")


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()


def client_ip(request: Request) -> str:
    """IP do cliente. X-Real-IP (que o nginx sobrescreve) só vale se quem conectou é o loopback."""
    peer = request.client.host if request.client else ""
    if peer in ("127.0.0.1", "::1"):
        real = (request.headers.get("x-real-ip") or "").strip()
        if real and len(real) <= 45 and re.fullmatch(r"[0-9A-Fa-f:.]+", real):
            return real
    return peer[:45]


def set_session_cookie(response: Response, token: str, max_age: int) -> None:
    response.set_cookie(COOKIE_NAME, token, max_age=max_age, path=COOKIE_PATH, secure=True, httponly=True,
                        samesite="strict")


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path=COOKIE_PATH, secure=True, httponly=True, samesite="strict")


def _session_token(request: Request) -> Optional[str]:
    token = request.cookies.get(COOKIE_NAME)
    return token if token and TOKEN_SHAPE.match(token) else None


class LocalProvider(HumanAuthProvider):
    name = "local"
    needs_csrf = True

    # ------------------------------------------------------------ pedido autenticado

    def authenticate(self, request: Request, conn: Optional[sqlite3.Connection] = None) -> Optional[Principal]:
        token = _session_token(request)
        if token is None:
            return None
        own = conn is None
        conn = conn or connect()
        try:
            now = clock.now()
            row = conn.execute(
                "SELECT s.created_at, s.expires_at, s.last_seen_at, s.revoked_at, u.disabled_at, s.username "
                "FROM sessions s JOIN users u ON u.username = s.username WHERE s.id_hash = ?",
                (sha256_hex(token),)).fetchone()
            if row is None or row["revoked_at"] or row["disabled_at"]:
                return None
            created = clock.parse(row["created_at"])
            if clock.fmt(now) >= row["expires_at"] or now >= created + ABSOLUTE_TTL:
                return None
            if now - clock.parse(row["last_seen_at"]) >= TOUCH_EVERY:
                new_exp = min(now + IDLE_TTL, created + ABSOLUTE_TTL)
                conn.execute("UPDATE sessions SET last_seen_at = ?, expires_at = ? WHERE id_hash = ?",
                             (clock.fmt(now), clock.fmt(new_exp), sha256_hex(token)))
                conn.commit()
                request.state.auth_cookie_refresh = (token, int((new_exp - now).total_seconds()))
            return Principal(kind="human", id=row["username"], display=row["username"], via=self.name)
        finally:
            if own:
                conn.close()

    # ------------------------------------------------------------ login e logout

    def _blocked(self, conn: sqlite3.Connection, key: str, ip: str, now) -> bool:
        since = clock.fmt(now - ATTEMPT_WINDOW)
        by_user = conn.execute("SELECT COUNT(*) FROM login_attempts WHERE username = ? AND at > ?",
                               (key, since)).fetchone()[0]
        by_ip = conn.execute("SELECT COUNT(*) FROM login_attempts WHERE ip = ? AND at > ?",
                             (ip, since)).fetchone()[0]
        return by_user >= MAX_FAILURES or by_ip >= MAX_FAILURES

    def login(self, request: Request, response: Response, credentials: dict) -> Principal:
        username = str(credentials.get("username", "")).strip().lower()
        password = str(credentials.get("password", ""))
        ip = client_ip(request)
        key = username[:64]
        now = clock.now()
        conn = connect()
        try:
            # Contagem e registro da tentativa numa transação só, ANTES do scrypt lento: tentativas
            # paralelas se enxergam e não furam o limite. Sucesso apaga o próprio registro.
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM login_attempts WHERE at <= ?", (clock.fmt(now - ATTEMPT_WINDOW),))
            if self._blocked(conn, key, ip, now):
                conn.rollback()
                raise HTTPException(status_code=429, detail="muitas tentativas; tente de novo em 15 minutos",
                                    headers={"Retry-After": str(int(ATTEMPT_WINDOW.total_seconds()))})
            attempt_id = conn.execute("INSERT INTO login_attempts (username, ip, at) VALUES (?, ?, ?)",
                                      (key, ip, clock.fmt(now))).lastrowid
            conn.commit()
            row = None
            if passwords.USERNAME_RE.match(username):
                row = conn.execute("SELECT username, scrypt_hash FROM users WHERE username = ? AND disabled_at IS NULL",
                                   (username,)).fetchone()
            stored = row["scrypt_hash"] if row else passwords.dummy_hash()
            ok = passwords.verify_password(stored, password) and row is not None
            if not ok:
                raise HTTPException(status_code=401, detail=GENERIC_LOGIN_ERROR)
            conn.execute("DELETE FROM login_attempts WHERE id = ?", (attempt_id,))
            # Sessão nova, sempre. Uma sessão antiga mandada no cookie é revogada.
            old = _session_token(request)
            if old:
                conn.execute("UPDATE sessions SET revoked_at = ? WHERE id_hash = ? AND revoked_at IS NULL",
                             (clock.fmt(now), sha256_hex(old)))
            conn.execute("DELETE FROM sessions WHERE expires_at < ?", (clock.fmt(now - ABSOLUTE_TTL),))
            token = secrets.token_urlsafe(32)
            expires = now + IDLE_TTL
            conn.execute(
                "INSERT INTO sessions (id_hash, username, created_at, expires_at, last_seen_at, ip, user_agent) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (sha256_hex(token), row["username"], clock.fmt(now), clock.fmt(expires), clock.fmt(now), ip,
                 (request.headers.get("user-agent") or "")[:200]))
            conn.commit()
            set_session_cookie(response, token, int(IDLE_TTL.total_seconds()))
            return Principal(kind="human", id=row["username"], display=row["username"], via=self.name)
        finally:
            conn.close()

    def logout(self, request: Request, response: Response) -> None:
        token = _session_token(request)
        if token:
            conn = connect()
            try:
                conn.execute("UPDATE sessions SET revoked_at = ? WHERE id_hash = ? AND revoked_at IS NULL",
                             (clock.fmt(clock.now()), sha256_hex(token)))
                conn.commit()
            finally:
                conn.close()
        clear_session_cookie(response)
