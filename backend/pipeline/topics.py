"""活动主题 profile 的确定性辅助函数。

主题配置的唯一来源是 ``get_pipeline_config().topic``；本模块只负责把配置
转换为采集查询、文章准入和标签种子所需的稳定值，不读取第二套配置。
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
import unicodedata
from typing import Any

from backend.pipeline.config import PipelineConfig, TopicConfig, get_pipeline_config, instance_path


@dataclass(frozen=True)
class TopicProfile:
    id: str
    name: str
    selection_strategy: str
    include: tuple[str, ...]
    exclude: tuple[str, ...]
    categories: tuple[str, ...]
    query: str
    source_ids: tuple[str, ...] | None
    tags: tuple[str, ...]
    minimum_importance: float
    revision: int

    @property
    def is_ai(self) -> bool:
        return self.selection_strategy == "ai_major"


def active_topic(config: PipelineConfig | TopicConfig | None = None) -> TopicProfile:
    """返回活动 profile；不传参数时必须从实例配置唯一入口读取。"""
    if config is None:
        pipeline = get_pipeline_config()
        topic = pipeline.topic
        revision = pipeline.revision
    elif isinstance(config, PipelineConfig):
        topic = config.topic
        revision = config.revision
    else:
        topic = config
        revision = 1
    return TopicProfile(
        id=str(topic.id),
        name=str(topic.name),
        selection_strategy=str(topic.selection_strategy),
        include=tuple(str(value).strip() for value in topic.include if str(value).strip()),
        exclude=tuple(str(value).strip() for value in topic.exclude if str(value).strip()),
        categories=tuple(str(value).strip() for value in topic.categories if str(value).strip()),
        query=str(topic.query or "").strip(),
        source_ids=(tuple(str(value) for value in topic.source_ids) if topic.source_ids is not None else None),
        tags=tuple(str(value).strip() for value in topic.tags if str(value).strip()),
        minimum_importance=float(topic.minimum_importance),
        revision=int(revision),
    )


def effective_minimum_importance(fallback: float) -> float:
    """解析选题重要性阈值；实例配置优先，旧部署回退 scoring 配置。"""
    if instance_path().exists():
        return active_topic().minimum_importance
    return float(fallback)


def _normalise(value: str) -> str:
    value = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"\s+", " ", value).strip().casefold()


def _terms(values: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    result: list[str] = []
    for value in values:
        # 查询表达式常用逗号/OR；拆开后仍按字面匹配，避免引入正则语义。
        pieces = re.split(r"\s+(?:OR|or)\s+|[,，]", value)
        for piece in pieces:
            term = _normalise(piece)
            if term and term not in result:
                result.append(term)
    return tuple(result)


def topic_terms(profile: TopicProfile) -> tuple[str, ...]:
    """返回用于正文准入的 include 词；没有 include 时回退到主题名。"""
    terms = _terms(profile.include)
    if terms:
        return terms
    # query 是采集端查询表达式，只有在没有显式 include 时才作为文章准入回退。
    query_terms = _terms((profile.query,))
    return query_terms or _terms((profile.name,))


def match_topic(title: str, content: str, profile: TopicProfile | None = None) -> dict[str, Any]:
    """对非 AI profile 执行可解释的字面规则，不生成质量或热度分数。"""
    profile = profile or active_topic()
    if profile.is_ai:
        return {"matched": None, "reason": "AI profile 使用既有编辑选题规则", "term": None}
    text = _normalise(f"{title}\n{content}")[:10000]
    excluded = _terms(profile.exclude)
    excluded_hit = next((term for term in excluded if term in text), None)
    if excluded_hit:
        return {"matched": False, "reason": f"命中排除词：{excluded_hit}", "term": excluded_hit}
    terms = topic_terms(profile)
    included_hit = next((term for term in terms if term in text), None)
    if included_hit:
        return {"matched": True, "reason": f"命中主题词：{included_hit}", "term": included_hit}
    return {"matched": False, "reason": "标题/导语未命中活动主题词", "term": None}


def source_query(profile: TopicProfile | None = None) -> str | None:
    """给支持查询参数的 adapter 返回活动查询；AI 未配置时保留旧默认查询。"""
    profile = profile or active_topic()
    if profile.query:
        return profile.query
    if profile.is_ai:
        return None
    terms = topic_terms(profile)
    return " OR ".join(terms) if terms else profile.name


def topic_tag_slugs(profile: TopicProfile | None = None) -> tuple[tuple[str, str], ...]:
    """返回活动主题所需的稳定自定义标签 slug/name 对。"""
    profile = profile or active_topic()
    if profile.is_ai:
        return ()
    names = profile.tags or profile.include or (profile.name,)
    result = []
    for name in names:
        label = str(name).strip()
        if not label:
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", _normalise(label)).strip("-")
        if not slug:
            digest = hashlib.sha1(_normalise(label).encode("utf-8")).hexdigest()[:12]
            slug = "topic-" + digest
        # 自定义标签统一加 topic- 前缀，避免覆盖历史 AI 标签或人工标签。
        if not slug.startswith("topic-"):
            slug = "topic-" + slug
        pair = (slug[:80], label[:100])
        if pair not in result:
            result.append(pair)
    return tuple(result)


def topic_version(profile: TopicProfile | None = None) -> str:
    profile = profile or active_topic()
    return f"{profile.id}-r{profile.revision}"
