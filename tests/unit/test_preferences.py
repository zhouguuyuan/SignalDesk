# Deliberate multilingual input coverage; product copy and test descriptions are English.
"""Pure tests for deterministic tags and shared interests; multilingual text is intentional input coverage."""
import pytest

from backend.preferences.service import SEED_TAGS, classify, evaluate_interest


@pytest.fixture
def tags():
    return [dict(seed, id=seed["slug"], weight=1.0) for seed in SEED_TAGS]


def test_seed_has_twenty_topics_and_unknown(tags):
    assert len(tags) == 21
    assert sum(tag["slug"] == "unknown" for tag in tags) == 1


def test_classification_uses_title_and_lead_but_not_recommendations(tags):
    assert "reasoning-models" in classify("新推理模型发布", "", tags)
    assert "ai-agents" in classify("工具调用更新", "An AI agent can use tools.", tags)
    assert classify("普通天气", "相关推荐：AI agent 发布", tags) == ["unknown"]


def test_english_alias_has_word_boundary(tags):
    assert classify("A paid model said hello", "", tags) == ["unknown"]


def test_classification_is_limited_to_three_specific_topics(tags):
    result = classify("AI model release: image generation and video generation", "multimodal AI agent", tags)
    assert len(result) <= 3
    assert "image-generation" in result


def test_feedback_moves_weight_and_unknown_does_not_learn(tags):
    policy = {"enabled": True, "threshold": 0.85, "exploration_rate": 0}
    neutral = evaluate_interest(["ai-agents"], tags, "stable", policy)
    learned = [dict(tag) for tag in tags]
    learned[2]["weight"] = 1.5
    assert evaluate_interest(["ai-agents"], learned, "stable", policy)["interest_score"] > neutral["interest_score"]
    assert evaluate_interest(["unknown"], learned, "stable", policy)["interest_score"] == 0


def test_blocking_takes_precedence_over_exploration(tags):
    blocked = [dict(tag) for tag in tags]
    blocked[2]["blocked"] = True
    result = evaluate_interest(["ai-agents"], blocked, "any-key", {"enabled": True, "threshold": 1, "exploration_rate": 1})
    assert result == {
        "interest_score": 0.0,
        "interest_allowed": False,
        "interest_reason": "Matched a blocked tag",
        "exploring": False,
    }


def test_closed_policy_ignores_old_blocks_and_preserves_original_flow(tags):
    tags[2]["blocked"] = True
    result = evaluate_interest(["ai-agents"], tags, "stable", {"enabled": False})
    assert result["interest_allowed"] and result["interest_reason"] == "Interest filtering is disabled"


def test_unicode_and_explicit_model_release_are_classified(tags):
    assert "ai-agents" in classify("ＡＩ ａｇｅｎｔ 发布", "", tags)
    assert "model-release" in classify("OpenAI introduces GPT-7", "", tags)
    assert classify("GPT-7 使用教程", "", tags) == ["unknown"]


def test_policy_above_one_and_dislike_are_not_clamped_to_neutral(tags):
    result = evaluate_interest(["ai-agents"], tags, "key", {"threshold": 1.2, "exploration_rate": 0})
    assert not result["interest_allowed"]
    tags[2]["weight"] = .8
    assert evaluate_interest(["ai-agents"], tags, "key", {"exploration_rate": 0})["interest_score"] == .8


def test_unknown_does_not_bypass_zero_threshold_and_exploration_is_stable(tags):
    strict = {"threshold": 0, "exploration_rate": 0}
    assert not evaluate_interest(["unknown"], tags, "key", strict)["interest_allowed"]
    policy = {"threshold": 2, "exploration_rate": .1}
    result = evaluate_interest(["ai-agents"], tags, "https://example.test/key", policy)
    assert all(evaluate_interest(["ai-agents"], tags, "https://example.test/key", policy) == result for _ in range(10))
    assert evaluate_interest(["unknown"], tags, "key", {"exploration_rate": 1})["exploring"]


def test_blocked_topic_cannot_be_lost_at_top_three_cutoff(tags):
    tags[2]["blocked"] = True
    result = classify("AI agent: model release and image generation and video generation", "multimodal", tags)
    assert len(result) <= 3 and "ai-agents" in result
