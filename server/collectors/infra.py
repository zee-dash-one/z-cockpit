"""Coletor infra: lê o /snapshot do zlab-dashboard (CPU, RAM, discos, serviços, uptime).

A URL é fixa no servidor (COCKPIT_ZLAB_SNAPSHOT_URL) e só pode apontar para loopback: nunca vem de
requisição. A resposta é limitada a 256 KB, sem redirecionamento e sem proxy. Cada campo tem o tipo
validado; valor inválido (tipo trocado, NaN, Infinity, fora de 0..100) vira NULL, nunca derruba a coleta.
`schema` diferente de 1 gera aviso e grava o que der. Falha (503, JSON inválido, timeout) grava uma
amostra com ok=0 e o motivo, e o coletor devolve `unavailable` (nunca vira verde).
"""

from __future__ import annotations

import ipaddress
import json
import math
import sqlite3
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any, Optional
from urllib.parse import urlsplit

from server.collectors import CollectResult, clip, iso
from server.collectors._util import MAX_OUTPUT, redact
from server.config import zlab_snapshot_url

TIMEOUT = 5
MAX_BODY = MAX_OUTPUT            # 256 KB
MAX_DISKS = 32
MAX_SERVICES = 64
NAME_MAX = 40
INT_MAX = 2 ** 62


class Refused(Exception):
    pass


def validate_url(url: str) -> str:
    """Só http para loopback, sem credenciais. Devolve a URL normalizada (localhost vira 127.0.0.1)."""
    if not isinstance(url, str) or not url or any(ord(c) < 33 or ord(c) == 127 for c in url):
        raise Refused("URL inválida")
    try:
        parts = urlsplit(url)
        port = parts.port or 80
        host = parts.hostname
    except ValueError:
        raise Refused("URL inválida") from None
    if parts.scheme.lower() != "http" or not host:
        raise Refused("só http é aceito")
    if parts.username is not None or parts.password is not None:
        raise Refused("credenciais na URL")
    if host.lower() == "localhost":
        host = "127.0.0.1"
    else:
        try:
            if not ipaddress.ip_address(host).is_loopback:
                raise Refused("fora do loopback")
        except ValueError:
            raise Refused("fora do loopback") from None
    netloc = f"[{host}]" if ":" in host else host
    path = parts.path or "/"
    return f"http://{netloc}:{port}{path}" + (f"?{parts.query}" if parts.query else "")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # noqa: D401
        return None


def _real_fetch(url: str, timeout: float) -> tuple[int, bytes]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, resp.read(MAX_BODY + 1)
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, exc.read(MAX_BODY + 1)
        finally:
            exc.close()
    except urllib.error.URLError as exc:
        raise OSError(type(exc.reason).__name__) from None


# ---------------------------------------------------------------- validação de campos

def _num(v: Any, lo: Optional[float] = None, hi: Optional[float] = None) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if abs(v) > INT_MAX:
        return None
    if lo is not None and v < lo:
        return None
    if hi is not None and v > hi:
        return None
    return v


def _name(k: Any) -> Optional[str]:
    if not isinstance(k, str):
        return None
    s = clip(redact(k), NAME_MAX).strip()
    return s or None


def _disk(d: Any) -> Optional[dict]:
    if not isinstance(d, dict):
        return None
    return {"total": _num(d.get("total"), 0), "available": _num(d.get("available"), 0),
            "used": _num(d.get("used"), 0), "percent": _num(d.get("percent"), 0, 100)}


def parse_snapshot(raw: bytes) -> tuple[dict, list[str]]:
    """JSON -> campos validados. Levanta ValueError se a resposta não for um objeto JSON."""
    warnings: list[str] = []
    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=lambda _c: None)   # NaN/Infinity -> None
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"JSON inválido ({type(exc).__name__})") from None
    if not isinstance(data, dict):
        raise ValueError("resposta não é um objeto JSON")
    if data.get("schema") != 1:
        warnings.append(f"schema {clip(redact(str(data.get('schema'))), 20)} diferente de 1")
    mem = data.get("memory")
    disks_raw = data.get("disks")
    disks: Optional[dict] = None
    if isinstance(disks_raw, dict):
        disks = {}
        for k, v in list(disks_raw.items())[:MAX_DISKS]:
            n = _name(k)
            if n:
                disks[n] = _disk(v)
    svc_raw = data.get("services")
    services: Optional[dict] = None
    if isinstance(svc_raw, dict):
        services = {}
        for k, v in list(svc_raw.items())[:MAX_SERVICES]:
            n = _name(k)
            if n:
                services[n] = v if isinstance(v, bool) else None
    up = _num(data.get("uptime_seconds"), 0)
    out = {
        "cpu_percent": _num(data.get("cpu_percent"), 0, 100),
        "mem_percent": _num(mem.get("percent"), 0, 100) if isinstance(mem, dict) else None,
        "disks": disks,
        "services": services,
        "uptime_s": None if up is None else int(up),
    }
    return out, warnings


def _store(conn: sqlite3.Connection, ts: str, vals: dict, ok: int, error: Optional[str]) -> None:
    conn.execute(
        "INSERT INTO infra_samples (ts, cpu_percent, mem_percent, disks_json, services_json, uptime_s, ok, error) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (ts, vals.get("cpu_percent"), vals.get("mem_percent"),
         None if vals.get("disks") is None else json.dumps(vals["disks"], ensure_ascii=False),
         None if vals.get("services") is None else json.dumps(vals["services"], ensure_ascii=False),
         vals.get("uptime_s"), ok, clip(redact(error), 300) if error else None))
    conn.commit()


def run(conn: sqlite3.Connection, *, now: datetime, sources: dict) -> CollectResult:
    ts = iso(now)
    fetch = sources.get("infra_fetch") or _real_fetch
    url = sources["infra_url"] if "infra_url" in sources else zlab_snapshot_url()
    try:
        safe_url = validate_url(url)
    except Refused as exc:
        return CollectResult(status="unavailable", error=f"URL do snapshot recusada ({exc})")

    def fail(msg: str) -> CollectResult:
        _store(conn, ts, {}, 0, msg)
        return CollectResult(status="unavailable", error=clip(redact(msg), 300))

    try:
        status, body = fetch(safe_url, TIMEOUT)
    except TimeoutError:
        return fail("snapshot: timeout")
    except Exception as exc:  # noqa: BLE001 - rede ou fonte injetada
        return fail(f"snapshot indisponível ({type(exc).__name__})")
    if not isinstance(body, (bytes, bytearray)):
        return fail("snapshot: resposta inválida")
    if len(body) > MAX_BODY:
        return fail("snapshot: resposta acima de 256 KB")
    if status != 200:
        return fail(f"snapshot: HTTP {int(status) if isinstance(status, int) else '?'}")
    try:
        vals, warnings = parse_snapshot(bytes(body))
    except ValueError as exc:
        return fail(f"snapshot: {exc}")
    _store(conn, ts, vals, 1, None)
    res = CollectResult(items=1)
    res.warnings = [clip(redact(w), 200) for w in warnings]
    return res
