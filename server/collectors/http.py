"""Coletor http: uma requisição por URL de produção, no máximo 1 por minuto por URL.

Defesas (SSRF):
- só `http` e `https`; recusa `file:`, `gopher:` etc., credenciais na URL e porta inválida;
- recusa host que resolve para loopback, link-local (169.254.x, fe80::), não especificado, multicast ou
  reservado, a menos que o link esteja marcado como `internal`;
- a conexão vai para o IP já validado (sem nova resolução: fecha DNS rebinding);
- redirecionamento (no máximo 3) é revalidado a cada salto, e `https` -> `http` é recusado.
URL recusada não vira linha em `checks` (não é falha do site); vai para os avisos do coletor.
"""

from __future__ import annotations

import http.client
import ipaddress
import socket
import sqlite3
import ssl
import time
from datetime import datetime
from typing import Callable, Optional
from urllib.parse import urljoin, urlsplit

from server.collectors import CollectResult, clip, iso, parse_iso
from server.collectors._util import redact

TIMEOUT = 10
MIN_INTERVAL_S = 60
MAX_REDIRECTS = 3
ALLOWED_SCHEMES = ("http", "https")


class Refused(Exception):
    """URL recusada por política (não é falha do site)."""


def _resolve(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(i[4][0] for i in infos))


def _forbidden_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return True
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    return (addr.is_loopback or addr.is_link_local or addr.is_unspecified
            or addr.is_multicast or addr.is_reserved)


def validate_url(url: str, *, internal: bool, resolve: Callable[[str, int], list[str]] = _resolve):
    """Valida e resolve. Devolve (parts, host, port, ip). Levanta Refused ou OSError (DNS)."""
    if not isinstance(url, str) or not url or len(url) > 2048 or any(c in url for c in "\x00\r\n\t "):
        raise Refused("URL vazia, longa demais ou com caractere de controle")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise Refused("URL malformada")
    if parts.scheme.lower() not in ALLOWED_SCHEMES:
        raise Refused(f"esquema não permitido: {parts.scheme or '(vazio)'}")
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        raise Refused("credenciais na URL")
    host = parts.hostname
    if not host:
        raise Refused("host ausente")
    port = port or (443 if parts.scheme.lower() == "https" else 80)
    ips = resolve(host, port)
    if not ips:
        raise OSError("host não resolve")
    if not internal:
        bad = [i for i in ips if _forbidden_ip(i)]
        if bad:
            raise Refused("host resolve para endereço local/link-local (marque o link como interno se for de propósito)")
    ip = ips[0]
    return parts, host, port, ip


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host, port, ip, timeout):
        super().__init__(host, port, timeout=timeout)
        self._ip = ip

    def connect(self):
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, port, ip, timeout):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip

    def connect(self):
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _real_fetch(url: str, ip: str, timeout: float) -> tuple[int, Optional[str]]:
    """Um salto, sem seguir redirecionamento. Devolve (status, Location)."""
    parts = urlsplit(url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    cls = _PinnedHTTPS if parts.scheme == "https" else _PinnedHTTP
    conn = cls(parts.hostname, port, ip, timeout)
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    try:
        conn.request("GET", target, headers={"User-Agent": "z-cockpit-collect/1", "Connection": "close",
                                              "Host": parts.netloc})
        resp = conn.getresponse()
        return resp.status, resp.getheader("Location")
    finally:
        conn.close()


def check_url(url: str, *, internal: bool, fetch: Callable, resolve: Callable) -> tuple[Optional[int], int]:
    """Segue redirecionamentos validando cada salto. Devolve (status_final, latência_ms)."""
    started = time.monotonic()
    current = url
    try:
        first_scheme = urlsplit(url).scheme.lower()
    except ValueError:
        raise Refused("URL malformada")
    status: Optional[int] = None
    for _ in range(MAX_REDIRECTS + 1):
        parts, host, port, ip = validate_url(current, internal=internal, resolve=resolve)
        if first_scheme == "https" and parts.scheme.lower() != "https":
            raise Refused("redirecionamento rebaixa https para http")
        status, location = fetch(current, ip, TIMEOUT)
        if status in (301, 302, 303, 307, 308) and location:
            current = urljoin(current, location)
            continue
        break
    else:
        raise Refused("redirecionamentos demais")
    return status, int((time.monotonic() - started) * 1000)


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    fetch = sources.get("http_fetch") or _real_fetch
    resolve = sources.get("dns_resolve") or _resolve
    ts = iso(now)
    res = CollectResult()
    links = conn.execute(
        "SELECT l.id, l.project_id, l.url, l.internal, p.slug FROM project_links l "
        "JOIN projects p ON p.id = l.project_id WHERE l.env = 'prod' AND p.stage != 'arquivado' ORDER BY l.id"
    ).fetchall()
    by_url: dict[str, list] = {}
    for ln in links:
        by_url.setdefault(ln["url"], []).append(ln)
    skipped = 0
    for url, group in by_url.items():
        ids = [g["id"] for g in group]
        last = conn.execute(
            f"SELECT ts FROM checks WHERE link_id IN ({','.join('?' * len(ids))}) ORDER BY id DESC LIMIT 1", ids
        ).fetchone()
        last_dt = parse_iso(last["ts"]) if last else None
        if last_dt is not None:
            age = (now - last_dt).total_seconds()
            if 0 <= age < MIN_INTERVAL_S:        # relógio que voltou (age < 0) não trava a coleta
                skipped += 1
                continue
        internal = all(bool(g["internal"]) for g in group)
        try:
            status, latency = check_url(url, internal=internal, fetch=fetch, resolve=resolve)
            ok = status is not None and 200 <= status < 400
        except Refused as exc:
            res.warnings.append(f"{group[0]['slug']}: URL recusada ({exc})")
            continue
        except (OSError, http.client.HTTPException, ssl.SSLError, TimeoutError) as exc:
            status, latency, ok = None, None, False
        except Exception as exc:  # fetch injetado ou bug: conta como falha do site, nunca derruba o coletor
            status, latency, ok = None, None, False
        for g in group:
            conn.execute(
                "INSERT INTO checks (project_id, link_id, ts, ok, http_status, latency_ms) VALUES (?,?,?,?,?,?)",
                (g["project_id"], g["id"], ts, 1 if ok else 0, status, latency),
            )
        res.items += len(group)
    if skipped:
        res.detail = {"skipped_rate_limit": skipped}
    conn.commit()
    res.warnings = [clip(redact(w), 200) for w in res.warnings]
    return res
