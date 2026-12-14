"""Deterministic content tags and a lightweight, rebuildable team interest profile."""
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

# Aliases are multilingual input data, matched as plain text rather than regex; keep them specific so generic AI terms do not contaminate every topic profile.
SEED_TAGS = (
    {"slug": "model-release", "name": "Model releases", "description": "New models, model versions, or weight releases", "aliases": ["模型发布", "model release", "foundation model", "language model"]},
    {"slug": "reasoning-models", "name": "Reasoning models", "description": "Reasoning models and capabilities", "aliases": ["推理模型", "reasoning model", "reasoning models"]},
    {"slug": "ai-agents", "name": "AI Agent", "description": "Agents and autonomous tool use", "aliases": ["智能体", "AI agent", "AI agents", "autonomous agent"]},
    {"slug": "ai-coding", "name": "AI coding", "description": "Coding assistants, code generation, and AI for software engineering", "aliases": ["AI 编程", "code generation", "coding assistant", "AI coding"]},
    {"slug": "multimodal", "name": "Multimodal", "description": "Multimodal capabilities across text, images, audio, and video", "aliases": ["多模态", "multimodal"]},
    {"slug": "image-generation", "name": "Image generation", "description": "Models for image generation, editing, and visual creation", "aliases": ["图像生成", "图片生成", "image generation", "text-to-image"]},
    {"slug": "video-generation", "name": "Video generation", "description": "Video generation and editing models", "aliases": ["视频生成", "video generation", "text-to-video"]},
    {"slug": "voice-audio", "name": "Speech and audio", "description": "Speech recognition, synthesis, and audio models", "aliases": ["语音识别", "语音合成", "音频模型", "speech synthesis", "audio model"]},
    {"slug": "robotics", "name": "Robotics", "description": "Robot hardware, control, and embodied intelligence", "aliases": ["机器人", "具身智能", "robotics", "embodied intelligence"]},
    {"slug": "autonomous-driving", "name": "Autonomous driving", "description": "Autonomous and assisted driving technologies", "aliases": ["自动驾驶", "辅助驾驶", "autonomous driving", "self-driving"]},
    {"slug": "open-source-models", "name": "Open-source models", "description": "Open-source models and the open-weights ecosystem", "aliases": ["开源模型", "开放权重", "open source model", "open weights"]},
    {"slug": "training-finetuning", "name": "Training and fine-tuning", "description": "Pretraining, training methods, and fine-tuning", "aliases": ["模型训练", "微调", "fine-tuning", "model training", "pretraining"]},
    {"slug": "inference-deployment", "name": "Inference and deployment", "description": "Inference services, deployment, and model runtimes", "aliases": ["推理部署", "模型部署", "inference deployment", "model serving", "inference server"]},
    {"slug": "chips-compute", "name": "Chips and compute", "description": "AI chips, compute, and data center infrastructure", "aliases": ["AI 芯片", "算力", "AI chip", "AI accelerator", "compute cluster"]},
    {"slug": "ai-products", "name": "AI applications", "description": "User-facing AI applications and products", "aliases": ["AI 应用", "AI 产品", "AI application", "AI product"]},
    {"slug": "benchmarks", "name": "Evaluation and benchmarks", "description": "Model evaluation, benchmarks, and leaderboards", "aliases": ["模型评测", "基准测试", "benchmark", "model evaluation", "leaderboard"]},
    {"slug": "frontier-research", "name": "Frontier research", "description": "Frontier AI papers and research developments", "aliases": ["前沿研究", "AI 研究", "AI research", "machine learning research"]},
    {"slug": "business-funding", "name": "Business and funding", "description": "AI company developments, investment, and funding", "aliases": ["AI 融资", "人工智能公司", "AI funding", "AI startup", "acquisition"]},
    {"slug": "safety-alignment", "name": "Safety and alignment", "description": "Model safety, governance, and alignment research", "aliases": ["AI 安全", "模型对齐", "AI safety", "alignment", "model safety"]},
    {"slug": "policy-copyright", "name": "Policy and copyright", "description": "AI regulation, policy, and copyright", "aliases": ["AI 政策", "人工智能监管", "AI regulation", "AI copyright", "copyright"]},
    {"slug": UNKNOWN_SLUG, "name": "Unclassified", "description": "Content that has not matched a topic tag yet", "aliases": [], "is_system": True},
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
    # Require word boundaries for English aliases while preserving Unicode phrase matching.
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
    """Insert only missing seeds without overwriting tags maintained by administrators.

    Retain historical AI seeds; non-AI profiles additionally insert stable tags with a ``topic-`` prefix,
    so manually maintained tags and existing AI tags from migration 0004 are not overwritten.
    """
    existing = set(session.scalars(select(Tag.slug)))
    seeds = [dict(seed) for seed in SEED_TAGS]
    profile = active_topic()
    aliases = list(dict.fromkeys([profile.name, *profile.include, *profile.tags]))
    for slug, name in topic_tag_slugs(profile):
        seeds.append({
            "slug": slug,
            "name": name,
            "description": f"Active topic: {name}",
            "aliases": list(dict.fromkeys([name, *aliases])),
            "is_system": False,
        })
    missing = [dict(seed, base_weight=1.0, blocked=False, is_system=seed.get("is_system", False))
               for seed in seeds if seed["slug"] not in existing]
    if missing:
        # Initial access may be concurrent; unique-slug upserts must not overwrite manual edits.
        session.execute(insert(Tag).values(missing).on_conflict_do_nothing(index_elements=[Tag.slug]))
    session.flush()


def load_tags(session) -> list[dict[str, Any]]:
    """Load tags and the current team profile with one aggregate query."""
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
        # Unclassified is a routing bucket; unknown stories must not become one learnable topic.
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
    """Classify only the title and lead, returning at most three specific topic tags."""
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
            # Prefer longer, specific phrases so broad aliases do not crowd out other genuine topics.
            strength = sum(min(len(hit), 80) for hit in hits) + 20 * len(hits)
            matches.append((strength, max(map(len, hits)), str(_tag_value(tag, "id")), bool(_tag_value(tag, "blocked", False))))
    # Reuse editorial rules to identify explicit model releases rather than treating GPT or a company name alone as a release.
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
        return {"interest_score": 0.0, "interest_allowed": False, "interest_reason": "Matched a blocked tag", "exploring": False}
    if not normal:
        score = 0.0
        reason = "No tag preferences learned yet; add classification first"
    else:
        denominator = sum(share for _, share, _ in normal) or len(normal)
        score = sum(share * weight for _, share, weight in normal) / denominator
        reason = "Weighted by tag preferences"
        if unknown:
            reason += "; includes an unclassified tag"
    exploring = policy["enabled"] and _bucket(key) < policy["exploration_rate"] and (not normal or score < policy["threshold"])
    allowed = not policy["enabled"] or (bool(normal) and score >= policy["threshold"]) or exploring
    if not policy["enabled"]:
        reason = "Interest filtering is disabled"
    elif exploring:
        reason += "; stable exploration sample"
    elif not allowed:
        reason += "; below the eligibility threshold"
    return {"interest_score": round(score, 8), "interest_allowed": allowed, "interest_reason": reason, "exploring": exploring}


def evaluate_interest(tag_ids: list[str], tags: Iterable[Any], key: str, policy: dict[str, Any] | None) -> dict[str, Any]:
    return _interest([str(tag_id) for tag_id in (tag_ids or [])], tags, key, _policy(policy))


def set_event_tags(session, event_id: str, tag_ids: list[str], merge: bool = False) -> None:
    """Atomically replace or merge event tags and normalize attribution shares."""
    event = session.scalar(select(Event).where(Event.id == event_id).with_for_update())
    if not event:
        raise ValueError("Event not found")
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
        raise ValueError("Includes a nonexistent tag")
    unknown_ids = [tag_id for tag_id in requested if profile[tag_id].get("slug") == UNKNOWN_SLUG]
    normal_ids = [tag_id for tag_id in requested if tag_id not in unknown_ids]
    if merge and normal_ids:
        unknown_ids = []
        # Limit attribution scope when new sources add tags; blocked tags take precedence and must not be hidden by truncation.
        normal_ids = sorted(normal_ids, key=lambda tag_id: (not profile[tag_id].get("blocked"), tag_id))[:3]
    elif unknown_ids and normal_ids:
        raise ValueError("Unclassified cannot be combined with topic tags")
    if len(normal_ids) > 3:
        raise ValueError("At most three regular tags are allowed")
    session.execute(delete(EventTag).where(EventTag.event_id == event_id))
    selected = unknown_ids[:1] or normal_ids
    share = 1.0 / len(selected)
    session.add_all([EventTag(event_id=event_id, tag_id=tag_id, share=share) for tag_id in selected])
    session.flush()


def event_interest_query(tags: Iterable[Any], policy: dict[str, Any] | None):
    """Build a SQL subquery that computes, filters, and ranks interest before pagination."""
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
        (literal(not policy["enabled"]), literal("Interest filtering is disabled")),
        (event_rows.c.has_blocked, literal("Matched a blocked tag")),
        (exploring, literal("Stable exploration sample")),
        (unknown, literal("No tag preferences learned yet; add classification first")),
        (score < policy["threshold"], literal("Below the eligibility threshold")),
        else_=literal("Weighted by tag preferences"),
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
