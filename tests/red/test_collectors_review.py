"""Achados da revisão externa (opencode, 02/12/2026) que procederam."""

import fcntl

from server import collect
from server.collectors._util import redact


def test_redact_strips_ansi_and_nul():
    raw = "erro \x1b[31mVERMELHO\x1b[0m\x00 fim\x07 token=abc"
    out = redact(raw)
    assert "\x1b" not in out and "\x00" not in out and "\x07" not in out
    assert "abc" not in out
    assert "VERMELHO" in out


def test_redact_keeps_newline_and_tab():
    assert redact("a\nb\tc") == "a\nb\tc"


def test_second_collect_exits_while_first_holds_lock(tmp_path, monkeypatch, conn):
    lock = tmp_path / "c.lock"
    monkeypatch.setenv("COCKPIT_COLLECT_LOCK", str(lock))
    called = []
    monkeypatch.setattr(collect, "run_cycle", lambda *a, **k: called.append(1) or {})
    with open(lock, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert collect.main(["--once"]) == 0
    assert called == []
    assert collect.main(["--once"]) == 0
    assert called == [1]
