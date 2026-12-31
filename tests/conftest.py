"""Fixtures comuns: banco temporário por teste (nunca o de produção) e TestClient."""

from __future__ import annotations

import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

NOW = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)

# ------------------------------------------------------------------ guarda do banco de produção
# Incidente (05/12/2026): um teste desfez o COCKPIT_DB (monkeypatch.undo) e o padrão de produção voltou a valer.
# A guarda é instalada UMA vez, no import do conftest (fora do monkeypatch, então nenhum undo() a desfaz):
# 1) o padrão de `server.db` aponta para um caminho inexistente (abrir falha em vez de cair na produção);
# 2) `sqlite3.connect` recusa qualquer caminho dentro da pasta de dados de produção.
PROD_DATA_DIR = "/opt/data/z-cockpit"
GUARD_DEFAULT_DB = "/nonexistent/z-cockpit-test-guard/GUARD-default-db.sqlite"


class ProductionDbTouched(RuntimeError):
    pass


def _db_target(database) -> str:
    raw = os.fsdecode(database) if isinstance(database, (str, bytes, os.PathLike)) else str(database)
    if raw.startswith("file:"):
        raw = raw[5:].split("?", 1)[0]
        if raw.startswith("//"):
            raw = raw[2:]
    return os.path.realpath(raw) if raw and raw != ":memory:" else raw


def _is_production(database) -> bool:
    target = _db_target(database)
    prod = os.path.realpath(PROD_DATA_DIR)
    return target == prod or target.startswith(prod + os.sep) or target.startswith(PROD_DATA_DIR + "/")


_real_sqlite_connect = sqlite3.connect


def _guarded_connect(database, *args, **kwargs):
    if _is_production(database):
        raise ProductionDbTouched(f"teste tentou abrir o banco de produção: {database!r}")
    return _real_sqlite_connect(database, *args, **kwargs)


if getattr(sqlite3.connect, "__name__", "") != "_guarded_connect":
    sqlite3.connect = _guarded_connect

import server.db as _server_db  # noqa: E402

assert _server_db.DEFAULT_DB.startswith(PROD_DATA_DIR + "/"), "o padrão de produção mudou: revise a guarda"
_server_db.DEFAULT_DB = GUARD_DEFAULT_DB


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("COCKPIT_DB", str(tmp_path / "cockpit.db"))
    monkeypatch.setenv("COCKPIT_READONLY", "0")
    monkeypatch.setenv("COCKPIT_BUSY_TIMEOUT_MS", "300")
    # Autenticação: os testes usam o provedor stub (X-Actor). Os testes de auth trocam para local.
    monkeypatch.setenv("COCKPIT_AUTH_MODE", "stub")
    monkeypatch.setenv("COCKPIT_AUTH_STUB_ACK", "i-know-this-is-insecure")
    monkeypatch.delenv("COCKPIT_AUTH_READS", raising=False)
    # Jobs/runner: nunca os caminhos de produção, nada executável por padrão.
    monkeypatch.setenv("COCKPIT_PRODUCER_TOKEN_FILE", str(tmp_path / "no-producer.token"))
    monkeypatch.setenv("COCKPIT_JOB_TARGETS_FILE", str(tmp_path / "no-targets.json"))
    monkeypatch.setenv("COCKPIT_JOB_LOG_DIR", str(tmp_path / "joblogs"))
    monkeypatch.setenv("COCKPIT_AGENT_FALLBACK", str(tmp_path / "no-agent-fallback.sh"))
    monkeypatch.setenv("COCKPIT_SYSTEMCTL", str(tmp_path / "no-systemctl"))
    monkeypatch.setenv("COCKPIT_AGENT_CONTROL", str(tmp_path / "no-agent-control.sh"))
    # OpenCode: trava e ritmo temporários por teste (nunca o arquivo de produção).
    monkeypatch.setenv("COCKPIT_OPENCODE_PACE_FILE", str(tmp_path / "opencode-pace.lock"))
    monkeypatch.setenv("COCKPIT_OPENCODE_INTERVAL", "0")
    monkeypatch.setenv("COCKPIT_OPENCODE_BACKOFF", "0")
    monkeypatch.setenv("COCKPIT_TRAFFIC_SAMPLER", "0")   # sem thread lendo /sys real nos testes
    # Diretório publicado (snapshot.json): nunca o de produção durante os testes.
    monkeypatch.setenv("COCKPIT_WWW", str(tmp_path / "www"))
    (tmp_path / "www").mkdir()
    # Inventário de scripts: nunca o arquivo real do servidor.
    monkeypatch.setenv("COCKPIT_SCRIPT_CANDIDATES", str(tmp_path / "no-script-candidates.json"))
    monkeypatch.setenv("COCKPIT_SCRIPT_CATALOG", str(tmp_path / "no-script-catalog.json"))
    # Cofre: nunca o socket real (/run/z-vault) nem um token real; sem arquivo de token = não configurado.
    monkeypatch.setenv("COCKPIT_ZVAULT_SOCKET", str(tmp_path / "no-zvault.sock"))
    monkeypatch.delenv("COCKPIT_ZVAULT_TOKEN_FILE", raising=False)
    monkeypatch.setattr("server.config.ZVAULT_SOCKET_DEFAULT", str(tmp_path / "GUARD-default-zvault-socket"))
    for var in ("COCKPIT_BACKUP_DIR", "COCKPIT_NOTIFICATIONS_DB", "COCKPIT_DOCKER_MAP", "COCKPIT_DOCKER_MAP_FILE",
                "COCKPIT_RATE_LIMITER"):
        monkeypatch.delenv(var, raising=False)
    from server.db import migrate

    migrate()


@pytest.fixture
def now():
    return NOW


@pytest.fixture
def conn():
    from server.db import connect

    c = connect()
    c.executemany(
        "INSERT INTO projects (slug, name, is_active, parking_lot, next_action, stage) VALUES (?,?,?,?,?,?)",
        [("alpha", "Alpha", 1, 0, "fazer x", "producao"),
         ("beta", "Beta", 1, 0, None, "mvp"),
         ("gamma", "Gamma", 0, 1, None, "ideia")],
    )
    c.commit()
    yield c
    c.close()


@pytest.fixture
def pid(conn):
    return {r["slug"]: r["id"] for r in conn.execute("SELECT id, slug FROM projects")}


@pytest.fixture
def client(conn):
    from fastapi.testclient import TestClient

    from server.app import app

    with TestClient(app) as c:
        yield c


def add_link(conn, project_id, url, env="prod", internal=0):
    cur = conn.execute("INSERT INTO project_links (project_id, kind, url, env, internal) VALUES (?, 'deploy', ?, ?, ?)",
                       (project_id, url, env, internal))
    conn.commit()
    return cur.lastrowid


def add_access(conn, project_id, path, is_git=1):
    conn.execute("INSERT OR REPLACE INTO project_access (project_id, local_path, is_git) VALUES (?,?,?)",
                 (project_id, str(path), is_git))
    conn.commit()
