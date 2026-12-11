"""Coletor das janelas oficiais do Codex: cinco horas e semanal, percentual utilizado e renovação."""

import importlib.util
import json
import os
from pathlib import Path

import pytest

NOW = 1_798_000_000
FIVE_H = 300
WEEKLY = 10080
RESET_5H = NOW + 3600
RESET_WEEK = NOW + 86400


@pytest.fixture
def collector():
    spec = importlib.util.spec_from_file_location(
        "codex_quota", Path("deploy/bin/codex-quota.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def window(minutes, used, reset):
    return {"windowDurationMins": minutes, "usedPercent": used, "resetsAt": reset}


def account(**overrides):
    payload = {
        "limitId": "codex",
        "planType": "plus",
        "primary": window(FIVE_H, 11, RESET_5H),
        "secondary": window(WEEKLY, 44, RESET_WEEK),
        "credits": {"balance": "private"},
        "individualLimit": {"remainingPercent": 80},
    }
    payload.update(overrides)
    return {"rateLimits": payload, "rateLimitsByLimitId": {"codex": payload}}


def test_keeps_used_percent_and_unix_reset_for_both_official_windows(collector):
    snapshot = collector.reduce_limits(account(), NOW)
    assert snapshot["sampled_at"] == NOW
    assert snapshot["windows"] == [
        {"minutes": FIVE_H, "used_pct": 11, "resets_at": RESET_5H},
        {"minutes": WEEKLY, "used_pct": 44, "resets_at": RESET_WEEK},
    ]
    dumped = json.dumps(snapshot)
    assert "private" not in dumped
    assert "remainingPercent" not in dumped
    assert "planType" not in dumped


def test_identifies_windows_by_duration_not_by_position(collector):
    snapshot = collector.reduce_limits(
        account(
            primary=window(WEEKLY, 44, RESET_WEEK),
            secondary=window(FIVE_H, 11, RESET_5H),
        ),
        NOW,
    )
    assert snapshot["windows"] == [
        {"minutes": FIVE_H, "used_pct": 11, "resets_at": RESET_5H},
        {"minutes": WEEKLY, "used_pct": 44, "resets_at": RESET_WEEK},
    ]


def test_reads_codex_limits_when_rate_limits_by_id_is_the_only_source(collector):
    payload = account()["rateLimits"]
    snapshot = collector.reduce_limits(
        {"rateLimits": None, "rateLimitsByLimitId": {"codex": payload}}, NOW
    )
    assert [row["minutes"] for row in snapshot["windows"]] == [FIVE_H, WEEKLY]


@pytest.mark.parametrize("broken", [
    None,
    {},
    window(FIVE_H, None, RESET_5H),
    window(FIVE_H, 11, None),
    window(FIVE_H, 11.5, RESET_5H),
    window(FIVE_H, True, RESET_5H),
    window(FIVE_H, 101, RESET_5H),
    window(FIVE_H, -1, RESET_5H),
    window(FIVE_H, 11, NOW),
    window(43200, 11, RESET_5H),
    "oops",
])
def test_partial_response_keeps_the_valid_window(collector, broken):
    snapshot = collector.reduce_limits(account(primary=broken), NOW)
    assert snapshot["windows"] == [
        {"minutes": WEEKLY, "used_pct": 44, "resets_at": RESET_WEEK},
    ]


def test_null_optional_maps_do_not_invent_windows(collector):
    snapshot = collector.reduce_limits(
        {"rateLimits": None, "rateLimitsByLimitId": None, "planType": "plus"}, NOW
    )
    assert snapshot["windows"] == []


class FakeStdout:
    def __init__(self, lines, hang=False):
        self._lines = list(lines)
        self.hang = hang
        self._r, self._w = os.pipe()
        if not hang:
            payload = "".join(self._lines).encode()
            if payload:
                os.write(self._w, payload)
            os.close(self._w)
            self._w = None

    def fileno(self):
        return self._r

    def readline(self):
        if self.hang:
            raise AssertionError("readline without timeout")
        if not self._lines:
            return ""
        return self._lines.pop(0)

    def close(self):
        os.close(self._r)
        if self._w is not None:
            os.close(self._w)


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
    def __init__(self, lines, hang=False):
        self.stdin = FakeStdin()
        self.stdout = FakeStdout(lines, hang=hang)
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


def rpc_ok(request_id, result):
    return json.dumps({"id": request_id, "result": result}) + "\n"


def test_collect_asks_only_initialize_and_rate_limits_read(collector, monkeypatch):
    proc = FakeProc([
        json.dumps({"method": "account/rateLimits/updated", "params": {}}) + "\n",
        rpc_ok(1, {"ok": True}),
        rpc_ok(2, account()),
    ])
    monkeypatch.setattr(collector.subprocess, "Popen", lambda *a, **k: proc)
    monkeypatch.setattr(collector.time, "time", lambda: NOW)
    snapshot = collector.collect()
    methods = [json.loads(line)["method"] for line in proc.stdin.written]
    assert methods == ["initialize", "account/rateLimits/read"]
    assert snapshot["windows"][0]["used_pct"] == 11
    assert proc.terminated is True


def test_collect_treats_auth_error_as_protocol_failure(collector, monkeypatch):
    proc = FakeProc([
        rpc_ok(1, {"ok": True}),
        json.dumps({
            "id": 2,
            "error": {"code": -32600, "message": "codex account authentication required to read rate limits"},
        }) + "\n",
    ])
    monkeypatch.setattr(collector.subprocess, "Popen", lambda *a, **k: proc)
    with pytest.raises(collector.CollectorUnavailable):
        collector.collect()


def test_collect_treats_eof_as_protocol_failure(collector, monkeypatch):
    proc = FakeProc([rpc_ok(1, {"ok": True})])
    monkeypatch.setattr(collector.subprocess, "Popen", lambda *a, **k: proc)
    with pytest.raises(collector.CollectorUnavailable):
        collector.collect()


def test_collect_times_out_instead_of_blocking_on_readline(collector, monkeypatch):
    proc = FakeProc([], hang=True)
    monkeypatch.setattr(collector.subprocess, "Popen", lambda *a, **k: proc)
    monkeypatch.setattr(collector, "TIMEOUT", 0.05)
    with pytest.raises((collector.CollectorUnavailable, TimeoutError)):
        collector.collect()
    assert proc.terminated is True


def test_main_prints_snapshot_on_success(collector, monkeypatch, capsys):
    monkeypatch.setattr(collector, "collect", lambda: {
        "sampled_at": NOW,
        "windows": [{"minutes": FIVE_H, "used_pct": 11, "resets_at": RESET_5H}],
    })
    assert collector.main() == 0
    assert json.loads(capsys.readouterr().out)["windows"][0]["used_pct"] == 11


def test_main_failure_does_not_print_empty_snapshot(collector, monkeypatch, capsys):
    def boom():
        raise collector.CollectorUnavailable("timeout")

    monkeypatch.setattr(collector, "collect", boom)
    monkeypatch.setattr(
        collector, "recent_session_limits",
        lambda root, now: {"sampled_at": 0, "windows": []},
    )
    assert collector.main() == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "codex-quota:" in captured.err


def test_main_valid_response_without_window_is_unavailable(collector, monkeypatch, capsys):
    monkeypatch.setattr(collector, "collect", lambda: {"sampled_at": NOW, "windows": []})
    monkeypatch.setattr(
        collector, "recent_session_limits",
        lambda root, now: {"sampled_at": 0, "windows": []},
    )
    assert collector.main() == 1
    assert capsys.readouterr().out == ""


def test_main_uses_plan_b_only_when_it_has_windows(collector, monkeypatch, capsys):
    def boom():
        raise collector.CollectorUnavailable("eof")

    monkeypatch.setattr(collector, "collect", boom)
    monkeypatch.setattr(
        collector, "recent_session_limits",
        lambda root, now: {
            "sampled_at": NOW - 10,
            "windows": [{"minutes": WEEKLY, "used_pct": 44, "resets_at": RESET_WEEK}],
        },
    )
    assert collector.main() == 0
    assert json.loads(capsys.readouterr().out)["windows"][0]["minutes"] == WEEKLY
