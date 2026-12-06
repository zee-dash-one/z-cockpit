"""Apoio dos testes de alertas (plano 09, fase 2): canais, transporte falso, cofre falso e consultas."""

from __future__ import annotations

import json
import threading

from server import alerts
from server import jobs_core as jc
from server.collectors import iso

SECRET = "7777777777:AAH-sentinela-SEGREDO-do-canal-xyz123456789"     # nunca pode aparecer em lugar nenhum
REF = "z-vault://z-cockpit/prod/TELEGRAM_BOT_TOKEN"


class FakeTransport:
    def __init__(self, fail_with: Exception | None = None):
        self.sent: list[dict] = []
        self.fail_with = fail_with
        self.lock = threading.Lock()

    def send(self, *, config, secret, subject, text, timeout):
        with self.lock:
            if self.fail_with is not None:
                raise self.fail_with
            self.sent.append({"config": config, "secret": secret, "subject": subject, "text": text,
                              "timeout": timeout})


class FakeVault:
    def __init__(self, value: str = SECRET):
        self.value = value
        self.refs: list[str] = []

    def __call__(self, ref: str) -> str:
        self.refs.append(ref)
        return self.value


def add_channel(conn, kind="telegram", name=None, enabled=True, ref=REF) -> int:
    cfg = {"chat_id": "-100123"} if kind == "telegram" else {
        "para": "hil@example.com", "de": "cockpit@example.com", "smtp_host": "smtp.example.com", "smtp_porta": 465,
        "smtp_usuario": "cockpit@example.com", "tls": "ssl"}
    cid = alerts.create_channel(conn, {"kind": kind, "name": name or kind, "config": cfg, "secret_ref": ref},
                                actor="hil")
    if enabled:
        alerts.update_channel(conn, cid, {"enabled": True}, actor="hil")
    return cid


def raise_alert(conn, kind="rotina.falhou", severity="aviso", fp=None, summary="algo quebrou", **kw):
    """Abre um alerta pelo motor (como um detector faria)."""
    now = jc.utcnow()
    res = alerts.Result(findings=[alerts.Finding(fp or f"{kind}:teste", kind, severity, summary, **kw)])
    conn.execute("BEGIN IMMEDIATE")
    alerts.apply_result(conn, "teste", res, now, alerts.get_settings(conn, now))
    conn.commit()
    return conn.execute("SELECT * FROM alerts ORDER BY id DESC LIMIT 1").fetchone()


def all_alerts(conn, kind=None):
    if kind:
        return conn.execute("SELECT * FROM alerts WHERE kind = ? ORDER BY id", (kind,)).fetchall()
    return conn.execute("SELECT * FROM alerts ORDER BY id").fetchall()


def deliveries(conn, alert_id=None):
    if alert_id is None:
        return conn.execute("SELECT * FROM deliveries ORDER BY id").fetchall()
    return conn.execute("SELECT * FROM deliveries WHERE alert_id = ? ORDER BY id", (alert_id,)).fetchall()


def collector_ok(conn, name, detail=None, ok=1, when=None):
    t = iso(when or jc.utcnow())
    conn.execute("INSERT INTO collector_runs (collector, started_at, ended_at, ok, items, detail) VALUES "
                 "(?, ?, ?, ?, 1, ?)", (name, t, t, ok, json.dumps(detail) if detail is not None else None))
    conn.commit()


def set_settings(conn, **kw):
    return alerts.set_settings(conn, kw, actor="hil")


def dump_db(conn) -> str:
    """Todo o conteúdo de todas as tabelas, como texto (varredura de segredo)."""
    out = []
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        for row in conn.execute(f'SELECT * FROM "{name}"').fetchall():
            out.append(repr(tuple(row)))
    return "\n".join(out)
