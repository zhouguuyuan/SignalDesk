"""AI 选题准入：编辑规则分级，不将关键词命中冒充传播热度。"""
from __future__ import annotations

import html
import re
from typing import Any

from backend.pipeline.topics import active_topic, effective_minimum_importance, match_topic, topic_version
from backend.scoring.ranker import load_scoring_config

# 限定完整英文词，避免 AI 命中 said/paid；中文使用具体技术短语。
_AI = r"(?:人工智能|大模型|语言模型|推理模型|多模态|生成式|机器学习|神经网络|智能体|模型权重|(?<![A-Za-z])AI(?![A-Za-z])|\b(?:LLMs?|artificial intelligence|machine learning|neural networks?|generative|reasoning model|foundation model|language model|multimodal|agents?)\b)"
_MODEL_NAME = r"(?:(?<![A-Za-z0-9])(?:GPT|Claude|Gemini|Llama|Qwen|DeepSeek|Grok|Mistral|Kimi)[- .]?[0-9][A-Za-z0-9.-]*(?![A-Za-z0-9]))"
_RELEASE = r"(?:正式发布|发布|推出|开源|开放权重|上线|问世|\b(?:introducing|introduces?|launch(?:es|ed)?|releases?|released|unveils?|announces?|available|open[- ]weights?)\b)"
_MODEL = rf"(?:{_MODEL_NAME}|大模型|推理模型|多模态模型|语言模型|基础模型|\b(?:LLMs?|(?:reasoning|foundation|frontier|language|multimodal) models?)\b)"
_CAPABILITY = r"(?:推理能力|多模态|原生音频|视频生成|长上下文|工具调用|自主智能体|\b(?:reasoning|multimodal|native audio|video generation|long[- ]context|tool use|tool calling|autonomous agents?)\b)"
_LOW_VALUE = r"(?:邀测|内测招募|逐步放量|快捷栏|车色|销量|交付突破|全系搭载|座舱助手|降价|直降|促销|优惠券|召回|安装教程|使用教程|入门教程|报名|网络研讨会|续写|玩成|\b(?:coupon|discount|recall|webinar|tutorial|beginner.?s guide|how to|tips and tricks)\b)"
_RUMOR = r"(?:传闻|网传|据传|或将|有望|曝光|泄露|消息称|\b(?:rumou?rs?|reportedly|leaked|might launch)\b)"
_MINOR = r"(?:修复|适配|小更新|图标|壁纸|主题皮肤|版本更新|邀测升级|\b(?:bug fixes?|patch notes?|minor update|new icon|wallpaper)\b)"
_NON_AI_HEADLINE = r"(?:鼠标|蓝牙音箱|电动车|购车|汽车销量|公交车|游戏大奖|手机上市|\b(?:gaming mouse|car recall|phone launch|app update|software update)\b)"
_BREAKTHROUGH = r"(?:重大突破|首次实现|突破性|刷新.{0,12}(?:基准|纪录)|显著.{0,8}(?:提升|突破)|\b(?:breakthrough|state[- ]of[- ]the[- ]art|surpass(?:es|ed)?|record[- ]breaking)\b)"
_TECH_EVIDENCE = r"(?:基准|评测|论文|权重|技术报告|可复现|\b(?:benchmark|weights|technical report|paper|reproducible)\b)"
_INDUSTRY = r"(?:监管|法案|禁令|收购|融资|算力集群|AI芯片|AI 芯片|\b(?:regulation|legislation|ban|acqui(?:res|sition)|funding|AI accelerator|compute cluster)\b)"
_SCALE = r"(?:全球|全国|欧盟|数十亿|百亿|千亿|万亿|亿美元|\b(?:worldwide|billion|nationwide|European Union)\b)"


def _has(pattern: str, text: str) -> bool:
    return bool(re.search(pattern, text, flags=re.IGNORECASE))


def _lead(content: str) -> str:
    """只取正文导语；推荐区、导航与后续评论不能为无关标题制造 AI 证据。"""
    text = re.sub(r"<[^>]+>", " ", content or "")
    text = html.unescape(text)
    text = re.split(r"相关推荐|相关阅读|推荐阅读|延伸阅读|related (?:stories|articles)|read also", text, flags=re.I)[0]
    return re.sub(r"\s+", " ", text).strip()[:600]


def _explicit_filter_reason(title: str, lead: str, profile) -> str | None:
    """Apply configured include/exclude terms without changing the legacy default."""
    text = re.sub(r"\s+", " ", f"{title}\n{lead}").casefold()
    excluded = [term.casefold() for term in profile.exclude]
    if (hit := next((term for term in excluded if term and term in text), None)):
        return f"命中排除词：{hit}"
    included = [term.casefold() for term in profile.include]
    if included and not any(term in text for term in included if term):
        return "未命中配置的包含词"
    return None


def assess_selection(title: str, content: str = "", *, config: dict | None = None) -> dict[str, Any]:
    """同一纯函数用于新采集、历史重评与发送前复核；不联网。

    ``ai_major`` 沿用既有编辑规则；``keywords`` 只做 include/exclude
    的确定性主题路由，不凭关键词伪造重大性、质量或传播热度。
    """
    policy = (config or load_scoring_config())["selection"]
    minimum_importance = effective_minimum_importance(policy["min_importance"])
    profile = active_topic()
    if not profile.is_ai:
        matched = match_topic(title, content, profile)
        admitted = bool(matched["matched"])
        if profile.categories and "topic_match" not in profile.categories:
            admitted = False
            matched = {"reason": "类别配置未包含 topic_match"}
        reason = matched["reason"]
        if admitted:
            reason += "；非 AI profile 不推断重大性/质量"
        return {
            "version": policy["version"],
            "topic_id": profile.id,
            "selection_strategy": profile.selection_strategy,
            "categories": list(profile.categories),
            "topic_version": topic_version(profile),
            "topic_admitted": admitted,
            "ai_relevant": False,
            "recommended": admitted,
            "category": "topic_match" if admitted else "other",
            "importance": None,
            "eligible": admitted,
            "official_major": False,
            "reason": reason,
        }
    title = html.unescape(re.sub(r"<[^>]+>", " ", title or "")).strip()
    lead = _lead(content)
    text = f"{title}\n{lead}"
    filter_reason = _explicit_filter_reason(title, lead, profile)
    # 标题主体不明确时，只允许导语明确解释标题的具体模型发布，不能整篇扫词。
    title_ai = _has(rf"{_AI}|{_MODEL_NAME}", title)
    lead_explains_model = _has(_RELEASE, title) and _has(_MODEL, lead[:240])
    topic = title_ai or (lead_explains_model and not _has(_NON_AI_HEADLINE, title))
    result: dict[str, Any] = {
        "version": policy["version"],
        "topic_id": profile.id,
        "selection_strategy": profile.selection_strategy,
        "categories": list(profile.categories),
        "topic_version": topic_version(profile),
        "topic_admitted": bool(topic),
        "ai_relevant": bool(topic),
        "recommended": False,
        "category": "other", "importance": None, "eligible": False,
        "official_major": False, "reason": "标题/导语缺少 AI 核心主题证据",
    }
    if filter_reason:
        result.update(topic_admitted=False, ai_relevant=False, reason=filter_reason)
        return result
    if not topic:
        return result
    result.update(importance=30, reason="AI 相关，但缺少实质重大事件证据")
    if _has(_RUMOR, title):
        result["reason"] = "传闻/未确认发布，不进入重大事件推荐"
        return result
    if _has(_LOW_VALUE, title) or _has(_MINOR, title):
        result["reason"] = "日常小更新、教程、营销或娱乐内容"
        return result

    # 每条发布证据必须在标题或同一导语句中，避免拼接无关词生成“重大事件”。
    sentences = [title, *re.split(r"[。！？\n]|(?<=[.!?])\s+", lead)]
    model_release = any(_has(_RELEASE, s) and _has(_MODEL, s) for s in sentences)
    if _has(r"插件|客户端|主题皮肤|\b(?:extensions?|plugins?|wrappers?|clients?|SDK)\b", title):
        # 借模型名字发布的包装层，不等于模型本身发布。
        model_release = False
    major_upgrade = (
        _has(r"重大升级|能力跃升|\bmajor upgrade\b", title)
        and _has(_CAPABILITY, text) and _has(_MODEL, text)
    )
    breakthrough = _has(_BREAKTHROUGH, title) and _has(_TECH_EVIDENCE, text)
    industry = _has(_INDUSTRY, title) and _has(_SCALE, text)
    product = (
        _has(_RELEASE, title)
        and _has(r"首个|首次|全新|\b(?:first|new)\b", title)
        and _has(_CAPABILITY, text)
        and _has(r"平台|产品|API\b|\b(?:platform|product|API)\b", title)
    )
    if model_release or major_upgrade:
        result.update(category="model_release" if model_release else "major_capability", importance=95,
                      official_major=True, reason="明确模型发布/重大能力升级，具备 AI 主体与实质事件证据")
    elif breakthrough:
        result.update(category="research_breakthrough", importance=85, reason="AI 技术突破并提供论文/评测等证据")
    elif industry:
        result.update(category="major_industry", importance=85, reason="AI 核心行业事件，具有明确规模/影响证据")
    elif product:
        result.update(category="major_product", importance=85, reason="具有明确新能力的 AI 产品/API 发布")
    if profile.categories and result["category"] not in profile.categories:
        result.update(topic_admitted=False, recommended=False, eligible=False,
                      reason=f"类别 {result['category']} 未包含在当前主题类别中")
        return result
    result["eligible"] = bool(result["importance"] >= minimum_importance)
    result["recommended"] = result["eligible"]
    return result


def notification_allowed(selection: dict, scored: dict, credibility: str, *, config: dict | None = None) -> bool:
    policy = (config or load_scoring_config())["selection"]
    minimum_importance = effective_minimum_importance(policy["min_importance"])
    if not selection.get("eligible") or selection.get("version") != policy["version"]:
        return False
    if (selection.get("importance") or 0) < minimum_importance:
        return False
    if credibility not in {"official", "verified", "confirmed"}:
        return False
    if (scored.get("score") or 0) < policy["notify_score"]:
        return False
    if (scored.get("coverage") or 0) >= policy["notify_coverage"]:
        return True
    factors = scored.get("factors") or {}
    return bool(
        credibility == "official" and selection.get("official_major")
        and selection["importance"] >= policy["official_major_importance"]
        and (scored.get("coverage") or 0) >= policy["official_major_coverage"]
        and all(factors.get(key) is not None for key in ("relevance", "importance", "timeliness"))
    )
