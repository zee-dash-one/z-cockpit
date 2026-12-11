"""Abuso do coletor Codex: método que altera a conta, linha enorme e vazamento."""

import importlib.util
import json
import os
import threading
from pathlib import Path

import pytest


@pytest.fixture
def collector():
    spec = importlib.util.spec_from_file_location(
        "codex_quota", Path("deploy/bin/codex-quota.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeStdout:
    def __init__(self, lines):
        self._lines = list(lines)
        self._r, self._w = os.pipe()
        payload = "".join(self._lines).encode()
        if payload:
            def feed():
                os.write(self._w, payload)
                os.close(self._w)
            threading.Thread(target=feed, daemon=True).start()
        else:
            os.close(self._w)

    def fileno(self):
        return self._r

    def readline(self):
        if not self._lines:
            return ""
        return self._lines.pop(0)

    def close(self):
        os.close(self._r)


class FakeStdin:
    def __init__(self):
        self.written = []

    def write(self, data):
        self.written.append(data)

    def flush(self):
        return None

    def close(self):
        return None


class FakeProc:
    def __init__(self, lines):
        self.stdin = FakeStdin()
        self.stdout = FakeStdout(lines)
        self.terminated = False

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0

    def poll(self):
        return 0 if self.terminated else None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.terminate()
        self.stdout.close()
        return False


def test_collector_never_calls_reset_credit_consume(collector, monkeypatch):
    payload = {
        "limitId": "codex",
        "primary": {"windowDurationMins": 300, "usedPercent": 11, "resetsAt": 2_000_000_000},
        "secondary": {"windowDurationMins": 10080, "usedPercent": 44, "resetsAt": 2_000_500_000},
    }
    proc = FakeProc([
        json.dumps({"id": 1, "result": {}}) + "\n",
        json.dumps({"id": 2, "result": {"rateLimits": payload}}) + "\n",
    ])
    monkeypatch.setattr(collector.subprocess, "Popen", lambda *a, **k: proc)
    monkeypatch.setattr(collector.time, "time", lambda: 1_999_999_900)
    collector.collect()
    blob = b"".join(
        chunk if isinstance(chunk, bytes) else chunk.encode()
        for chunk in proc.stdin.written
    ).decode()
    assert "account/rateLimitResetCredit/consume" not in blob
    assert "consume" not in blob


def test_oversized_protocol_line_is_refused(collector, monkeypatch):
    proc = FakeProc(["{" + ("a" * 2_000_000) + "}\n"])
    monkeypatch.setattr(collector.subprocess, "Popen", lambda *a, **k: proc)
    with pytest.raises(collector.CollectorUnavailable):
        collector.collect()


def test_main_does_not_echo_protocol_error_payload(collector, monkeypatch, capsys):
    def boom():
        raise collector.CollectorUnavailable("codex account authentication required")

    monkeypatch.setattr(collector, "collect", boom)
    monkeypatch.setattr(
        collector, "recent_session_limits",
        lambda root, now: {"sampled_at": 0, "windows": []},
    )
    assert collector.main() == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "authentication required" not in captured.err
    assert "token" not in captured.err.lower()
