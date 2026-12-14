# Deliberate multilingual input coverage; product copy and test descriptions are English.
"""Deterministic eligibility for AI and custom topic profiles, including Unicode input data."""
from backend.pipeline.config import PipelineConfig, TopicConfig
from backend.pipeline import topics
from backend.preferences.service import classify
from backend.scoring.selection import assess_selection, notification_allowed


def _config(**kwargs):
    return PipelineConfig(topic=TopicConfig(**kwargs))


def test_ai_profile_keeps_legacy_selection_and_compatibility_fields(monkeypatch):
    monkeypatch.setattr(topics, "get_pipeline_config", lambda: _config())
    result = assess_selection("OpenAI introduces GPT-7")
    assert result["topic_id"] == "ai"
    assert result["ai_relevant"] is True
    assert result["recommended"] is True
    assert result["eligible"] is True
    assert result["importance"] >= 80


def test_strategy_compatibility_is_only_used_when_strategy_is_omitted():
    assert TopicConfig(id="ai").selection_strategy == "ai_major"
    assert TopicConfig(id="renamed", selection_strategy="ai_major").selection_strategy == "ai_major"
    assert TopicConfig(id="ai", selection_strategy="keywords").selection_strategy == "keywords"
    assert TopicConfig(id="climate").selection_strategy == "keywords"


def test_ai_categories_are_consumed_by_selection(monkeypatch):
    monkeypatch.setattr(topics, "get_pipeline_config", lambda: _config(categories=["research_breakthrough"]))
    result = assess_selection("OpenAI introduces GPT-7")
    assert result["category"] == "model_release"
    assert not result["eligible"] and not result["topic_admitted"]


def test_explicit_ai_strategy_survives_renamed_id(monkeypatch):
    monkeypatch.setattr(topics, "get_pipeline_config", lambda: _config(
        id="frontier", selection_strategy="ai_major", categories=["model_release"],
    ))
    result = assess_selection("OpenAI introduces GPT-7")
    assert result["topic_id"] == "frontier"
    assert result["eligible"] and result["category"] == "model_release"


def test_instance_topic_minimum_importance_overrides_scoring_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr(topics, "get_pipeline_config", lambda: _config(minimum_importance=96))
    monkeypatch.setattr(topics, "instance_path", lambda: tmp_path / "instance.json")
    (tmp_path / "instance.json").write_text("{}")
    result = assess_selection("OpenAI introduces GPT-7")
    assert result["importance"] == 95
    assert result["eligible"] is False
    assert result["recommended"] is False


def test_generic_profile_matches_include_and_rejects_exclude(monkeypatch):
    monkeypatch.setattr(topics, "get_pipeline_config", lambda: _config(
        id="climate", name="气候变化", include=["climate", "气候"], exclude=["sports"],
        tags=["climate"], query="climate OR 气候",
    ))
    accepted = assess_selection("Climate policy update", "New climate targets were announced.")
    rejected = assess_selection("Climate sports event", "A climate charity sports event.")
    assert accepted["topic_id"] == "climate"
    assert accepted["topic_admitted"] and accepted["recommended"]
    assert accepted["importance"] is None
    assert "significance" in accepted["reason"]
    assert not rejected["topic_admitted"]
    assert rejected["ai_relevant"] is False
    assert not notification_allowed(accepted, {"score": 100, "coverage": 1}, "official")


def test_generic_profile_classifies_only_active_topic_tags(monkeypatch):
    monkeypatch.setattr(topics, "get_pipeline_config", lambda: _config(
        id="climate", name="气候变化", include=["climate"], tags=["climate"],
    ))
    tags = [
        {"id": "climate-id", "slug": "topic-climate", "aliases": ["climate"]},
        {"id": "ai-id", "slug": "model-release", "aliases": ["model release"]},
        {"id": "unknown-id", "slug": "unknown", "aliases": [], "is_system": True},
    ]
    assert classify("Climate model release", "", tags) == ["climate-id"]
