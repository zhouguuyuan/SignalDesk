"""确定性内容标签与可重建的轻量团队兴趣画像。"""
from __future__ import annotations

import hashlib
import html
import math
import re
from collections import defaultdict
from typing import Any, Iterable

from sqlalchemy import BigInteger, Boolean, Float, String, case, cast, column, delete, func, literal, select, values
from sqlalchemy.dialects.postgresql import insert
import unicodedata

from backend.models import Article, Event, EventArticle, EventFeedback, EventTag, Tag
from backend.pipeline.topics import active_topic, topic_tag_slugs


UNKNOWN_SLUG = "unknown"
DEFAULT_POLICY = {"enabled": True, "threshold": 0.85, "exploration_rate": 0.1}

# 别名是普通文本而非正则；必须足够具体，避免泛化的 AI 字样污染所有主题画像。
SEED_TAGS = (
    {"slug": "model-release", "name": "模型发布", "description": "新模型、模型版本或权重发布", "aliases": ["模型发布", "model release", "foundation model", "language model"]},
    {"slug": "reasoning-models", "name": "推理模型", "description": "推理模型与推理能力", "aliases": ["推理模型", "reasoning model", "reasoning models"]},
    {"slug": "ai-agents", "name": "AI Agent", "description": "智能体、代理和自主工具调用", "aliases": ["智能体", "AI agent", "AI agents", "autonomous agent"]},
    {"slug": "ai-coding", "name": "AI 编程", "description": "编程助手、代码生成与软件工程 AI", "aliases": ["AI 编程", "code generation", "coding assistant", "AI coding"]},
    {"slug": "multimodal", "name": "多模态", "description": "文本、图像、音频、视频等多模态能力", "aliases": ["多模态", "multimodal"]},
    {"slug": "image-generation", "name": "图像生成", "description": "图像生成、编辑和视觉创作模型", "aliases": ["图像生成", "图片生成", "image generation", "text-to-image"]},
    {"slug": "video-generation", "name": "视频生成", "description": "视频生成与视频编辑模型", "aliases": ["视频生成", "video generation", "text-to-video"]},
    {"slug": "voice-audio", "name": "语音与音频", "description": "语音识别、合成和音频模型", "aliases": ["语音识别", "语音合成", "音频模型", "speech synthesis", "audio model"]},
    {"slug": "robotics", "name": "机器人", "description": "机器人硬件、控制与具身智能", "aliases": ["机器人", "具身智能", "robotics", "embodied intelligence"]},
    {"slug": "autonomous-driving", "name": "自动驾驶", "description": "自动驾驶与辅助驾驶技术", "aliases": ["自动驾驶", "辅助驾驶", "autonomous driving", "self-driving"]},
    {"slug": "open-source-models", "name": "开源模型", "description": "开源模型与开放权重生态", "aliases": ["开源模型", "开放权重", "open source model", "open weights"]},
    {"slug": "training-finetuning", "name": "训练与微调", "description": "预训练、训练方法与微调技术", "aliases": ["模型训练", "微调", "fine-tuning", "model training", "pretraining"]},
    {"slug": "inference-deployment", "name": "推理部署", "description": "推理服务、部署和模型运行时", "aliases": ["推理部署", "模型部署", "inference deployment", "model serving", "inference server"]},
    {"slug": "chips-compute", "name": "芯片算力", "description": "AI 芯片、算力和数据中心基础设施", "aliases": ["AI 芯片", "算力", "AI chip", "AI accelerator", "compute cluster"]},
    {"slug": "ai-products", "name": "AI 应用产品", "description": "面向用户的 AI 应用和产品", "aliases": ["AI 应用", "AI 产品", "AI application", "AI product"]},
    {"slug": "benchmarks", "name": "评测与基准", "description": "模型评测、基准和排行榜", "aliases": ["模型评测", "基准测试", "benchmark", "model evaluation", "leaderboard"]},
    {"slug": "frontier-research", "name": "前沿研究", "description": "人工智能前沿论文和研究进展", "aliases": ["前沿研究", "AI 研究", "AI research", "machine learning research"]},
    {"slug": "business-funding", "name": "商业与融资", "description": "AI 公司商业动态、投资和融资", "aliases": ["AI 融资", "人工智能公司", "AI funding", "AI startup", "acquisition"]},
    {"slug": "safety-alignment", "name": "安全与对齐", "description": "模型安全、治理和对齐研究", "aliases": ["AI 安全", "模型对齐", "AI safety", "alignment", "model safety"]},
    {"slug": "policy-copyright", "name": "政策与版权", "description": "人工智能监管、政策和版权问题", "aliases": ["AI 政策", "人工智能监管", "AI regulation", "AI copyright", "copyright"]},
    {"slug": UNKNOWN_SLUG, "name": "待分类", "description": "尚未命中主题标签的内容", "aliases": [], "is_system": True},
)


def _clean_text(value: str | None) -> str:
    value = unicodedata.normalize("NFKC", html.unescape(re.sub(r"<[^>]+>", " ", value or "")))
    value = re.split(
        r"相关推荐|相关阅读|推荐阅读|延伸阅读|related\s+(?:stories|articles)|read\s+also",
        value,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    return re.sub(r"\s+", " ", value).strip()


def _normalise_alias(alias: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", html.unescape(alias or ""))).strip().casefold()


def _alias_pattern(alias: str) -> re.Pattern[str]:
    escaped = re.escape(_normalise_alias(alias))
    # 英文别名需限制词边界，同时保留 Unicode 短语匹配。
    if re.search(r"[a-z]", alias, re.IGNORECASE):
        return re.compile(rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])", re.IGNORECASE)
    return re.compile(escaped, re.IGNORECASE)


def _tag_value(tag: Any, key: str, default: Any = None) -> Any:
    if isinstance(tag, dict):
        return tag.get(key, default)
    return getattr(tag, key, default)


def _profile_map(tags: Iterable[Any]) -> dict[str, dict[str, Any]]:
    result = {}
    for raw in tags:
        tag_id = str(_tag_value(raw, "id", ""))
        if tag_id:
            result[tag_id] = raw if isinstance(raw, dict) else {
                "id": tag_id,
                "slug": _tag_value(raw, "slug", ""),
                "name": _tag_value(raw, "name", ""),
                "description": _tag_value(raw, "description", ""),
                "aliases": _tag_value(raw, "aliases", []) or [],
                "base_weight": _tag_value(raw, "base_weight", 1.0),
                "blocked": bool(_tag_value(raw, "blocked", False)),
                "is_system": bool(_tag_value(raw, "is_system", False)),
                "weight": _tag_value(raw, "weight", 1.0),
                "positive": _tag_value(raw, "positive", 0.0),
                "negative": _tag_value(raw, "negative", 0.0),
            }
    return result


def seed_tags(session) -> None:
    """只插入缺失种子，不覆盖管理员已维护的标签。

    AI 历史种子始终保留；非 AI profile 额外插入带 ``topic-`` 前缀的稳定标签，
    因而不会覆盖人工标签或迁移 0004 已存在的 AI 标签。
    """
    existing = set(session.scalars(select(Tag.slug)))
    seeds = [dict(seed) for seed in SEED_TAGS]
    profile = active_topic()
    aliases = list(dict.fromkeys([profile.name, *profile.include, *profile.tags]))
    for slug, name in topic_tag_slugs(profile):
        seeds.append({
            "slug": slug,
            "name": name,
            "description": f"活动主题：{name}",
            "aliases": list(dict.fromkeys([name, *aliases])),
            "is_system": False,
        })
    missing = [dict(seed, base_weight=1.0, blocked=False, is_system=seed.get("is_system", False))
               for seed in seeds if seed["slug"] not in existing]
    if missing:
        # 首次访问也可能并发；唯一 slug 的 upsert 不覆盖人工编辑。
        session.execute(insert(Tag).values(missing).on_conflict_do_nothing(index_elements=[Tag.slug]))
    session.flush()


def load_tags(session) -> list[dict[str, Any]]:
    """用一次聚合查询加载标签与当前团队画像。"""
    seed_tags(session)
    rows = session.execute(
        select(
            Tag,
            func.coalesce(func.sum(case((EventFeedback.value == 1, EventTag.share), else_=0.0)), 0.0).label("positive"),
            func.coalesce(func.sum(case((EventFeedback.value == -1, EventTag.share), else_=0.0)), 0.0).label("negative"),
        )
        .outerjoin(EventTag, EventTag.tag_id == Tag.id)
        .outerjoin(EventFeedback, EventFeedback.event_id == EventTag.event_id)
        .group_by(Tag.id)
        .order_by(Tag.is_system, Tag.name, Tag.slug)
    ).all()
    result = []
    for tag, positive, negative in rows:
        # 待分类只是路由桶，不能把所有未知新闻作为一个可学习的主题。
        if tag.slug == UNKNOWN_SLUG or tag.is_system:
            p, n = 0.0, 0.0
        else:
            p, n = float(positive or 0), float(negative or 0)
        base = float(tag.base_weight)
        weight = base * 2.0 * (2.0 + p) / (4.0 + p + n)
        result.append({
            "id": tag.id,
            "slug": tag.slug,
            "name": tag.name,
            "description": tag.description,
            "aliases": list(tag.aliases or []),
            "base_weight": base,
            "blocked": bool(tag.blocked),
            "is_system": bool(tag.is_system),
            "created_at": tag.created_at,
            "updated_at": tag.updated_at,
            "weight": round(weight, 8),
            "positive": round(p, 8),
            "negative": round(n, 8),
        })
    return result


def classify(title: str, content: str, tags: Iterable[Any]) -> list[str]:
    """只用标题和导语分类，最多返回三个具体主题标签。"""
    tags = list(tags)
    profile = active_topic()
    if not profile.is_ai:
        allowed_slugs = {slug for slug, _ in topic_tag_slugs(profile)} | {UNKNOWN_SLUG}
        tags = [tag for tag in tags if _tag_value(tag, "slug") in allowed_slugs]
    title_text = _clean_text(title)
    lead_text = _clean_text(content)[:600]
    text = f"{title_text}\n{lead_text}".casefold()
    matches = []
    for tag in tags:
        if _tag_value(tag, "slug") == UNKNOWN_SLUG:
            continue
        aliases = _tag_value(tag, "aliases", []) or []
        hits = []
        for alias in aliases:
            normal = _normalise_alias(alias)
            if normal and _alias_pattern(normal).search(text):
                hits.append(normal)
        if hits:
            # 较长的具体短语优先，避免宽泛别名挤掉其他真实主题。
            strength = sum(min(len(hit), 80) for hit in hits) + 20 * len(hits)
            matches.append((strength, max(map(len, hits)), str(_tag_value(tag, "id")), bool(_tag_value(tag, "blocked", False))))
    # 复用选题规则识别明确模型发布，而不是把 GPT/公司名本身当作发布。
    from backend.scoring.selection import assess_selection

    if assess_selection(title, content)["category"] == "model_release":
        release = next((tag for tag in tags if _tag_value(tag, "slug") == "model-release"), None)
        if release is not None and not any(item[2] == str(_tag_value(release, "id")) for item in matches):
            matches.append((40, 20, str(_tag_value(release, "id")), bool(_tag_value(release, "blocked", False))))
    matches.sort(key=lambda item: (-item[0], -item[1], item[2]))
    blocked = [item[2] for item in matches if item[3]]
    ordinary = [item[2] for item in matches if not item[3]][:3]
    chosen = list(dict.fromkeys(blocked + ordinary))[:3]
    if chosen:
        return chosen
    unknown = next((str(_tag_value(tag, "id")) for tag in tags if _tag_value(tag, "slug") == UNKNOWN_SLUG), None)
    return [unknown] if unknown else []


def _policy(policy: dict[str, Any] | None) -> dict[str, Any]:
    merged = dict(DEFAULT_POLICY)
    if isinstance(policy, dict):
        merged.update({key: policy[key] for key in DEFAULT_POLICY if key in policy})
    try:
        merged["threshold"] = min(4.0, max(0.0, float(merged["threshold"])))
        merged["exploration_rate"] = min(1.0, max(0.0, float(merged["exploration_rate"])))
    except (TypeError, ValueError, OverflowError):
        return dict(DEFAULT_POLICY)
    if not math.isfinite(merged["threshold"]) or not math.isfinite(merged["exploration_rate"]):
        return dict(DEFAULT_POLICY)
    merged["enabled"] = bool(merged["enabled"])
    return merged


def _bucket(key: str) -> float:
    return int(hashlib.md5(str(key).encode("utf-8")).hexdigest()[:8], 16) / 2**32


def _interest(tag_ids: list[str], tags: Iterable[Any], key: str, policy: dict[str, Any], shares: dict[str, float] | None = None) -> dict[str, Any]:
    profile = _profile_map(tags)
    shares = shares or {tag_id: 1.0 for tag_id in tag_ids}
    normal = []
    blocked = False
    unknown = False
    for tag_id in tag_ids:
        tag = profile.get(str(tag_id))
        if not tag or tag.get("slug") == UNKNOWN_SLUG or tag.get("is_system"):
            unknown = True
            continue
        if tag.get("blocked"):
            blocked = True
        normal.append((str(tag_id), max(0.0, float(shares.get(str(tag_id), 0.0))), float(tag.get("weight", tag.get("base_weight", 1.0)))))
    if blocked and policy["enabled"]:
        return {"interest_score": 0.0, "interest_allowed": False, "interest_reason": "命中已屏蔽标签", "exploring": False}
    if not normal:
        score = 0.0
        reason = "尚未学习标签偏好，请先补分类"
    else:
        denominator = sum(share for _, share, _ in normal) or len(normal)
        score = sum(share * weight for _, share, weight in normal) / denominator
        reason = "按标签权重加权"
        if unknown:
            reason += "；含待分类标签"
    exploring = policy["enabled"] and _bucket(key) < policy["exploration_rate"] and (not normal or score < policy["threshold"])
    allowed = not policy["enabled"] or (bool(normal) and score >= policy["threshold"]) or exploring
    if not policy["enabled"]:
        reason = "兴趣筛选已关闭"
    elif exploring:
        reason += "；稳定探索样本"
    elif not allowed:
        reason += "；低于准入阈值"
    return {"interest_score": round(score, 8), "interest_allowed": allowed, "interest_reason": reason, "exploring": exploring}


def evaluate_interest(tag_ids: list[str], tags: Iterable[Any], key: str, policy: dict[str, Any] | None) -> dict[str, Any]:
    return _interest([str(tag_id) for tag_id in (tag_ids or [])], tags, key, _policy(policy))


def set_event_tags(session, event_id: str, tag_ids: list[str], merge: bool = False) -> None:
    """原子替换或合并事件标签，并将归因份额归一化。"""
    event = session.scalar(select(Event).where(Event.id == event_id).with_for_update())
    if not event:
        raise ValueError("事件不存在")
    seed_tags(session)
    profile = _profile_map(session.scalars(select(Tag)).all())
    requested = [str(tag_id) for tag_id in (tag_ids or [])]
    if merge:
        current = session.scalars(select(EventTag).where(EventTag.event_id == event_id)).all()
        requested = [row.tag_id for row in current] + requested
    requested = list(dict.fromkeys(requested))
    if not requested:
        unknown = next((tag_id for tag_id, tag in profile.items() if tag.get("slug") == UNKNOWN_SLUG), None)
        if unknown:
            requested = [unknown]
    if any(tag_id not in profile for tag_id in requested):
        raise ValueError("包含不存在的标签")
    unknown_ids = [tag_id for tag_id in requested if profile[tag_id].get("slug") == UNKNOWN_SLUG]
    normal_ids = [tag_id for tag_id in requested if tag_id not in unknown_ids]
    if merge and normal_ids:
        unknown_ids = []
        # 新来源扩充标签时控制归因范围，屏蔽标签优先，不能被截断隐藏。
        normal_ids = sorted(normal_ids, key=lambda tag_id: (not profile[tag_id].get("blocked"), tag_id))[:3]
    elif unknown_ids and normal_ids:
        raise ValueError("待分类不能与主题标签混合")
    if len(normal_ids) > 3:
        raise ValueError("普通标签最多三个")
    session.execute(delete(EventTag).where(EventTag.event_id == event_id))
    selected = unknown_ids[:1] or normal_ids
    share = 1.0 / len(selected)
    session.add_all([EventTag(event_id=event_id, tag_id=tag_id, share=share) for tag_id in selected])
    session.flush()


def event_interest_query(tags: Iterable[Any], policy: dict[str, Any] | None):
    """构造分页前计算、筛选和排序兴趣的 SQL 子查询。"""
    policy = _policy(policy)
    tag_rows = list(tags)
    if tag_rows:
        tag_values = values(
            column("tag_id", String), column("weight", Float),
            column("blocked", Boolean), column("is_unknown", Boolean),
            name="preference_profile",
        ).data([
            (str(_tag_value(tag, "id")), float(_tag_value(tag, "weight", _tag_value(tag, "base_weight", 1.0))),
             bool(_tag_value(tag, "blocked", False)), bool(_tag_value(tag, "slug") == UNKNOWN_SLUG or _tag_value(tag, "is_system", False)))
            for tag in tag_rows
        ]).alias("preference_profile")
        weight_col = tag_values.c.weight
        blocked_col = tag_values.c.blocked
        unknown_col = tag_values.c.is_unknown
        base_from = (
            Event.__table__.outerjoin(EventTag.__table__, Event.id == EventTag.event_id)
            .outerjoin(tag_values, EventTag.tag_id == tag_values.c.tag_id)
        )
        event_rows = select(Event.id.label("event_id")).select_from(base_from).group_by(Event.id)
        normal_share = func.sum(case((tag_values.c.tag_id.is_not(None) & ~unknown_col, EventTag.share), else_=0.0))
        weighted = func.sum(case((tag_values.c.tag_id.is_not(None) & ~unknown_col, EventTag.share * weight_col), else_=0.0))
        has_blocked = func.bool_or(case((tag_values.c.tag_id.is_not(None) & ~unknown_col, blocked_col), else_=False))
        event_rows = event_rows.add_columns(normal_share.label("normal_share"), weighted.label("weighted"), has_blocked.label("has_blocked"))
    else:
        event_rows = select(Event.id.label("event_id"), literal(0.0).label("normal_share"), literal(0.0).label("weighted"), literal(False).label("has_blocked"))
    event_rows = event_rows.subquery("event_interest_base")
    min_url = (
        select(func.min(Article.url)).join(EventArticle, EventArticle.article_id == Article.id)
        .where(EventArticle.event_id == event_rows.c.event_id).scalar_subquery()
    )
    key = func.coalesce(min_url, event_rows.c.event_id)
    digest = func.decode(func.substr(func.md5(key), 1, 8), literal("hex"))
    bucket_int = (
        cast(func.get_byte(digest, 0), BigInteger) * 16777216 + func.get_byte(digest, 1) * 65536
        + func.get_byte(digest, 2) * 256 + func.get_byte(digest, 3)
    )
    bucket = cast(bucket_int, Float) / 4294967296.0
    score = case((event_rows.c.has_blocked & literal(policy["enabled"]), 0.0), else_=
        func.coalesce(event_rows.c.weighted / func.nullif(event_rows.c.normal_share, 0.0), 0.0))
    unknown = event_rows.c.normal_share <= 0
    exploring = literal(policy["enabled"]) & (~event_rows.c.has_blocked) & ((unknown | (score < policy["threshold"])) & (bucket < policy["exploration_rate"]))
    allowed = literal(not policy["enabled"]) | ((~event_rows.c.has_blocked) & (((~unknown) & (score >= policy["threshold"])) | exploring))
    reason = case(
        (literal(not policy["enabled"]), literal("兴趣筛选已关闭")),
        (event_rows.c.has_blocked, literal("命中已屏蔽标签")),
        (exploring, literal("稳定探索样本")),
        (unknown, literal("尚未学习标签偏好，请先补分类")),
        (score < policy["threshold"], literal("低于准入阈值")),
        else_=literal("按标签权重加权"),
    )
    return select(
        event_rows.c.event_id,
        score.label("interest_score"),
        allowed.label("interest_allowed"),
        reason.label("interest_reason"),
        exploring.label("exploring"),
    ).subquery("event_interest")


def event_summaries(session, event_ids: Iterable[str], user_id: str | None = None, policy: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    ids = list(dict.fromkeys(str(event_id) for event_id in event_ids))
    if not ids:
        return {}
    if policy is None:
        from backend.scoring.ranker import load_scoring_config
        policy = load_scoring_config()["preferences"]
    profiles = load_tags(session)
    profile = _profile_map(profiles)
    keys = dict(session.execute(select(EventArticle.event_id, func.min(Article.url))
        .join(Article, Article.id == EventArticle.article_id).where(EventArticle.event_id.in_(ids))
        .group_by(EventArticle.event_id)).all())
    rows = session.execute(
        select(EventTag.event_id, EventTag.tag_id, EventTag.share).where(EventTag.event_id.in_(ids))
    ).all()
    grouped: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for event_id, tag_id, share in rows:
        grouped[event_id].append((tag_id, float(share)))
    counts = {(event_id, value): count for event_id, value, count in session.execute(
        select(EventFeedback.event_id, EventFeedback.value, func.count()).where(EventFeedback.event_id.in_(ids)).group_by(EventFeedback.event_id, EventFeedback.value)
    ).all()}
    mine = {}
    if user_id:
        mine = {event_id: value for event_id, value in session.execute(select(EventFeedback.event_id, EventFeedback.value).where(EventFeedback.user_id == user_id, EventFeedback.event_id.in_(ids))).all()}
    output = {}
    for event_id in ids:
        tag_rows = grouped.get(event_id, [])
        tag_ids = [tag_id for tag_id, _ in tag_rows]
        shares = {tag_id: share for tag_id, share in tag_rows}
        if not tag_ids:
            tag_ids = [tag_id for tag_id, tag in profile.items() if tag.get("slug") == UNKNOWN_SLUG]
            shares = {tag_id: 1.0 for tag_id in tag_ids}
        decision = _interest(tag_ids, profiles, keys.get(event_id) or event_id, _policy(policy), shares)
        tag_data = []
        for tag_id, share in zip(tag_ids, [shares[tag_id] for tag_id in tag_ids]):
            tag = profile.get(tag_id)
            if tag:
                tag_data.append({"id": tag_id, "slug": tag.get("slug"), "name": tag.get("name"), "share": share,
                                 "weight": tag["weight"], "blocked": tag["blocked"], "is_system": tag["is_system"]})
        output[event_id] = {
            "tags": tag_data,
            **decision,
            "my_feedback": int(mine.get(event_id, 0)),
            "feedback": {"likes": int(counts.get((event_id, 1), 0)), "dislikes": int(counts.get((event_id, -1), 0))},
        }
    return output
