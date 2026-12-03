"""CLI de usuários do provedor local: python -m server.auth.cli <comando>.

  set-password <user>      cria o usuário ou troca a senha (pede duas vezes, mínimo 12 caracteres)
  list-users               usuários, estado e sessões ativas
  disable <user>           desativa e revoga as sessões
  enable <user>            reativa
  revoke-sessions <user>   revoga todas as sessões
  grant-session <user>     pede a senha UMA vez (no seu terminal), confere e grava uma sessão curta (padrão 3 min,
                           máx. 10) num arquivo 0640 para um agente usar; a senha e o token nunca são impressos

A senha nunca é impressa nem gravada em log; só o hash scrypt vai para o banco.
Rode como o dono do banco (usuário zcockpit): sudo -u zcockpit env COCKPIT_DB=... python -m server.auth.cli ...
"""

from __future__ import annotations

import argparse
import getpass
import os
import secrets
import signal
import time
import sqlite3
import sys
from datetime import timedelta

from server.auth import clock, passwords
from server.auth.local import ABSOLUTE_TTL, sha256_hex
from server.db import connect, migrate


class CliError(Exception):
    pass


def _check_username(username: str) -> str:
    username = username.strip().lower()
    if not passwords.USERNAME_RE.match(username):
        raise CliError("usuário inválido (minúsculas, números, '.', '_' e '-'; até 64 caracteres)")
    return username


def _revoke(conn: sqlite3.Connection, username: str) -> int:
    n = conn.execute("UPDATE sessions SET revoked_at = ? WHERE username = ? AND revoked_at IS NULL",
                     (clock.fmt(clock.now()), username)).rowcount
    return n


def set_password(conn: sqlite3.Connection, username: str, password: str) -> bool:
    """Cria ou atualiza. Devolve True se o usuário é novo. Troca de senha revoga as sessões."""
    username = _check_username(username)
    if len(password) < passwords.MIN_PASSWORD_CHARS:
        raise CliError(f"senha curta: mínimo de {passwords.MIN_PASSWORD_CHARS} caracteres")
    if len(passwords.password_bytes(password)) > passwords.MAX_PASSWORD_BYTES:
        raise CliError(f"senha grande demais (máximo {passwords.MAX_PASSWORD_BYTES} bytes)")
    if conn.execute("SELECT 1 FROM agents WHERE slug = ?", (username,)).fetchone():
        raise CliError("já existe um agente com esse nome; escolha outro usuário")
    digest = passwords.hash_password(password)
    exists = conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone() is not None
    if exists:
        conn.execute("UPDATE users SET scrypt_hash = ? WHERE username = ?", (digest, username))
        _revoke(conn, username)
    else:
        conn.execute("INSERT INTO users (username, scrypt_hash) VALUES (?, ?)", (username, digest))
    conn.commit()
    return not exists


def _require_user(conn: sqlite3.Connection, username: str) -> str:
    username = _check_username(username)
    if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone() is None:
        raise CliError("usuário não encontrado")
    return username


LOAN_MAX_MINUTES = 10
HOLD_MAX_MINUTES = 60
LOAN_DEFAULT_FILE = "/opt/data/z-cockpit/.loan-session"


def grant_session(conn: sqlite3.Connection, username: str, password: str, minutes: int, out: str,
                  max_minutes: int = LOAN_MAX_MINUTES) -> str:
    """Confere a senha e grava uma sessão que morre em `minutes` (sem renovação) no arquivo `out` (0640).

    A sessão desliza (12 h) por padrão; para não deslizar, `created_at` é recuado para que o teto absoluto
    (created_at + 7 dias) caia exatamente no fim do empréstimo. Só o sha256 do token vai para o banco.
    """
    username = _check_username(username)
    if not 1 <= minutes <= max_minutes:
        raise CliError(f"minutos entre 1 e {max_minutes}")
    row = conn.execute("SELECT scrypt_hash FROM users WHERE username = ? AND disabled_at IS NULL", (username,)).fetchone()
    ok = passwords.verify_password(row["scrypt_hash"] if row else passwords.dummy_hash(), password) and row is not None
    if not ok:
        raise CliError("usuário ou senha inválidos")
    now = clock.now()
    end = now + timedelta(minutes=minutes)
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sessions (id_hash, username, created_at, expires_at, last_seen_at, ip, user_agent) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sha256_hex(token), username, clock.fmt(end - ABSOLUTE_TTL), clock.fmt(end), clock.fmt(now), "cli", "grant-session"))
    conn.commit()
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(fd, "w") as fh:
        fh.write(token + "\n")
    os.chmod(out, 0o640)
    return sha256_hex(token)


def _hold(conn: sqlite3.Connection, username: str, password: str, minutes: int, out: str) -> int:
    """Concede e segura: enquanto este processo vive o agente tem acesso; ao sair (Ctrl+C, SIGTERM, SIGHUP ou fim do
    prazo) a sessão é revogada e o arquivo apagado. Se o processo morrer à força, vale o prazo (sem renovação)."""
    id_hash = grant_session(conn, username, password, minutes, out, max_minutes=HOLD_MAX_MINUTES)
    stop = []
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: stop.append(1))
    print(f"acesso liberado por até {minutes} min. Ctrl+C encerra e revoga agora.", flush=True)
    deadline = time.monotonic() + minutes * 60
    try:
        while not stop and time.monotonic() < deadline:
            time.sleep(0.5)
    finally:
        conn.execute("UPDATE sessions SET revoked_at = ? WHERE id_hash = ? AND revoked_at IS NULL",
                     (clock.fmt(clock.now()), id_hash))
        conn.commit()
        try:
            os.remove(out)
        except FileNotFoundError:
            pass
        print("acesso revogado e arquivo apagado.", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m server.auth.cli", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("set-password", "disable", "enable", "revoke-sessions"):
        sub.add_parser(name).add_argument("user")
    sub.add_parser("list-users")
    g = sub.add_parser("grant-session")
    g.add_argument("user")
    g.add_argument("--minutes", type=int, default=3)
    g.add_argument("--out", default=LOAN_DEFAULT_FILE)
    g.add_argument("--hold", action="store_true",
                   help="fica em primeiro plano; Ctrl+C (ou fechar o terminal) revoga a sessão e apaga o arquivo")
    args = parser.parse_args(argv)

    migrate()
    conn = connect()
    try:
        if args.cmd == "set-password":
            username = _check_username(args.user)
            first = getpass.getpass("Senha: ")
            second = getpass.getpass("Repita a senha: ")
            if first != second:
                raise CliError("as senhas não conferem")
            created = set_password(conn, username, first)
            print(f"usuário '{username}' {'criado' if created else 'atualizado (sessões revogadas)'}")
        elif args.cmd == "grant-session":
            username = _check_username(args.user)
            pw = getpass.getpass(f"Senha de {username}: ")
            if args.hold:
                return _hold(conn, username, pw, args.minutes if args.minutes != 3 else 30, args.out)
            grant_session(conn, username, pw, args.minutes, args.out)
            print(f"sessão de {args.minutes} min gravada em {args.out} (não renova; revogue com revoke-sessions)")
        elif args.cmd == "list-users":
            rows = conn.execute(
                "SELECT u.username, u.created_at, u.disabled_at, "
                "(SELECT COUNT(*) FROM sessions s WHERE s.username = u.username AND s.revoked_at IS NULL "
                " AND s.expires_at > ?) AS active FROM users u ORDER BY u.username", (clock.fmt(clock.now()),)).fetchall()
            for r in rows:
                state = "desativado" if r["disabled_at"] else "ativo"
                print(f"{r['username']}\t{state}\tcriado {r['created_at']}\tsessões ativas: {r['active']}")
            if not rows:
                print("nenhum usuário")
        elif args.cmd == "disable":
            username = _require_user(conn, args.user)
            conn.execute("UPDATE users SET disabled_at = ? WHERE username = ?", (clock.fmt(clock.now()), username))
            n = _revoke(conn, username)
            conn.commit()
            print(f"usuário '{username}' desativado; {n} sessão(ões) revogada(s)")
        elif args.cmd == "enable":
            username = _require_user(conn, args.user)
            conn.execute("UPDATE users SET disabled_at = NULL WHERE username = ?", (username,))
            conn.commit()
            print(f"usuário '{username}' reativado")
        elif args.cmd == "revoke-sessions":
            username = _require_user(conn, args.user)
            n = _revoke(conn, username)
            conn.commit()
            print(f"{n} sessão(ões) revogada(s) de '{username}'")
    except CliError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
