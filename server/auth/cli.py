"""CLI de usuários do provedor local: python -m server.auth.cli <comando>.

  set-password <user>      cria o usuário ou troca a senha (pede duas vezes, mínimo 12 caracteres)
  list-users               usuários, estado e sessões ativas
  disable <user>           desativa e revoga as sessões
  enable <user>            reativa
  revoke-sessions <user>   revoga todas as sessões

A senha nunca é impressa nem gravada em log; só o hash scrypt vai para o banco.
Rode como o dono do banco (usuário zcockpit): sudo -u zcockpit env COCKPIT_DB=... python -m server.auth.cli ...
"""

from __future__ import annotations

import argparse
import getpass
import sqlite3
import sys

from server.auth import clock, passwords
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m server.auth.cli", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("set-password", "disable", "enable", "revoke-sessions"):
        sub.add_parser(name).add_argument("user")
    sub.add_parser("list-users")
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
