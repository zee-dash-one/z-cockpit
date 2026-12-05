"""Apoio dos testes do cofre: broker falso (socket UNIX em /tmp curto), arquivo de token sintético e coletor.

Nada aqui toca /run/z-vault, /opt/data/z-vault ou um token real. Valores e token são sintéticos.
"""

from __future__ import annotations

import base64
import json
import os
import select
import shutil
import socket
import struct
import tempfile
import threading
from datetime import datetime, timezone

import pytest

SYNTH_TOKEN = bytes(range(32))
SYNTH_VALUES = {
    ("alpha", "dev", "API_KEY"): "SYNTH-COCKPIT-dev-5e1f",
    ("alpha", "homol", "API_KEY"): "SYNTH-COCKPIT-homol-77aa",
    ("alpha", "prod", "API_KEY"): "SYNTH-COCKPIT-prod-c0fe",
    ("alpha", "dev", "PUBLIC_URL"): "SYNTH-COCKPIT-public-0001",
}
SENSITIVE = [*SYNTH_VALUES.values(), base64.b64encode(SYNTH_TOKEN).decode(), SYNTH_TOKEN.hex()]
_HDR = struct.Struct(">I")


def ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def entry(ns, env, key, *, sensitivity="secret", updated, rotate_days=90, last_used=None, rotated=None):
    return {"namespace": ns, "env": env, "key": key, "sensitivity": sensitivity, "created_at": updated,
            "updated_at": updated, "rotated_at": rotated, "last_used_at": last_used, "rotate_days": rotate_days}


class FakeBroker:
    """Fala o protocolo do broker do zvault. `entries` (metadados) e `values` (para get) são configuráveis;
    `locked` simula o cofre trancado. Guarda os pedidos recebidos (sem o token) para os testes conferirem."""

    def __init__(self, path: str):
        self.path = path
        self.entries: list[dict] = []
        self.values: dict = {}
        self.locked = False
        self.page = 2
        self.ops: list[str] = []
        self.connections = 0
        self.mutate_total = False
        self._stop = threading.Event()
        self._srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._srv.bind(path)
        self._srv.listen(8)
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _loop(self):
        while not self._stop.is_set():
            r, _, _ = select.select([self._srv], [], [], 0.05)
            if not r:
                continue
            try:
                conn, _ = self._srv.accept()
            except OSError:
                continue
            with conn:
                self.connections += 1
                try:
                    n = _HDR.unpack(conn.recv(4))[0]
                    buf = b""
                    while len(buf) < n:
                        buf += conn.recv(n - len(buf))
                    req = json.loads(buf)
                    resp = self.handle(req)
                    data = json.dumps(resp).encode()
                    conn.sendall(_HDR.pack(len(data)) + data)
                except (OSError, ValueError, struct.error):
                    pass

    def handle(self, req: dict) -> dict:
        op = req.get("op")
        self.ops.append(op)
        if self.locked:
            return {"ok": False, "error": "locked"}
        try:
            tok = base64.b64decode(req.get("token", ""))
        except ValueError:
            tok = b""
        if tok != SYNTH_TOKEN:
            return {"ok": False, "error": "forbidden"}
        if op == "meta":
            off = req["offset"]
            page = self.entries[off:off + self.page]
            nxt = off + len(page)
            total = len(self.entries) + (off if self.mutate_total else 0)
            return {"ok": True, "total": total, "entries": page, "next": nxt if nxt < len(self.entries) else None}
        if op == "get":
            k = (req["namespace"], req["env"], req["key"])
            if k not in self.values:
                return {"ok": False, "error": "not_found"}
            return {"ok": True, "value": self.values[k]}
        return {"ok": False, "error": "forbidden"}

    def gets(self) -> int:
        return self.ops.count("get")

    def close(self):
        self._stop.set()
        self._t.join(2)
        self._srv.close()


@pytest.fixture
def sockdir():
    d = tempfile.mkdtemp(prefix="zcv-", dir="/tmp")
    os.chmod(d, 0o700)
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def token_file(tmp_path, monkeypatch):
    d = tmp_path / "tok"
    d.mkdir(mode=0o700)
    p = d / "zvault-consumer.token"
    p.write_bytes(base64.b64encode(SYNTH_TOKEN) + b"\n")
    os.chmod(p, 0o400)
    monkeypatch.setenv("COCKPIT_ZVAULT_TOKEN_FILE", str(p))
    return p


@pytest.fixture
def broker(sockdir, monkeypatch):
    path = os.path.join(sockdir, "broker.sock")
    b = FakeBroker(path)
    monkeypatch.setenv("COCKPIT_ZVAULT_SOCKET", path)
    yield b
    b.close()


def collect(conn, now, **sources):
    """Roda o coletor vault como o timer roda (com registro em collector_runs)."""
    from server.collect import run_named

    return run_named(conn, "vault", now, sources, 10.0)


def assert_no_secret(text: str, extra=()):
    for s in [*SENSITIVE, *extra]:
        assert s not in text, "valor ou token sintético vazou"
