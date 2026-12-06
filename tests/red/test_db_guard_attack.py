"""Vermelhos da guarda do banco de produção (incidente de 05/12/2026: um teste desfez o COCKPIT_DB).

Nenhum teste pode abrir /opt/data/z-cockpit/cockpit.db, nem por engano: nem sem COCKPIT_DB, nem depois de um
monkeypatch.undo(), nem pelo tick, nem pela CLI das rotinas.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from server import db
from tests.conftest import GUARD_DEFAULT_DB, ProductionDbTouched

PROD = "/opt/data/z-cockpit/cockpit.db"


def test_default_path_is_the_guard_not_production(monkeypatch):
    monkeypatch.delenv("COCKPIT_DB", raising=False)
    assert db.db_path() == GUARD_DEFAULT_DB
    with pytest.raises(sqlite3.OperationalError):          # caminho inexistente: falha, nunca cai na produção
        db.connect()


def test_guard_survives_monkeypatch_undo(monkeypatch):
    monkeypatch.delenv("COCKPIT_DB", raising=False)
    monkeypatch.undo()                                     # o que o teste do incidente fez
    monkeypatch.delenv("COCKPIT_DB", raising=False)
    assert db.db_path() != PROD


@pytest.mark.parametrize("target", [PROD, Path(PROD), f"file:{PROD}?mode=ro", f"file://{PROD}",
                                    "/opt/data/z-cockpit/../z-cockpit/cockpit.db", "/opt/data/z-cockpit/outro.db"])
def test_sqlite_connect_refuses_production(target):
    with pytest.raises(ProductionDbTouched):
        sqlite3.connect(target, uri=str(target).startswith("file:"))


def test_explicit_production_env_is_refused(monkeypatch):
    monkeypatch.setenv("COCKPIT_DB", PROD)
    with pytest.raises(ProductionDbTouched):
        db.connect()
    with pytest.raises(ProductionDbTouched):
        db.migrate()


def test_tick_and_cli_without_env_never_reach_production(monkeypatch):
    from server import routines, routines_cli

    monkeypatch.delenv("COCKPIT_DB", raising=False)
    with pytest.raises(sqlite3.OperationalError):
        routines.tick()
    with pytest.raises(sqlite3.OperationalError):
        routines_cli.main(["seed-examples"])
