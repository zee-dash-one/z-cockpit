"""9Router replacement decisions using the public Radar catalog shape."""

import copy

import pytest

from server.router_policy import evaluate


CAPS = {
    "vision": True,
    "search": False,
    "reasoning": True,
    "contextWindow": 128_000,
    "maxOutput": 4096,
}


def _model(name, **changes):
    return {"id": f"groq/{name}", "provider": "groq", "slug": name, "caps": CAPS.copy(),
            "eligible": True, "active": True, "failed": False, "checked": True, **changes}


@pytest.fixture
def snapshot():
    combo = {"id": "code", "name": "Programação", "task": "coding", "auto": True,
             "revision": "r4", "models": ["groq/serving"]}
    models = [_model("serving", failed=True, checked=False), _model("similar"), _model("distant")]
    offers = [{"model": name, "provider": "Groq", "task": "Texto", "slug": name,
              "url": f"https://huggin-radar.pages.dev/modelos/{name}/"} for name in ("serving", "similar", "distant")]
    catalog = {"sources": {"Groq": {"stale": False, "expired": False}}, "offers": offers,
               "benchmark": {"scores": {"serving": {"coding": 70, "reasoning": 90},
                                        "similar": {"coding": 80, "reasoning": 65},
                                        "distant": {"coding": 91, "reasoning": 89}}}}
    return [combo], models, catalog


def test_persistent_failure_replaces_with_verified_similar_model_and_keeps_rank(snapshot):
    before = copy.deepcopy(snapshot)
    suggestions, changes, alerts = evaluate(*snapshot)
    assert changes == [{"combo_id": "code", "replace": "groq/serving", "model": "groq/similar"}]
    assert [(row["model"], row["rank"], row.get("replace")) for row in suggestions] == [
        ("groq/distant", 1, None), ("groq/similar", 2, "groq/serving"),
    ]
    assert suggestions[1]["source_url"].endswith("/similar/")
    assert alerts and alerts[0]["level"] == "warn"
    assert snapshot == before


@pytest.mark.parametrize(("part", "key", "value"), [
    ("combo", "auto", False), ("combo", "auto", "true"), ("combo", "task", "reasoning"),
    ("old", "failed", False), ("old", "eligible", False), ("old", "active", False),
    ("old", "checked", True), ("old", "caps", {**CAPS, "contextWindow": None}),
    ("new", "checked", False), ("new", "eligible", False), ("new", "active", False),
    ("new", "failed", True), ("new", "caps", {**CAPS, "contextWindow": 127_999}),
    ("new", "caps", {**CAPS, "maxOutput": 1024}), ("new", "caps", {**CAPS, "vision": False}),
    ("new", "caps", {**CAPS, "reasoning": None}), ("new", "caps", {**CAPS, "search": "false"}),
    ("new", "caps", {**CAPS, "maxOutput": True}),
])
def test_automatic_replacement_abstains_when_any_requirement_is_missing(snapshot, part, key, value):
    combos, models, catalog = snapshot
    # Remove the control candidate so the test isolates the specific failure mode.
    models.pop()
    {"combo": combos[0], "old": models[0], "new": models[1]}[part][key] = value
    _, changes, _ = evaluate(combos, models, catalog)
    assert not changes


def test_untested_or_unapproved_candidates_are_still_manual_suggestions(snapshot):
    combos, models, catalog = snapshot
    models[1].update(checked=False, eligible=False)
    suggestions, changes, alerts = evaluate(combos, models, catalog)
    assert not changes
    assert any(row["model"] == "groq/similar" for row in suggestions)
    assert alerts


def test_no_replacement_if_candidate_is_already_a_combo_fallback(snapshot):
    combos, models, catalog = snapshot
    combos[0]["models"].append("groq/similar")
    suggestions, changes, _ = evaluate(combos, models, catalog)
    assert not changes
    assert all(row["model"] != "groq/similar" for row in suggestions)


def test_replacement_skips_stale_or_mismatched_offers(snapshot):
    combos, models, catalog = snapshot
    catalog["sources"]["Groq"]["stale"] = True
    assert evaluate(combos, models, catalog)[:2] == ([], [])
    catalog["sources"]["Groq"]["stale"] = False
    catalog["offers"][1]["model"] = "someone-else"
    suggestions, changes, _ = evaluate(combos, models, catalog)
    assert not changes
    assert all(row["model"] != "groq/similar" for row in suggestions)


def test_missing_catalog_keeps_persistent_failure_alert(snapshot):
    combos, models, _ = snapshot
    suggestions, changes, alerts = evaluate(combos, models, None)
    assert suggestions == changes == []
    assert any(alert["title"] == "Falha persistente" for alert in alerts)


def test_chooses_at_most_one_substitution_per_combo_and_preserves_unmatched_models(snapshot):
    combos, models, catalog = snapshot
    combos[0]["models"].append("groq/distant")
    models[2].update(failed=True, checked=False)
    spare = _model("spare")
    models.append(spare)
    catalog["offers"].append({"model": "spare", "provider": "Groq", "task": "Texto", "slug": "spare"})
    catalog["benchmark"]["scores"]["spare"] = {"coding": 96}
    _, changes, _ = evaluate(combos, models, catalog)
    assert changes == [{"combo_id": "code", "replace": "groq/serving", "model": "groq/similar"}]
    assert combos[0]["models"] == ["groq/serving", "groq/distant"]


def test_declared_radar_variant_ids_prevent_inheriting_the_score_by_slug(snapshot):
    combos, models, catalog = snapshot
    catalog["benchmark"]["matches"] = {"serving": {"Groq": "serving"},
                                        "similar": {"Groq": "similar-awq"},
                                        "distant": {"Groq": "distant"}}
    suggestions, changes, _ = evaluate(combos, models, catalog)
    assert not changes
    assert [row["model"] for row in suggestions] == ["groq/distant"]
