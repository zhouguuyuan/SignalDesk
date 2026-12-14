# Deliberate multilingual input coverage; product copy and test descriptions are English.
"""Synthetic multilingual selection fixtures; no actual release claims or external service calls."""
import pytest

from backend.scoring.ranker import score_event
from backend.scoring.selection import assess_selection, notification_allowed


@pytest.mark.parametrize("title,content", [
    ("OpenAI introduces GPT-7", "A new reasoning model is available through the API."),
    ("GPT-7正式发布", "原生多模态与长上下文能力。"),
    ("阿里开源 Qwen4 大模型", "开放模型权重与技术报告。"),
    ("Acme releases a new foundation model", "The technical report documents reasoning capabilities."),
    ("大模型重大升级：原生音频与工具调用", "提供技术报告。"),
    ("AI 推理研究取得重大突破", "论文提供可复现基准评测。"),
    ("AI 芯片企业完成百亿美元融资", "用于全球算力集群建设。"),
    ("微信发布全新多模态大模型", "正式开放权重，提供推理评测报告。"),
    ("Introducing Aurora", "We release a new foundation model with a technical report."),
    ("推出首个 AI 原生音频 API 产品", "面向开发者开放。"),
])
def test_major_ai_events_are_admitted(title, content):
    selection = assess_selection(title, content)
    assert selection["eligible"], selection
    assert selection["importance"] >= 80


@pytest.mark.parametrize("title,content", [
    ("微信鸿蒙版 App 获 8.0.24.37 邀测升级", "修复日常聊天问题。"),
    ("雷蛇无线鼠标京东自营直降", "推荐阅读：OpenAI 发布 GPT-7。"),
    ("Rivian 召回 1500 辆电动车", "Artificial intelligence is mentioned in a footer."),
    ("GTA 6 游戏更新", "Related articles: Introducing GPT-7"),
    ("华为 HarmonyOS 系统 AI 快捷栏逐步放量", "手机更新。"),
    ("汽车销量创新高，全系搭载豆包座舱助手", "人工智能。"),
    ("俄罗斯 AI 模型续写《死魂灵》", "娱乐花絮。"),
    ("OpenAI announces a webinar", "Introducing GPT-7 in our upcoming tutorial."),
    ("GPT-7 使用教程", "介绍模型 API。"),
    ("GPT-7 API bug fixes released", "Minor update to the SDK."),
    ("消息称 GPT-7 或将发布", "没有官方确认。"),
    ("OpenAI team picnic announced", "A routine company event."),
    ("A paid model said hello", "No artificial-intelligence news here."),
    ("Thai fashion model releases new collection", "Not AI."),
    ("App update available", "Footer: new foundation model releases."),
])
def test_irrelevant_and_low_value_are_rejected(title, content):
    assert not assess_selection(title, content)["eligible"]


def test_timeliness_only_score_100_is_not_a_recommendation():
    selection = assess_selection("微信鸿蒙版 App 获 8.0.24.37 邀测升级")
    result = score_event({"timeliness": 100}, "unconfirmed", selection=selection)
    assert result["score"] == 100
    assert result["coverage"] == 0.1
    assert not result["notify"]
    assert not selection["eligible"]


def test_major_official_model_has_real_producer_without_heat():
    selection = assess_selection("OpenAI introduces GPT-7")
    result = score_event({"relevance": 100, "importance": selection["importance"], "timeliness": 100},
                         "official", selection=selection)
    assert result["coverage"] == 0.45
    assert result["notify"]
    assert all(result["factors"][name] is None for name in ("virality", "momentum", "information_gap"))
    assert not notification_allowed(selection, result, "unconfirmed")
    assert not notification_allowed(selection, {**result, "coverage": 0.1}, "official")
    assert not notification_allowed(selection, {**result, "score": 89}, "official")


def test_official_words_cannot_bypass_admission():
    result = score_event({"timeliness": 100, "importance": 100, "relevance": 100},
                         "official", official_breaking=True,
                         selection=assess_selection("OpenAI announces a webinar"))
    assert not result["notify"]


def test_policy_threshold_and_version_are_honored():
    from backend.scoring.ranker import load_scoring_config

    config = load_scoring_config()
    config["selection"]["min_importance"] = 96
    result = assess_selection("OpenAI introduces GPT-7", config=config)
    assert not result["eligible"]
    result["eligible"] = True
    result["version"] = "old-policy"
    assert not notification_allowed(result, {"score": 100, "coverage": 1}, "official", config=config)
