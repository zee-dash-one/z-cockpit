"""CSRF para escrita autenticada por cookie: Origin (ou Referer) precisa ter o mesmo host do pedido."""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import HTTPException, Request

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
DEFAULT_PORTS = {"http": 80, "https": 443}


def _deny(msg: str) -> HTTPException:
    return HTTPException(status_code=403, detail=f"origem recusada: {msg}")


def _split_host(value: str, default_port: int) -> tuple[str, int] | None:
    value = value.strip().lower()
    if not value or any(c in value for c in "/@\\ "):
        return None
    try:
        parts = urlsplit("//" + value)
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    if not host:
        return None
    return host, port or default_port


def check_same_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    source = origin if origin is not None else request.headers.get("referer")
    if source is None or not source.strip():
        raise _deny("faltam Origin e Referer")
    if source.strip().lower() == "null":
        raise _deny("Origin nulo")
    try:
        parts = urlsplit(source.strip())
        scheme, host, port = parts.scheme.lower(), parts.hostname, parts.port
    except ValueError:
        raise _deny("Origin inválido") from None
    if scheme not in DEFAULT_PORTS or not host:
        raise _deny("Origin inválido")
    got = (host.lower(), port or DEFAULT_PORTS[scheme])
    allowed = []
    for raw in (request.headers.get("x-forwarded-host", "").split(",")[0], request.headers.get("host", "")):
        if raw.strip():
            item = _split_host(raw, DEFAULT_PORTS[scheme])
            if item:
                allowed.append(item)
    if got not in allowed:
        raise _deny("Origin de outro host")
