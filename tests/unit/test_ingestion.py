from datetime import datetime, timezone

from backend.events.service import _interaction_count, _record_metric_observation
from backend.events import service
from backend.contracts import ArticleInput, BudgetExceeded


def test_real_interaction_observation_is_appended_to_article_metrics():
    observed = datetime(2025, 1, 1, 1, tzinfo=timezone.utc)
    metrics, samples = _record_metric_observation(
        {"likes": 2, "_interaction_samples": [{"value": 3, "at": "2025-01-01T00:00:00+00:00"}]},
        {"likes": 5, "comments": 1},
        observed,
    )
    assert metrics["likes"] == 5
    assert [item["value"] for item in samples] == [3.0, 6.0]
    assert samples[-1]["at"] == observed.isoformat()


def test_views_alone_are_not_fabricated_interactions():
    assert _interaction_count({"views": 1000}) is None
    metrics, samples = _record_metric_observation({}, {"views": 1000}, datetime.now(timezone.utc))
    assert "_interaction_samples" not in metrics
    assert samples == []


async def test_semantic_scoring_does_not_invent_heat(monkeypatch):
    from backend.llm import client

    async def configured(task, system, data, schema):
        assert task == "scoring"
        return {
            "relevance": 80,
            "importance": 70,
            "producibility": 90,
            "momentum": 100,
            "information_gap": 100,
            "virality": 100,
        }

    monkeypatch.setattr(client, "complete_json", configured)
    scores, warning = await service._semantic_score_status(
        ArticleInput(url="https://example.org/fixture", title="Test fixture", content="Fixture body text"),
        {"semantic_scoring": True, "factors": {"importance": 10}},
    )
    assert scores == {"relevance": 80, "producibility": 90}
    assert warning is None


async def test_semantic_scoring_budget_failure_is_observable(monkeypatch):
    from backend.llm import client

    async def unavailable(*args):
        raise BudgetExceeded("Fixture: insufficient budget")

    monkeypatch.setattr(client, "complete_json", unavailable)
    scores, warning = await service._semantic_score_status(
        ArticleInput(url="https://example.org/fixture", title="Test fixture", content="Fixture body text"),
        {"semantic_scoring": True},
    )
    assert scores == {}
    assert warning == "scoring_not_configured_or_budget_exceeded"


def test_real_interactions_need_explicit_virality_calibration():
    from backend.scoring.signals import calibrated_virality

    raw = _interaction_count({"likes": 1})
    assert calibrated_virality(raw, None) is None
    assert calibrated_virality(raw, {"low": 0, "high": 4}) == 25
    assert calibrated_virality(float("inf"), {"low": 0, "high": 4}) is None
