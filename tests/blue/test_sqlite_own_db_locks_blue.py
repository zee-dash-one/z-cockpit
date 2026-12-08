"""Reading a header by hand must never touch the cockpit's own database files.

Closing any descriptor on a file drops every POSIX lock the process holds on it, SQLite's included; another process
then deletes the WAL that is still in use. This corrupted cockpit.db twice (06 and 07/12/2026).
"""
import os
import subprocess
import sys

import pytest

from server.collectors.sqlite import has_sqlite_header, is_wal_header
from server.db import connect

OTHER = "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute('insert into t values(1)'); c.commit(); c.close()"


@pytest.fixture
def own_db(tmp_path, monkeypatch):
    path = str(tmp_path / "cockpit.db")
    monkeypatch.setenv("COCKPIT_DB", path)
    conn = connect()
    conn.execute("create table t(v)")
    conn.commit()
    conn.execute("select * from t").fetchall()
    yield path
    conn.close()


def _wal_survives_another_process(path: str) -> bool:
    subprocess.run([sys.executable, "-c", OTHER, path], check=True, timeout=30)
    return os.path.exists(path + "-wal")


def test_header_checks_keep_the_locks_of_our_own_database(own_db):
    assert has_sqlite_header(own_db) is True
    assert is_wal_header(own_db) is True
    assert _wal_survives_another_process(own_db)


def test_another_name_for_the_same_file_is_also_protected(own_db, tmp_path):
    alias = str(tmp_path / "alias.db")
    os.link(own_db, alias)
    assert has_sqlite_header(alias) is True
    assert is_wal_header(alias) is True
    assert _wal_survives_another_process(own_db)


def test_other_databases_are_still_read(own_db, tmp_path):
    other = tmp_path / "not-a-db"
    other.write_bytes(b"plain text, long enough to have a header")
    assert has_sqlite_header(str(other)) is False
    assert is_wal_header(str(other)) is False
