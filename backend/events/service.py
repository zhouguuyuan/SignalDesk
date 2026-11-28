"""采集结果入库、事件修订和通知任务编排。"""

from __future__ import annotations

import hashlib
import math
import re
from difflib import SequenceMatcher
from pathlib import Path
from datetime import timedelta
from typing import Any

import yaml
from sqlalchemy import select, func

from backend.collectors.service import collect_source
from backend.contracts import ArticleInput, BudgetExceeded, NotConfigured
from backend.db import db_session
from backend.models import (
    DEFAULT_SOURCE_INTERVAL_SECONDS,
    Article,
    Event,
    EventArticle,
    EventSnapshot,
    Source,
    now,
    uid,
)
from backend.scoring.ranker import score_event
from backend.notifications.topics import is_push_topic
from backend.scoring.signals import calibrated_virality, information_gap, momentum, relevance, timeliness
from .cluster import choose_event

ROOT = Path(__file__).resolve().parents[2]


def _hash_content(article: ArticleInput) -> str:
    content = re.sub(r"\s+", " ", (article.content or article.title)).strip().lower()
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _material_content_change(old_title: str, old_content: str, new_title: str, new_content: str) -> bool:
    """判定事件修订时，忽略计数器等轻微正文变动。"""

    def stable_text(value: str) -> str:
        value = re.sub(
            r"(?:likes?|comments?|shares?|views?|points?|阅读|点赞|评论|分享)\s*[:：]?\s*\d[\d,]*(?:\.\d+)?",
            "",
            value,
            flags=re.IGNORECASE,
        )
        value = re.sub(r"\s+", " ", value).strip().casefold()
        return value

    old_title_text = stable_text(old_title)
    new_title_text = stable_text(new_title)
    if old_title_text != new_title_text:
        return True
    old_text = stable_text(old_content)
    new_text = stable_text(new_content)
    if old_text == new_text:
        return False
    return SequenceMatcher(None, old_text, new_text).ratio() < 0.97


def _is_official_breaking(title: str, options: dict[str, Any]) -> bool:
    if not options.get("official_breaking"):
        return False
    keywords = options.get("official_breaking_keywords") or [
        "launch",
        "release",
        "introduc",
        "announce",
        "发布",
        "推出",
        "上线",
        "重大",
    ]
    lowered = title.lower()
    return any(str(keyword).lower() in lowered for keyword in keywords)


def _load_entity_aliases() -> list[tuple[str, list[str]]]:
    path = ROOT / "config" / "entities.yaml"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        payload = yaml.safe_load(handle) or {}
    result = []
    for item in payload.get("entities", []) if isinstance(payload, dict) else []:
        if isinstance(item, dict) and item.get("name"):
            result.append(
                (str(item["name"]).lower(), [str(alias).lower() for alias in item.get("aliases", [])])
            )
    return result


def _entities(article: ArticleInput, options: dict[str, Any]) -> list[str]:
    values = {item.lower() for item in article.entities}
    text = f"{article.title} {article.content}".lower()
    for canonical, aliases in _load_entity_aliases():
        if any(term and term in text for term in [canonical, *aliases]):
            values.add(canonical)
    for entity in options.get("entities", []):
        if isinstance(entity, str) and entity.lower() in text:
            values.add(entity.lower())
    return sorted(values)


def _queue_notify(session, event_id: str, revision: int) -> str | None:
    try:
        from backend.jobs.queue import enqueue
    except (ImportError, ModuleNotFoundError):
        return None
    job = enqueue(
        session,
        "notify",
        {"event_id": event_id, "revision": revision},
        f"notify:{event_id}:{revision}",
        event_id=event_id,
    )
    return getattr(job, "id", None) if job is not None else None


def _load_source_config() -> list[dict[str, Any]]:
    path = ROOT / "config" / "sources.yaml"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        payload = yaml.safe_load(handle) or {}
    return payload.get("sources", []) if isinstance(payload, dict) else []


def seed_sources() -> None:
    """仅从仓库白名单初始化来源，不接受前端传入的任意抓取地址。"""
    with db_session() as session:
        for item in _load_source_config():
            if not isinstance(item, dict) or not item.get("id") or not item.get("url"):
                continue
            source = session.get(Source, str(item["id"]))
            values = {
                "name": str(item.get("name", item["id"])),
                "kind": str(item.get("kind", "rss")),
                "url": str(item["url"]),
                "region": str(item.get("region", "overseas")),
                "official": bool(item.get("official", False)),
                "enabled": bool(item.get("enabled", True)),
                "interval_seconds": int(item.get("interval_seconds", DEFAULT_SOURCE_INTERVAL_SECONDS)),
                "options": dict(item.get("options", {})),
            }
            if source is None:
                session.add(Source(id=str(item["id"]), **values))
            else:
                # enabled/interval_seconds 是前端可管理状态，seed 不能覆盖用户设置。
                for key, value in values.items():
                    if key in {"enabled", "interval_seconds"}:
                        continue
                    setattr(source, key, value)


async def _candidate_events() -> list[dict[str, Any]]:
    """先限制事件数再取代表文章，避免一个事件的多篇报道耗尽 400 条范围。"""
    with db_session() as session:
        events = session.scalars(select(Event).order_by(Event.updated_at.desc()).limit(400)).all()
        candidates = []
        for event in events:
            article = session.scalar(
                select(Article)
                .join(EventArticle, Article.id == EventArticle.article_id)
                .where(EventArticle.event_id == event.id)
                .order_by(Article.published_at.desc().nullslast(), Article.discovered_at.desc())
            )
            candidates.append(
                {
                    "id": event.id,
                    "title": event.title,
                    "entities": event.entities or [],
                    "published_at": (article.published_at if article else None) or event.first_seen_at,
                    "embedding": article.embedding if article else None,
                    "model": article.embedding_model if article else None,
                }
            )
        return candidates


def _existing_articles(source_id: str, inputs: list[ArticleInput]) -> dict[str, tuple[str, str | None]]:
    """返回 URL/hash 的已有文章及其事件，供精确去重优先于任何模型调用。"""
    if not inputs:
        return {}
    urls = [item.url for item in inputs]
    hashes = [_hash_content(item) for item in inputs]
    with db_session() as session:
        rows = session.execute(
            select(Article, EventArticle.event_id)
            .outerjoin(EventArticle, Article.id == EventArticle.article_id)
            .where(
                ((Article.source_id == source_id) & Article.url.in_(urls)) | Article.content_hash.in_(hashes)
            )
        ).all()
        result: dict[str, tuple[str, str | None]] = {}
        for article, event_id in rows:
            value = (article.content_hash, event_id)
            result[f"url:{article.url}"] = value
            result[f"hash:{article.content_hash}"] = value
        return result


_INTERACTION_KEYS = (
    "interactions",
    "interaction_count",
    "engagement",
    "engagements",
    "likes",
    "comments",
    "shares",
    "reposts",
    "quotes",
    "bookmarks",
    "points",
    "score",
    "upvotes",
)


def _interaction_count(metrics: Any) -> float | None:
    """从来源指标提取当前真实互动观测；不把播放量当互动数。"""
    if not isinstance(metrics, dict):
        return None
    for key in _INTERACTION_KEYS[:4]:
        value = metrics.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
            return max(0.0, float(value))
    values = [metrics.get(key) for key in _INTERACTION_KEYS[4:]]
    numeric = [
        float(value)
        for value in values
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))
    ]
    return sum(numeric) if numeric else None


def _metric_samples(metrics: Any) -> list[dict[str, Any]]:
    """只读取 Article.metrics 中带时间戳的已保存观测。"""
    if not isinstance(metrics, dict):
        return []
    raw = metrics.get("_interaction_samples", metrics.get("interaction_samples", metrics.get("history", [])))
    if not isinstance(raw, list):
        return []
    samples = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        value = item.get("value", item.get("interactions", item.get("count")))
        at = item.get("at", item.get("observed_at", item.get("timestamp")))
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
            and isinstance(at, str)
        ):
            samples.append({"value": max(0.0, float(value)), "at": at})
    return samples


def _record_metric_observation(
    existing: Any, incoming: Any, observed_at
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """合并来源指标；仅在当前确有互动数时追加真实时间样本。"""
    merged = dict(existing) if isinstance(existing, dict) else {}
    if isinstance(incoming, dict):
        merged.update(incoming)
    samples = _metric_samples(existing)
    current = _interaction_count(incoming)
    if current is not None:
        samples.append({"value": current, "at": observed_at.isoformat()})
    samples = samples[-20:]
    if samples:
        merged["_interaction_samples"] = samples
    return merged, samples


def _sample_heat(counts: dict[str, int], event_id: str, *, fresh_sources: int, coverage: float) -> float | None:
    # 这是已监控语料中的报道数量分位数，不代表全网真实热度。
    if fresh_sources < 2 or coverage < 0.7 or len(counts) < 20:
        return None
    observed = counts.get(event_id, 0)
    if observed == 0:
        return 0.0
    return 100.0 * sum(count <= observed for count in counts.values()) / len(counts)


def _regional_observations(session, event_id: str, current_source_id: str) -> tuple[dict, dict]:
    at = now()
    sources = session.scalars(select(Source).where(Source.enabled.is_(True), Source.kind != "x")).all()
    heat, coverage = {}, {}
    for region in ("overseas", "domestic"):
        monitored = [source for source in sources if source.region == region]
        fresh = [source.id for source in monitored if source.id == current_source_id or (
            source.last_success_at and not source.error and (at - source.last_success_at).total_seconds() <= max(300, source.interval_seconds * 3)
        )]
        fraction = len(fresh) / len(monitored) if monitored else 0.0
        counts = dict(session.execute(
            select(EventArticle.event_id, func.count(func.distinct(Article.id)))
            .join(Article, Article.id == EventArticle.article_id)
            .where(Article.source_id.in_(fresh), Article.discovered_at >= at - timedelta(hours=6))
            .group_by(EventArticle.event_id)
        ).all()) if fresh else {}
        heat[region] = _sample_heat(counts, event_id, fresh_sources=len(fresh), coverage=fraction)
        coverage[region] = {"healthy_sources": len(fresh), "monitored_sources": len(monitored),
            "coverage": fraction, "event_mentions": counts.get(event_id) if fresh else None,
            "calibration_events": len(counts), "window_hours": 6,
            "method": "monitored_article_count_percentile", "scope": "仅已配置且健康的来源；不是全网热度"}
    return heat, coverage


async def _semantic_score_status(
    article: ArticleInput, options: dict[str, Any]
) -> tuple[dict[str, float], str | None]:
    """可选模型只评估三项编辑判断，不补造传播数据。"""
    if options.get("semantic_scoring") is not True:
        return {}, None
    explicit = options.get("factors") if isinstance(options.get("factors"), dict) else {}
    missing = [name for name in ("relevance", "importance", "producibility") if name not in explicit]
    if not missing:
        return {}, None
    try:
        from backend.llm.client import complete_json

        result = await complete_json(
            "scoring",
            "只评估 relevance、importance、producibility 三项编辑判断，数值为 0 到 100。不得返回或推断 momentum、information_gap、virality。",
            {"article": article.model_dump(mode="json"), "missing": missing},
            {
                "type": "object",
                "properties": {
                    name: {"type": "number"} for name in ("relevance", "importance", "producibility")
                },
                "required": missing,
            },
        )
    except (NotConfigured, BudgetExceeded):
        return {}, "scoring_not_configured_or_budget_exceeded"
    except Exception:
        return {}, "scoring_failed"
    scores = {}
    for name in ("relevance", "importance", "producibility"):
        value = result.get(name)
        if (
            name in missing
            and isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
        ):
            scores[name] = max(0.0, min(100.0, float(value)))
    return scores, None


async def _embedding_for_status(article: ArticleInput) -> tuple[list[float] | None, str | None, str | None]:
    """尝试语义匹配；未配置或预算不足只标记未知，不阻断采集。"""
    try:
        from backend.llm.client import embed_text

        vector, model = await embed_text(article.title + "\n" + article.content[:4000])
        return vector, model, None
    except (ImportError, ModuleNotFoundError, NotConfigured):
        return None, None, "embedding_not_configured"
    except BudgetExceeded:
        return None, None, "embedding_budget_exceeded"
    except Exception as exc:
        # 网络/响应失败不阻断免费入库；保留可操作的真实失败原因。
        detail = f"{type(exc).__name__}:{str(exc)[:120]}"
        return None, None, f"embedding_failed:{detail}"


async def _embedding_for(article: ArticleInput) -> tuple[list[float] | None, str | None]:
    """兼容调用方的 embedding 封装；未执行时诚实返回 null。"""
    vector, model, _ = await _embedding_for_status(article)
    return vector, model


async def _mark_source_error(source_id: str, error: str) -> None:
    with db_session() as session:
        source = session.get(Source, source_id)
        if source:
            source.last_collected_at = now()
            source.error = error[:2000]


async def collect_and_ingest(source_id: str) -> dict:
    """网络采集和数据库写入分离，成功游标只在完整事务提交后更新。"""
    with db_session() as session:
        source = session.get(Source, source_id)
        if source is None:
            raise ValueError(f"来源不存在: {source_id}")
        if not source.enabled:
            return {"source_id": source_id, "status": "disabled", "articles": 0}
        kind, url, options, cursor, official = (
            source.kind,
            source.url,
            dict(source.options or {}),
            dict(source.cursor or {}),
            source.official,
        )
    if kind == "x":
        raise NotConfigured("收费 X API 未授权；本系统当前仅使用免费公开来源")
    try:
        result = await collect_source(kind, url, options, cursor)
    except Exception as exc:
        await _mark_source_error(source_id, str(exc))
        raise

    # 精确 URL/hash 去重必须先于 embedding/LLM；这也保留重复文章的观测更新路径。
    known = _existing_articles(source_id, result.articles)
    candidates = await _candidate_events()
    # 事件判别和模型调用在事务外完成。预分配新事件 ID，使同一批次可以归并。
    prepared: list[tuple[ArticleInput, str, list[str], str | None, list[float] | None, str | None]] = []
    semantic_warnings: set[str] = set()
    semantic_scores: dict[str, dict[str, float]] = {}
    for input_article in result.articles:
        content_hash = _hash_content(input_article)
        known_url = known.get(f"url:{input_article.url}")
        known_hash = known.get(f"hash:{content_hash}")
        article_entities = _entities(input_article, {"entities": options.get("entities", [])})
        article_input = input_article.model_copy(update={"entities": article_entities})
        # URL 和正文精确去重必须先于任何收费模型调用。
        skip_model = (known_url and known_url[0] == content_hash) or known_hash is not None
        if not skip_model:
            editorial_scores, editorial_warning = await _semantic_score_status(article_input, options)
            if editorial_scores:
                semantic_scores[input_article.url] = editorial_scores
            if editorial_warning:
                semantic_warnings.add(editorial_warning)
        # 完全重复项不付 embedding 费用；首条新文章即使候选为空也生成向量。
        semantic_warning = None
        if skip_model:
            embedding, embedding_model = None, None
            event_id = (known_url or known_hash)[1]
        else:
            embedding, embedding_model, semantic_warning = await _embedding_for_status(article_input)
            if semantic_warning:
                semantic_warnings.add(semantic_warning)
            event_id = await choose_event(
                article_input,
                candidates,
                embedding=embedding,
                embedding_model=embedding_model,
                # 缺少 Embedding 不等于缺少聊天模型；网关仍可复核实体候选。
                allow_semantic=options.get("semantic_clustering", True) is True,
            )
        if event_id is None:
            event_id = uid()
            candidates.append(
                {
                    "id": event_id,
                    "title": article_input.title,
                    "entities": article_entities,
                    "published_at": article_input.published_at,
                    "embedding": embedding,
                    "model": embedding_model,
                }
            )
        prepared.append((article_input, content_hash, article_entities, event_id, embedding, embedding_model))
        # 同一采集批次内重复 URL/hash 也复用判定结果，避免重复 embedding/LLM。
        known.setdefault(f"url:{input_article.url}", (content_hash, event_id))
        known.setdefault(f"hash:{content_hash}", (content_hash, event_id))

    created = updated = deduplicated = 0
    notifications: list[str] = []
    with db_session() as session:
        source = session.scalar(select(Source).where(Source.id == source_id).with_for_update())
        if source is None:
            raise ValueError(f"来源在采集期间被删除: {source_id}")
        collected_cursor = dict(source.cursor or {})
        for input_article, content_hash, article_entities, event_id, embedding, embedding_model in prepared:
            existing_url = session.scalar(
                select(Article).where(Article.source_id == source_id, Article.url == input_article.url)
            )
            existing_hash = session.scalar(select(Article).where(Article.content_hash == content_hash))
            exact_duplicate = existing_url is not None and existing_url.content_hash == content_hash
            previous_score = None
            material_change = False
            observed_at = now()
            if existing_url is not None:
                if not exact_duplicate:
                    material_change = _material_content_change(
                        existing_url.title, existing_url.content, input_article.title, input_article.content
                    )
                    existing_url.title = input_article.title
                    existing_url.content = input_article.content
                    existing_url.content_hash = content_hash
                    existing_url.published_at = input_article.published_at
                    existing_url.entities = article_entities
                    if embedding:
                        existing_url.embedding = embedding
                        existing_url.embedding_model = embedding_model
                    updated += 1
                existing_url.metrics, article_samples = _record_metric_observation(
                    existing_url.metrics, input_article.metrics, observed_at
                )
                article = existing_url
                deduplicated += int(exact_duplicate)
                previous_event_link = session.scalar(
                    select(EventArticle).where(EventArticle.article_id == article.id)
                )
            else:
                metrics, article_samples = _record_metric_observation({}, input_article.metrics, observed_at)
                article = Article(
                    source_id=source_id,
                    url=input_article.url,
                    title=input_article.title,
                    content=input_article.content,
                    content_hash=content_hash,
                    author=input_article.author,
                    language=input_article.language,
                    published_at=input_article.published_at,
                    metrics=metrics,
                    entities=article_entities,
                    embedding=embedding,
                    embedding_model=embedding_model,
                )
                session.add(article)
                session.flush()
                created += 1
                previous_event_link = None

            # URL/hash 相同或跨来源 hash 相同，都沿既有事件保留来源证据。
            linked_event_id = previous_event_link.event_id if previous_event_link else None
            if linked_event_id is None and existing_hash is not None:
                linked_event_id = session.scalar(
                    select(EventArticle.event_id).where(EventArticle.article_id == existing_hash.id)
                )
            event = session.get(Event, linked_event_id or event_id)
            is_new_event = event is None
            if event is None:
                event = Event(
                    id=event_id,
                    title=input_article.title,
                    summary=input_article.content[:2000],
                    entities=article_entities,
                    credibility="official" if official else "unconfirmed",
                )
                session.add(event)
                session.flush()
            previous_score = event.score
            official_confirmation = bool(official and event.credibility != "official")
            if official_confirmation:
                event.credibility = "official"
            # 普通跨来源报道不构成 revision；原 URL 内容变化或官方确认才构成 revision。
            revision_changed = bool(material_change or official_confirmation) and not is_new_event
            if revision_changed:
                event.summary = input_article.content[:2000] or event.summary
                event.revision += 1
            event.entities = sorted(set(event.entities or []) | set(article_entities))
            link = session.get(EventArticle, {"event_id": event.id, "article_id": article.id})
            if link is None:
                session.add(
                    EventArticle(
                        event_id=event.id, article_id=article.id, method="new" if is_new_event else "cluster"
                    )
                )

            factors = dict(options.get("factors", {}))
            for name, value in semantic_scores.get(input_article.url, {}).items():
                factors.setdefault(name, value)
            factors.setdefault(
                "relevance",
                relevance(
                    input_article.title, input_article.content, article_entities, options.get("keywords", [])
                ),
            )
            factors.setdefault("timeliness", timeliness(event.first_seen_at))
            # 仅使用同一来源文章的真实样本；不能混入其他平台的互动量，
            # 也不能把同次观测的事件快照当作第二次采样。
            momentum_value, sample_count = momentum(article_samples)
            factors.setdefault("momentum", momentum_value)
            factors.setdefault("momentum_samples", sample_count)
            observed_heat, source_coverage = _regional_observations(session, event.id, source_id)
            # 不接受配置中手写的热度常量；由健康来源的真实语料与校准样本生产。
            overseas_heat = observed_heat["overseas"]
            domestic_heat = observed_heat["domestic"]
            if overseas_heat is not None and domestic_heat is not None:
                factors.setdefault("information_gap", information_gap(overseas_heat, domestic_heat))
            factors.setdefault(
                "virality",
                calibrated_virality(
                    options.get("virality", _interaction_count(input_article.metrics)),
                    options.get("virality_calibration"),
                ),
            )
            scored = score_event(
                factors,
                event.credibility,
                official_breaking=official and _is_official_breaking(input_article.title, options),
            )
            event.score = scored["score"]
            event.score_coverage = scored["coverage"]
            event.factors = scored["factors"]
            # 评分等级不覆盖 observing/claimed/producing/ready/published 等业务生命周期。
            if event.status in {"observing", "candidate"} and not scored["notify"]:
                event.status = scored.get("status", "candidate")
            # notified 仅由通知 worker 成功后推进；已有 notified 不因低分回退。
            snapshot_factors = dict(scored["factors"])
            snapshot_factors["collection_coverage"] = source_coverage
            current_interactions = _interaction_count(input_article.metrics)
            if current_interactions is not None:
                snapshot_factors["interaction_count"] = current_interactions
            session.add(
                EventSnapshot(
                    event_id=event.id,
                    score=scored["score"],
                    coverage=scored["coverage"],
                    factors=snapshot_factors,
                    overseas_heat=overseas_heat,
                    domestic_heat=domestic_heat,
                    config_version=scored.get("config_version", "scoring-v1"),
                )
            )
            high_threshold = float(scored.get("high_threshold", 85))
            crossed_threshold = (
                previous_score is None and scored["score"] is not None and scored["score"] >= high_threshold
            ) or (previous_score is not None and previous_score < high_threshold <= (scored["score"] or 0))
            should_notify = (
                scored["notify"]
                and is_push_topic(event.title)
                and (is_new_event or revision_changed or crossed_threshold)
            )
            if should_notify:
                job_id = _queue_notify(session, event.id, event.revision)
                if job_id:
                    notifications.append(job_id)
        # 若网络请求期间已有并发采集提交游标，本次结果不能覆盖更新的游标。
        if collected_cursor == cursor:
            source.cursor = result.cursor
        source.last_collected_at = now()
        source.last_success_at = now()
        source.error = None
    response = {
        "source_id": source_id,
        "status": "ok",
        "articles": len(result.articles),
        "created": created,
        "updated": updated,
        "deduplicated": deduplicated,
        "notifications": notifications,
    }
    if semantic_warnings:
        response["warnings"] = sorted(semantic_warnings)
        response["semantic_status"] = "unknown"
    else:
        response["semantic_status"] = "executed" if any(item[4] for item in prepared) else "not_needed"
    return response
