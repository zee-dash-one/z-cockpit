import json
import math
from datetime import datetime, timezone

import pytest

from server.codex_adapter import CodexQuotaAdapter

NOW = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)
SAMPLED = int(NOW.timestamp())
RESET_5H = SAMPLED + 5 * 3600
RESET_WEEK = SAMPLED + 3 * 86400


def snapshot(windows, sampled_at=SAMPLED):
    return {"sampled_at": sampled_at, "windows": windows}


def window(minutes, used_pct, resets_at=RESET_5H):
    return {"minutes": minutes, "used_pct": used_pct, "resets_at": resets_at}


BOTH = [
    window(300, 11, RESET_5H),
    window(10080, 44, RESET_WEEK),
]


def test_normalizes_both_official_windows_into_the_shared_contract():
    reading = CodexQuotaAdapter().adapt(snapshot(BOTH), NOW)

    assert reading.provider == "codex:plan"
    assert reading.sampled_at == "2026-12-02T12:00:00Z"
    assert reading.available is True
    by_id = reading.by_id()
    assert set(by_id) == {"5h", "weekly"}

    five = by_id["5h"]
    assert five.id == "5h"
    assert five.duration_seconds == 5 * 3600
    assert five.used_pct == 11.0
    assert five.available_pct == 89.0
    assert five.resets_at == "2026-12-02T17:00:00Z"
    assert five.sampled_at == "2026-12-02T12:00:00Z"
    assert five.valid is True

    weekly = by_id["weekly"]
    assert weekly.id == "weekly"
    assert weekly.duration_seconds == 7 * 24 * 3600
    assert weekly.used_pct == 44.0
    assert weekly.available_pct == 56.0
    assert weekly.resets_at == "2026-12-05T12:00:00Z"
    assert weekly.valid is True


def test_contract_is_json_ready_and_exposes_only_normalized_fields():
    reading = CodexQuotaAdapter().adapt(snapshot(BOTH), NOW)
    assert reading.to_dict() == {
        "provider": "codex:plan",
        "sampled_at": "2026-12-02T12:00:00Z",
        "available": True,
        "windows": [
            {
                "id": "5h",
                "duration_seconds": 18000,
                "used_pct": 11.0,
                "available_pct": 89.0,
                "resets_at": "2026-12-02T17:00:00Z",
                "sampled_at": "2026-12-02T12:00:00Z",
                "valid": True,
            },
            {
                "id": "weekly",
                "duration_seconds": 604800,
                "used_pct": 44.0,
                "available_pct": 56.0,
                "resets_at": "2026-12-05T12:00:00Z",
                "sampled_at": "2026-12-02T12:00:00Z",
                "valid": True,
            },
        ],
    }


def test_remaining_percent_is_converted_once_to_used():
    reading = CodexQuotaAdapter().adapt(snapshot([
        {"minutes": 300, "remaining_pct": 99, "resets_at": RESET_5H},
        {"minutes": 10080, "remaining_pct": 40, "resets_at": RESET_WEEK},
    ]), NOW)

    by_id = reading.by_id()
    assert by_id["5h"].used_pct == 1.0
    assert by_id["5h"].available_pct == 99.0
    assert by_id["weekly"].used_pct == 60.0
    assert by_id["weekly"].available_pct == 40.0


def test_source_field_names_used_percent_and_remaining_percent_are_understood():
    used = CodexQuotaAdapter().adapt(snapshot([
        {"windowDurationMins": 300, "usedPercent": 11, "resetsAt": RESET_5H},
    ]), NOW)
    assert used.by_id()["5h"].used_pct == 11.0

    remaining = CodexQuotaAdapter().adapt(snapshot([
        {"windowDurationMins": 300, "remainingPercent": 99, "resetsAt": RESET_5H},
    ]), NOW)
    assert remaining.by_id()["5h"].used_pct == 1.0
    assert remaining.by_id()["5h"].available_pct == 99.0


def test_used_and_remaining_together_are_rejected_as_double_conversion():
    reading = CodexQuotaAdapter().adapt(snapshot([
        {"minutes": 300, "used_pct": 11, "remaining_pct": 99, "resets_at": RESET_5H},
        {"minutes": 10080, "used_pct": 44, "resets_at": RESET_WEEK},
    ]), NOW)
    assert [w.id for w in reading.windows] == ["weekly"]
    assert reading.by_id()["weekly"].used_pct == 44.0


def test_context_window_and_arbitrary_durations_are_excluded():
    reading = CodexQuotaAdapter().adapt(snapshot([
        {"minutes": 60, "used_pct": 30, "resets_at": RESET_5H},
        {"minutes": 43200, "used_pct": 70, "resets_at": RESET_WEEK},
        {"minutes": 300, "used_pct": 11, "resets_at": RESET_5H},
    ]), NOW)
    assert [w.id for w in reading.windows] == ["5h"]


def test_window_identified_by_duration_not_by_position():
    reading = CodexQuotaAdapter().adapt(snapshot([
        window(10080, 44, RESET_WEEK),
        window(300, 11, RESET_5H),
    ]), NOW)
    assert [w.id for w in reading.windows] == ["5h", "weekly"]


def test_reset_times_are_independent_and_expiry_affects_only_one_window():
    reading = CodexQuotaAdapter().adapt(snapshot([
        window(300, 11, SAMPLED + 60),
        window(10080, 44, RESET_WEEK),
    ]), datetime(2026, 12, 2, 12, 1, 1, tzinfo=timezone.utc))

    by_id = reading.by_id()
    assert by_id["5h"].valid is False
    assert by_id["5h"].resets_at == "2026-12-02T12:01:00Z"
    assert by_id["5h"].used_pct == 11.0
    assert by_id["weekly"].valid is True
    assert [w.id for w in reading.valid_windows()] == ["weekly"]
    assert reading.available is True


def test_zero_window_without_reset_is_valid_but_positive_without_reset_is_not():
    reading = CodexQuotaAdapter().adapt(snapshot([
        {"minutes": 300, "used_pct": 0, "resets_at": None},
        {"minutes": 10080, "used_pct": 44, "resets_at": None},
    ]), NOW)

    by_id = reading.by_id()
    assert by_id["5h"].valid is True
    assert by_id["5h"].resets_at is None
    assert by_id["weekly"].valid is False
    assert by_id["weekly"].resets_at is None


def test_malformed_window_entry_is_ignored_without_dropping_the_other_window():
    for bad in (
        "oops",
        {"minutes": 300, "used_pct": 11, "resets_at": RESET_5H, "extra": "no"},
        {"minutes": 300, "used_pct": None, "resets_at": RESET_5H},
        {"minutes": 300, "used_pct": True, "resets_at": RESET_5H},
        {"minutes": 300, "used_pct": math.nan, "resets_at": RESET_5H},
        {"minutes": 300, "used_pct": math.inf, "resets_at": RESET_5H},
        {"minutes": 300, "used_pct": 101, "resets_at": RESET_5H},
        {"minutes": 300, "used_pct": -1, "resets_at": RESET_5H},
        {"minutes": 300, "remaining_pct": -1, "resets_at": RESET_5H},
        {"minutes": 300, "remaining_pct": 101, "resets_at": RESET_5H},
        {"minutes": True, "used_pct": 11, "resets_at": RESET_5H},
        {"minutes": 300, "used_pct": 11},
        {"minutes": 300, "resets_at": RESET_5H},
        {"minutes": 300, "used_pct": 11, "usedPercent": 11, "resets_at": RESET_5H},
    ):
        reading = CodexQuotaAdapter().adapt(snapshot([
            bad,
            window(10080, 44, RESET_WEEK),
        ]), NOW)
        assert [w.id for w in reading.windows] == ["weekly"], bad
        assert reading.by_id()["weekly"].valid is True


def test_bad_reset_marks_window_invalid_but_keeps_collection_and_other_window():
    reading = CodexQuotaAdapter().adapt(snapshot([
        {"minutes": 300, "used_pct": 11, "resets_at": "not-a-date"},
        {"minutes": 10080, "used_pct": 44, "resets_at": True},
    ]), NOW)

    by_id = reading.by_id()
    assert by_id["5h"].valid is False
    assert by_id["5h"].resets_at is None
    assert by_id["weekly"].valid is False
    assert by_id["weekly"].resets_at is None
    assert reading.sampled_at == "2026-12-02T12:00:00Z"


def test_stale_or_future_collection_instant_invalidates_validity_per_window():
    stale = CodexQuotaAdapter().adapt(
        snapshot(BOTH, sampled_at=SAMPLED - 301), NOW)
    assert {w.id: w.valid for w in stale.windows} == {"5h": False, "weekly": False}
    assert stale.available is False

    future = CodexQuotaAdapter().adapt(
        snapshot(BOTH, sampled_at=SAMPLED + 1), NOW)
    assert future.available is False


def test_max_age_is_configurable():
    adapter = CodexQuotaAdapter(max_age_seconds=600)
    reading = adapter.adapt(snapshot(BOTH, sampled_at=SAMPLED - 400), NOW)
    assert reading.available is True


@pytest.mark.parametrize("doc", [
    None,
    "not json",
    {},
    snapshot("oops"),
    snapshot(BOTH, sampled_at=True),
    snapshot(BOTH, sampled_at=0),
    snapshot(BOTH, sampled_at="2026-12-02T12:00:00Z"),
    snapshot(BOTH, sampled_at=253402300800),
    {"sampled_at": SAMPLED, "windows": BOTH, "extra": 1},
    {"sampled_at": SAMPLED},
    {"windows": BOTH},
])
def test_divergent_snapshot_returns_unavailable(doc):
    assert CodexQuotaAdapter().adapt(doc, NOW) is None


def test_duplicate_official_window_is_rejected_as_divergent():
    assert CodexQuotaAdapter().adapt(snapshot([
        window(300, 11, RESET_5H),
        window(300, 12, RESET_5H),
    ]), NOW) is None


def test_snapshot_json_text_is_accepted():
    reading = CodexQuotaAdapter().adapt(json.dumps(snapshot(BOTH)), NOW)
    assert reading.available is True
    assert len(reading.windows) == 2


def test_naive_now_is_rejected():
    with pytest.raises(ValueError):
        CodexQuotaAdapter().adapt(snapshot(BOTH), datetime(2026, 12, 2, 12, 0, 0))


def test_constructor_validates_arguments():
    with pytest.raises(ValueError):
        CodexQuotaAdapter(max_age_seconds=0)
    with pytest.raises(ValueError):
        CodexQuotaAdapter(max_age_seconds=True)
    with pytest.raises(ValueError):
        CodexQuotaAdapter(provider="")
