"""Apoio dos testes do 9router: banco SINTÉTICO (nunca o real), carga do exportador e JSON de retrato."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

EXPORTER_PATH = Path(__file__).resolve().parents[1] / "deploy" / "bin" / "ninerouter-usage-export.py"
SECRET_KEY = "sk-SYNTH-SECRET-KEY-123"
SECRET_MAIL = "dono-secreto@example.com"
T0 = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc)


def load_exporter():
    spec = importlib.util.spec_from_file_location("ninerouter_usage_export", EXPORTER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def make_db(path, accounts, usage=()):
    """accounts: [(id, provider, name, active)]; usage: [(connection_id, provider, datetime, status)]."""
    c = sqlite3.connect(str(path))
    c.execute("CREATE TABLE providerConnections (id TEXT PRIMARY KEY, provider TEXT, authType TEXT, name TEXT, "
              "email TEXT, priority INTEGER, isActive INTEGER, data TEXT, createdAt TEXT, updatedAt TEXT)")
    c.execute("CREATE TABLE usageHistory (id INTEGER PRIMARY KEY, timestamp TEXT, provider TEXT, model TEXT, "
              "connectionId TEXT, endpoint TEXT, status TEXT)")
    for cid, prov, name, active in accounts:
        c.execute("INSERT INTO providerConnections VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (cid, prov, "apikey", name, SECRET_MAIL, 1, 1 if active else 0,
                   json.dumps({"apiKey": SECRET_KEY}), "2026-01-01", "2026-01-01"))
    for cid, prov, when, status in usage:
        c.execute("INSERT INTO usageHistory (timestamp, provider, model, connectionId, endpoint, status) "
                  "VALUES (?,?,?,?,?,?)", (ts(when), prov, "m", cid, "/v1/chat", status))
    c.commit()
    c.close()


STD_ACCOUNTS = [("c1", "openrouter", "OPENROUTER_HZ", True), ("c2", "openrouter", "OPENROUTER_ZC", True),
                ("c3", "openrouter", "OPENROUTER_Z1", False), ("c4", "other", "OUTRO_PROVEDOR", True)]


def usage_n(cid, when, n, status="ok", prov="openrouter"):
    return [(cid, prov, when + timedelta(seconds=i), status) for i in range(n)]


def doc(now, accounts, provider="openrouter", gen=None):
    """JSON de retrato bem formado. accounts: [(nome, ativa, {dia_iso: n})]."""
    gen = gen or now
    today = gen.date().isoformat()
    return {"v": 1, "generated_at": gen.strftime("%Y-%m-%dT%H:%M:%SZ"), "provider": provider,
            "accounts": [{"name": n, "active": a, "today": d.get(today, 0), "days": d} for n, a, d in accounts]}


def text(d) -> str:
    return json.dumps(d)
