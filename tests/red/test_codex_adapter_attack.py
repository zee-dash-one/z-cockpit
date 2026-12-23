"""Abuso do adapter Codex: entradas hostis não derrubam, não inventam janela e não vazam dados."""

import json
import math
from datetime import datetime, timezone

import pytest

from server.codex_adapter import CodexQuotaAdapter

NOW = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)
SAMPLED = int(NOW.timestamp())
RESET_5H = SAMPLED + 3600


@pytest.mark.parametrize("value", [
    None, True, False, -1, 101, math.nan, math.inf, -math.inf, "11", [], {},
])
def test_invalid_percent_values_never_become_windows(value):
    reading = CodexQuotaAdapter().adapt({
        "sampled_at": SAMPLED,
        "windows": [{"minutes": 300, "used_pct": value, "resets_at": RESET_5H}],
    }, NOW)
    assert reading.windows == ()
    assert reading.available is False


@pytest.mark.parametrize("entry", [
    {"minutes": 300, "used_pct": 11, "remaining_pct": 89, "resets_at": RESET_5H},
    {"minutes": 300, "usedPercent": 11, "remainingPercent": 89, "resetsAt": RESET_5H},
    {"minutes": 300, "used_pct": 11, "available_pct": 89, "resets_at": RESET_5H},
    {"minutes": 300, "used_pct": 11, "resets_at": RESET_5H, "context": {"window": 200000}},
    {"context": True, "minutes": 300, "used_pct": 11, "resets_at": RESET_5H},
])
def test_double_conversion_and_context_fields_are_refused(entry):
    reading = CodexQuotaAdapter().adapt({"sampled_at": SAMPLED, "windows": [entry]}, NOW)
    assert reading.windows == ()


def test_remaining_is_not_converted_twice():
    reading = CodexQuotaAdapter().adapt({
        "sampled_at": SAMPLED,
        "windows": [{"minutes": 300, "remaining_pct": 99, "resets_at": RESET_5H}],
    }, NOW)
    five = reading.by_id()["5h"]
    assert five.used_pct == 1.0
    assert five.available_pct == 99.0
    assert five.used_pct + five.available_pct == 100.0


def test_hostile_snapshot_shapes_return_unavailable():
    for doc in (
        [],
        [{"sampled_at": SAMPLED}],
        123,
        b"\xff\xfe",
        '{"sampled_at": 1, "windows": [',
        {"sampled_at": SAMPLED, "windows": {"5h": {"used_pct": 11}}},
        {"sampled_at": SAMPLED, "windows": [None, 1, "x"]},
    ):
        result = CodexQuotaAdapter().adapt(doc, NOW)
        if isinstance(doc, dict) and isinstance(doc.get("windows"), list):
            assert result is not None and result.windows == ()
        else:
            assert result is None, doc


def test_normalized_output_has_no_source_payload():
    reading = CodexQuotaAdapter().adapt({
        "sampled_at": SAMPLED,
        "windows": [{"minutes": 300, "used_pct": 11, "resets_at": RESET_5H}],
    }, NOW)
    dumped = json.dumps(reading.to_dict())
    assert "remaining" not in dumped
    assert "context" not in dumped
    assert "credential" not in dumped
