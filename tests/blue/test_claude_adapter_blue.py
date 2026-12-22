import json
import math
from datetime import datetime, timedelta, timezone

import pytest

from server.claude_adapter import ClaudeQuotaAdapter
from server.quota_contract import QuotaWindow, WINDOWS, make_window

NOW = datetime(2026, 12, 2, 12, 0, 0, tzinfo=timezone.utc)


def snapshot(windows, sampled_at="2026-12-02T12:00:00Z", version=2):
    return {"v": version, "sampled_at": sampled_at, "windows": windows}


BOTH = {
    "5h": {"utilization": 51, "resets_at": "2026-12-02T18:40:00+00:00"},
    "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
}


def test_normalizes_both_windows_into_the_shared_contract():
    reading = ClaudeQuotaAdapter().adapt(snapshot(BOTH), NOW)

    assert reading.provider == "claude:plan"
    assert reading.sampled_at == "2026-12-02T12:00:00Z"
    assert reading.available is True
    by_id = reading.by_id()
    assert set(by_id) == {"5h", "weekly"}

    five = by_id["5h"]
    assert five.id == "5h"
    assert five.duration_seconds == 5 * 3600
    assert five.used_pct == 51.0
    assert five.available_pct == 49.0
    assert five.resets_at == "2026-12-02T18:40:00Z"
    assert five.sampled_at == "2026-12-02T12:00:00Z"
    assert five.valid is True

    weekly = by_id["weekly"]
    assert weekly.id == "weekly"
    assert weekly.duration_seconds == 7 * 24 * 3600
    assert weekly.used_pct == 84.0
    assert weekly.available_pct == 16.0
    assert weekly.resets_at == "2026-12-03T04:00:00Z"
    assert weekly.valid is True


def test_contract_is_json_ready_and_exposes_only_normalized_fields():
    reading = ClaudeQuotaAdapter().adapt(snapshot(BOTH), NOW)
    doc = reading.to_dict()
    assert doc == {
        "provider": "claude:plan",
        "sampled_at": "2026-12-02T12:00:00Z",
        "available": True,
        "windows": [
            {
                "id": "5h",
                "duration_seconds": 18000,
                "used_pct": 51.0,
                "available_pct": 49.0,
                "resets_at": "2026-12-02T18:40:00Z",
                "sampled_at": "2026-12-02T12:00:00Z",
                "valid": True,
            },
            {
                "id": "weekly",
                "duration_seconds": 604800,
                "used_pct": 84.0,
                "available_pct": 16.0,
                "resets_at": "2026-12-03T04:00:00Z",
                "sampled_at": "2026-12-02T12:00:00Z",
                "valid": True,
            },
        ],
    }
    dumped = json.dumps(doc)
    assert "credential" not in dumped and "subscription" not in dumped


def test_reset_times_are_independent_and_expiry_affects_only_one_window():
    reading = ClaudeQuotaAdapter().adapt(snapshot({
        "5h": {"utilization": 51, "resets_at": "2026-12-02T11:00:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-05T04:00:00Z"},
    }), NOW)

    by_id = reading.by_id()
    assert by_id["5h"].valid is False
    assert by_id["5h"].resets_at == "2026-12-02T11:00:00Z"
    assert by_id["5h"].used_pct == 51.0
    assert by_id["weekly"].valid is True
    assert [w.id for w in reading.valid_windows()] == ["weekly"]
    assert reading.available is True


def test_reset_between_sampling_and_now_does_not_leak_into_the_other_window():
    doc = snapshot({
        "5h": {"utilization": 51, "resets_at": "2026-12-02T12:30:00Z"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
    }, sampled_at="2026-12-02T12:20:00Z")
    # Antes do reset das 5h, ambas válidas; depois, só a semanal continua válida.
    before = ClaudeQuotaAdapter().adapt(
        doc, datetime(2026, 12, 2, 12, 29, 59, tzinfo=timezone.utc))
    after = ClaudeQuotaAdapter().adapt(
        doc, datetime(2026, 12, 2, 12, 30, 1, tzinfo=timezone.utc))

    assert before.by_id()["5h"].valid is True
    assert after.by_id()["5h"].valid is False
    assert after.by_id()["weekly"].valid is True


def test_inactive_zero_window_without_reset_is_valid_but_positive_without_reset_is_not():
    reading = ClaudeQuotaAdapter().adapt(snapshot({
        "5h": {"utilization": 0, "resets_at": None},
        "weekly": {"utilization": 84, "resets_at": None},
    }), NOW)

    by_id = reading.by_id()
    assert by_id["5h"].valid is True
    assert by_id["5h"].used_pct == 0.0
    assert by_id["5h"].available_pct == 100.0
    assert by_id["5h"].resets_at is None
    assert by_id["weekly"].valid is False
    assert by_id["weekly"].resets_at is None
    assert by_id["weekly"].used_pct == 84.0


def test_partial_snapshot_and_missing_window_fields_are_tolerated():
    reading = ClaudeQuotaAdapter().adapt(snapshot({
        "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
    }), NOW)
    assert [w.id for w in reading.windows] == ["weekly"]
    assert reading.available is True

    missing_fields = ClaudeQuotaAdapter().adapt(snapshot({
        "5h": {"utilization": 51},
        "weekly": {"resets_at": "2026-12-03T04:00:00Z"},
    }), NOW)
    assert missing_fields.windows == ()
    assert missing_fields.available is False


def test_malformed_window_entry_is_ignored_without_dropping_the_other_window():
    for bad in (
        "oops",
        {"utilization": 51, "resets_at": "2026-12-02T18:40:00Z", "extra": "no"},
        {"utilization": None, "resets_at": "2026-12-02T18:40:00Z"},
        {"utilization": True, "resets_at": "2026-12-02T18:40:00Z"},
        {"utilization": math.nan, "resets_at": "2026-12-02T18:40:00Z"},
        {"utilization": 101, "resets_at": "2026-12-02T18:40:00Z"},
        {"utilization": -1, "resets_at": "2026-12-02T18:40:00Z"},
    ):
        reading = ClaudeQuotaAdapter().adapt(snapshot({
            "5h": bad,
            "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00Z"},
        }), NOW)
        assert [w.id for w in reading.windows] == ["weekly"], bad
        assert reading.by_id()["weekly"].valid is True


def test_bad_reset_marks_window_invalid_but_keeps_collection_and_other_window():
    reading = ClaudeQuotaAdapter().adapt(snapshot({
        "5h": {"utilization": 51, "resets_at": "not-a-date"},
        "weekly": {"utilization": 84, "resets_at": "2026-12-03T04:00:00"},
    }), NOW)

    by_id = reading.by_id()
    assert by_id["5h"].valid is False
    assert by_id["5h"].resets_at is None
    assert by_id["weekly"].valid is False
    assert by_id["weekly"].resets_at is None
    assert reading.sampled_at == "2026-12-02T12:00:00Z"


def test_stale_or_future_collection_instant_invalidates_validity_per_window():
    stale = ClaudeQuotaAdapter().adapt(
        snapshot(BOTH, sampled_at="2026-12-02T11:30:00Z"), NOW)
    assert {w.id: w.valid for w in stale.windows} == {"5h": False, "weekly": False}
    assert stale.available is False

    future = ClaudeQuotaAdapter().adapt(
        snapshot(BOTH, sampled_at="2026-12-02T12:00:01Z"), NOW)
    assert future.available is False


def test_sampled_at_with_offset_is_normalized_to_utc():
    reading = ClaudeQuotaAdapter().adapt(
        snapshot(BOTH, sampled_at="2026-12-02T09:00:00-03:00"), NOW)
    assert reading.sampled_at == "2026-12-02T12:00:00Z"
    assert reading.by_id()["5h"].sampled_at == "2026-12-02T12:00:00Z"


@pytest.mark.parametrize("doc", [
    None,
    "not json",
    {},
    snapshot(BOTH, version=1),
    snapshot(BOTH, version=True),
    snapshot({"5h": {"utilization": 51, "resets_at": None}, "fable": {"utilization": 1, "resets_at": None}}),
    {"v": 2, "sampled_at": "2026-12-02T12:00:00Z", "windows": "oops"},
    {"v": 2, "windows": BOTH},
    {"v": 2, "sampled_at": "2026-12-02 12:00:00", "windows": BOTH},
    {"v": 2, "sampled_at": "yesterday", "windows": BOTH},
    {"v": 2, "sampled_at": "2026-12-02T12:00:00Z", "windows": BOTH, "extra": 1},
])
def test_divergent_snapshot_returns_unavailable(doc):
    assert ClaudeQuotaAdapter().adapt(doc, NOW) is None


def test_snapshot_json_text_is_accepted():
    reading = ClaudeQuotaAdapter().adapt(json.dumps(snapshot(BOTH)), NOW)
    assert reading.available is True
    assert len(reading.windows) == 2


def test_contract_rejects_inconsistent_window_values():
    with pytest.raises(ValueError):
        make_window("5h", used_pct=101, resets_at=None, sampled_at="2026-12-02T12:00:00Z", valid=True)
    with pytest.raises(ValueError):
        make_window("5h", used_pct=True, resets_at=None, sampled_at="2026-12-02T12:00:00Z", valid=True)
    with pytest.raises(ValueError):
        make_window("unknown", used_pct=1, resets_at=None, sampled_at="2026-12-02T12:00:00Z", valid=True)
    window = make_window("5h", used_pct=30, resets_at=None, sampled_at="2026-12-02T12:00:00Z", valid=False)
    assert isinstance(window, QuotaWindow)
    assert window.available_pct == 70.0
    with pytest.raises(ValueError):
        QuotaWindow(id="5h", duration_seconds=18000, used_pct=30, available_pct=71,
                    resets_at=None, sampled_at="2026-12-02T12:00:00Z", valid=True)


def test_window_catalog_has_identifiers_and_durations():
    assert WINDOWS["5h"].duration_seconds == 5 * 60 * 60
    assert WINDOWS["weekly"].duration_seconds == 7 * 24 * 60 * 60
