"""Coletor TLS: validade do certificado dos hosts https dos links de produção (módulos ssl e socket).

Mesmas regras de host do coletor http (nada de loopback/link-local, a menos que o link seja interno).
Certificado já vencido vira days_left=-1 (vermelho), em vez de sumir.
"""

from __future__ import annotations

import socket
import sqlite3
import ssl
from datetime import datetime, timezone
from urllib.parse import urlsplit

from server.collectors import CollectResult, clip, iso
from server.collectors._util import redact
from server.collectors.http import Refused, _resolve, validate_url

TIMEOUT = 10
X509_V_ERR_CERT_HAS_EXPIRED = 10


def _real_fetch_cert(host: str, port: int, ip: str, timeout: float) -> datetime:
    ctx = ssl.create_default_context()
    with socket.create_connection((ip, port), timeout) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as tls:
            cert = tls.getpeercert()
    return datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), tz=timezone.utc)


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    fetch_cert = sources.get("tls_fetch") or _real_fetch_cert
    resolve = sources.get("dns_resolve") or _resolve
    ts = iso(now)
    res = CollectResult()
    links = conn.execute(
        "SELECT l.url, l.internal, p.slug FROM project_links l JOIN projects p ON p.id = l.project_id "
        "WHERE l.env = 'prod' AND p.stage != 'arquivado' ORDER BY l.id"
    ).fetchall()
    hosts: dict[tuple[str, int], tuple[bool, str]] = {}
    for ln in links:
        try:
            parts = urlsplit(ln["url"])
            if parts.scheme.lower() != "https":
                continue
            port = parts.port or 443
            host = parts.hostname
        except ValueError:
            continue
        if not host:
            continue
        key = (host.lower(), port)
        prev = hosts.get(key)
        hosts[key] = (bool(ln["internal"]) and (prev[0] if prev else True), ln["slug"])
    for (host, port), (internal, slug) in hosts.items():
        try:
            _, _, _, ip = validate_url(f"https://{host}:{port}/", internal=internal, resolve=resolve)
            try:
                not_after = fetch_cert(host, port, ip, TIMEOUT)
            except ssl.SSLCertVerificationError as exc:
                if getattr(exc, "verify_code", None) != X509_V_ERR_CERT_HAS_EXPIRED:
                    raise
                not_after = now.replace(microsecond=0)
                days_left = -1
            else:
                days_left = int((not_after - now).total_seconds() // 86400)
        except Refused as exc:
            res.warnings.append(f"{slug}: host recusado ({exc})")
            continue
        except Exception as exc:
            res.warnings.append(f"{host}: {type(exc).__name__}")
            continue
        exists = conn.execute("SELECT 1 FROM certs WHERE host = ? AND ts = ?", (host, ts)).fetchone()
        if not exists:
            conn.execute("INSERT INTO certs (host, ts, not_after, days_left) VALUES (?,?,?,?)",
                         (host, ts, iso(not_after), days_left))
        res.items += 1
    conn.commit()
    res.warnings = [clip(redact(w), 200) for w in res.warnings]
    return res
