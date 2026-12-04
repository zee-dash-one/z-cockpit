"""Registro de links de projeto (`project_links`). CLI: `python -m server.linkreg {add|list|remove}`.

Não existe rota HTTP para isso (ver .docs/infra-rede.md): quem cadastra é o dono, na mão. Os coletores `http` (uptime)
e `tls` (certificados) leem só links `env='prod'`; um link https de produção liga as DUAS coisas para o projeto.

`add <slug> <url> [--internal] [--env prod|preview|local] [--kind deploy|repo|runbook|docs|preview] [--label ...]`

Validação da URL (só sintaxe, sem resolver nome): https, sem credenciais, sem espaço ou controle, porta válida, até
2048 caracteres e sem loopback/`localhost`/link-local/IP reservado, a menos que `--internal` (rede interna de
propósito). O coletor revalida depois de resolver o nome (DNS rebinding).
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import sqlite3
import sys
from typing import Optional
from urllib.parse import urlsplit

from server.collectors.http import _forbidden_ip
from server.db import connect
from server.dbreg import RegError

ENVS = ("prod", "preview", "local")
KINDS = ("deploy", "repo", "runbook", "docs", "preview")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


def validate_url(url: object, internal: bool = False) -> str:
    """URL https normalizada em texto (a original, sem alteração) ou RegError."""
    if not isinstance(url, str) or not url or len(url) > 2048:
        raise RegError("URL vazia ou longa demais (máximo 2048)")
    if re.search(r"[\s\x00-\x1f\x7f]", url):
        raise RegError("URL com espaço ou caractere de controle")
    try:
        parts = urlsplit(url)
        parts.port   # levanta ValueError se a porta for inválida
    except ValueError:
        raise RegError("URL malformada ou porta inválida") from None
    if parts.scheme.lower() != "https":
        raise RegError("só https é aceito (o certificado é lido por este link)")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise RegError("URL com credenciais não é aceita")
    host = parts.hostname
    if not host:
        raise RegError("URL sem host")
    if not internal:
        if host == "localhost" or host.endswith(".localhost"):
            raise RegError("localhost só com --internal")
        try:
            ipaddress.ip_address(host)
            literal = True
        except ValueError:
            literal = False
        if literal and _forbidden_ip(host):
            raise RegError("IP de loopback, link-local ou reservado só com --internal")
    return url


def add_link(conn: sqlite3.Connection, slug: str, url: str, *, internal: bool = False, env: str = "prod",
             kind: str = "deploy", label: Optional[str] = None) -> dict:
    if not isinstance(slug, str) or not _SLUG_RE.match(slug):
        raise RegError("slug inválido")
    if env not in ENVS or kind not in KINDS:
        raise RegError("env ou kind fora da lista")
    if label is not None and (len(label) > 80 or re.search(r"[\x00-\x1f\x7f]", label)):
        raise RegError("label longo demais ou com caracteres de controle")
    url = validate_url(url, internal)
    proj = conn.execute("SELECT id FROM projects WHERE slug = ?", (slug,)).fetchone()
    if proj is None:
        raise RegError("projeto não encontrado", 404)
    dup = conn.execute("SELECT id FROM project_links WHERE project_id = ? AND url = ? AND env = ?",
                       (proj["id"], url, env)).fetchone()
    if dup is not None:
        raise RegError(f"link já cadastrado (id {dup['id']})", 409)
    cur = conn.execute("INSERT INTO project_links (project_id, kind, label, url, env, internal) VALUES (?,?,?,?,?,?)",
                       (proj["id"], kind, label, url, env, 1 if internal else 0))
    conn.commit()
    return {"id": cur.lastrowid, "project": slug, "kind": kind, "env": env, "url": url, "internal": bool(internal)}


def list_links(conn: sqlite3.Connection, slug: Optional[str] = None) -> list[dict]:
    sql = ("SELECT l.id, p.slug project, l.kind, l.env, l.url, l.internal FROM project_links l "
           "JOIN projects p ON p.id = l.project_id" + (" WHERE p.slug = ?" if slug else "") + " ORDER BY l.id")
    return [{**dict(r), "internal": bool(r["internal"])} for r in conn.execute(sql, (slug,) if slug else ())]


def remove_link(conn: sqlite3.Connection, link_id: int) -> bool:
    cur = conn.execute("DELETE FROM project_links WHERE id = ?", (link_id,))
    conn.commit()
    return cur.rowcount == 1


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m server.linkreg", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sa = sub.add_parser("add", help="cadastra um link de projeto")
    sa.add_argument("slug")
    sa.add_argument("url")
    sa.add_argument("--internal", action="store_true", help="rede interna de propósito (permite loopback/link-local)")
    sa.add_argument("--env", default="prod", choices=ENVS)
    sa.add_argument("--kind", default="deploy", choices=KINDS)
    sa.add_argument("--label")
    sl = sub.add_parser("list", help="lista os links")
    sl.add_argument("slug", nargs="?")
    sr = sub.add_parser("remove", help="remove um link")
    sr.add_argument("id", type=int)
    args = ap.parse_args(argv)
    try:
        conn = connect()
        try:
            if args.cmd == "add":
                print(json.dumps(add_link(conn, args.slug, args.url, internal=args.internal, env=args.env,
                                          kind=args.kind, label=args.label), ensure_ascii=False))
            elif args.cmd == "list":
                for ln in list_links(conn, args.slug):
                    print(json.dumps(ln, ensure_ascii=False))
            elif not remove_link(conn, args.id):
                print("link não encontrado", file=sys.stderr)
                return 1
            else:
                print(f"removido {args.id}")
        finally:
            conn.close()
    except RegError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
