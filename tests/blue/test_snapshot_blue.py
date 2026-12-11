"""Azuis da tarefa 05: `snapshot.json` que o nginx serve quando a API está fora.

O arquivo é gravado ao fim de cada ciclo do `z-cockpit-collect.timer`, no diretório publicado
(`COCKPIT_WWW`, padrão `/opt/data/z-cockpit/www`), com o mesmo conteúdo de `/api/today`.
"""

from __future__ import annotations

import json
import stat

from server import collect, snapshot
from server.collectors import iso
from tests.conftest import NOW


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def published(tmp_path, monkeypatch):
    pub = tmp_path / "pub"
    pub.mkdir()
    monkeypatch.setenv("COCKPIT_WWW", str(pub))
    return pub


def test_snapshot_has_its_own_sampled_at_and_the_today_payload(conn, now, tmp_path, monkeypatch):
    pub = published(tmp_path, monkeypatch)

    path = snapshot.write_snapshot(conn, now=now)

    assert path == str(pub / "snapshot.json")
    data = read(pub / "snapshot.json")
    assert set(data) == {"sampled_at", "today"}
    assert data["sampled_at"] == iso(now)
    assert data["today"]["sampled_at"] == data["sampled_at"]
    assert [p["slug"] for p in data["today"]["active"]] == ["alpha", "beta"]
    assert data["today"]["parking_lot_count"] == 1
    # Exatamente o contrato de /api/today: nada a mais (sem segredo, sem tabela crua).
    assert set(data["today"]) == {
        "sampled_at", "active", "parking_lot_count", "warnings", "database_alerts",
        "network_alerts", "secret_alerts", "load",
    }


def test_snapshot_today_matches_the_api(conn, client, tmp_path, monkeypatch):
    pub = published(tmp_path, monkeypatch)
    snapshot.write_snapshot(conn, now=NOW)

    snap = read(pub / "snapshot.json")["today"]
    body = client.get("/api/today").json()
    for key in ("active", "parking_lot_count", "warnings", "database_alerts",
                "network_alerts", "secret_alerts", "load"):
        assert snap[key] == body[key], key


def test_snapshot_is_world_readable_and_leaves_no_temporary(conn, now, tmp_path, monkeypatch):
    pub = published(tmp_path, monkeypatch)

    snapshot.write_snapshot(conn, now=now)

    dest = pub / "snapshot.json"
    mode = stat.S_IMODE(dest.stat().st_mode)
    assert mode == 0o644, oct(mode)
    assert sorted(p.name for p in pub.iterdir()) == ["snapshot.json"]


def test_cycle_records_the_snapshot(conn, now, tmp_path, monkeypatch):
    pub = published(tmp_path, monkeypatch)

    summary = collect.run_cycle(now, only=["__none__"])

    assert summary["snapshot"] == str(pub / "snapshot.json")
    assert (pub / "snapshot.json").is_file()
    assert summary["ran"] == {}


def test_snapshot_failure_does_not_break_the_cycle(conn, now, tmp_path, monkeypatch):
    blocker = tmp_path / "www-is-a-file"
    blocker.write_text("not a directory", encoding="utf-8")
    monkeypatch.setenv("COCKPIT_WWW", str(blocker))

    summary = collect.run_cycle(now, only=["__none__"])

    assert summary["snapshot"].startswith("failed:")
    assert summary["ran"] == {}


def test_missing_directory_is_reported_without_inventing_a_path(conn, now, tmp_path, monkeypatch):
    monkeypatch.setenv("COCKPIT_WWW", str(tmp_path / "does-not-exist"))

    summary = collect.run_cycle(now, only=["__none__"])

    assert summary["snapshot"].startswith("failed:")
    assert not (tmp_path / "does-not-exist").exists()
