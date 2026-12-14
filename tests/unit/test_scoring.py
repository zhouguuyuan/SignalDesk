from datetime import datetime, timezone

from backend.scoring.ranker import score_event
from backend.scoring.signals import momentum


def test_seven_factor_weights_and_configured_coverage():
    result = score_event(
        {
            "relevance": 100,
            "importance": 50,
            "momentum": 0,
            "momentum_samples": 3,
            "information_gap": 100,
            "timeliness": 50,
            "virality": 100,
            "producibility": 0,
        },
        "confirmed",
    )
    assert list(result["factors"]) == [
        "relevance",
        "importance",
        "momentum",
        "information_gap",
        "timeliness",
        "virality",
        "producibility",
    ]
    assert result["coverage"] == 1.0
    assert result["score"] == 65.0


def test_missing_domestic_observation_does_not_create_information_gap():
    result = score_event({"relevance": 100, "information_gap": None}, "unknown")
    assert result["factors"]["information_gap"] is None
    assert result["coverage"] == 0.15


def test_momentum_requires_three_real_samples():
    result = score_event({"momentum": 100, "momentum_samples": 2}, "unknown")
    assert result["factors"]["momentum"] is None
    result = score_event({"momentum": 100, "momentum_samples": 3}, "unknown")
    assert result["factors"]["momentum"] == 100


def test_configured_coverage_threshold_blocks_partial_high_score():
    result = score_event({"importance": 100}, "verified")
    assert result["score"] == 100.0
    assert result["coverage"] == 0.2
    assert result["coverage_threshold"] == 0.5
    assert result["notify"] is False


def test_unknown_credibility_never_notifies_official_breaking():
    result = score_event({"importance": 100}, "unknown", official_breaking=True)
    assert result["notify"] is False
    assert result["status"] == "candidate"


def test_verified_high_score_can_notify_without_official_breaking():
    factors = {
        name: 100
        for name in (
            "relevance",
            "importance",
            "momentum",
            "information_gap",
            "timeliness",
            "virality",
            "producibility",
        )
    }
    factors["momentum_samples"] = 3
    from backend.scoring.selection import assess_selection

    result = score_event(factors, "verified", selection=assess_selection("OpenAI introduces GPT-7"))
    assert result["notify"] is True
    # The scorer checks notification criteria only; the worker updates actual delivery status.
    assert result["status"] == "candidate"


def test_nonfinite_factors_are_missing_not_scores():
    result = score_event({"importance": float("nan"), "timeliness": float("inf")}, "unknown")
    assert result["factors"]["importance"] is None
    assert result["factors"]["timeliness"] is None
    assert result["score"] is None
    assert result["status"] == "observing"


def test_unconfirmed_official_breaking_never_pushes():
    factors = {
        name: 100
        for name in (
            "relevance",
            "importance",
            "momentum",
            "information_gap",
            "timeliness",
            "virality",
            "producibility",
        )
    }
    factors["momentum_samples"] = 3
    result = score_event(factors, "unconfirmed", official_breaking=True)
    assert result["notify"] is False
    assert result["status"] == "candidate"


def test_irregular_real_samples_do_not_use_regular_second_difference():
    samples = [
        {"value": 10, "at": datetime(2025, 1, 1, tzinfo=timezone.utc).isoformat()},
        {"value": 20, "at": datetime(2025, 1, 1, 1, tzinfo=timezone.utc).isoformat()},
        {"value": 40, "at": datetime(2025, 1, 1, 3, tzinfo=timezone.utc).isoformat()},
    ]
    value, count = momentum(samples)
    # The growth rate is 10 per hour throughout; ordinary second differences would incorrectly imply acceleration.
    assert value == 50
    assert count == 3
    accelerated = [dict(item) for item in samples]
    accelerated[-1]["value"] = 80
    assert momentum(accelerated)[0] > 50
    duplicate_time = [samples[0], samples[0], samples[-1]]
    assert momentum(duplicate_time)[0] is None
