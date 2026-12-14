"""Persist collection results, revise events, and coordinate notification tasks."""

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

from backend.collectors.registry import get_adapter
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
from backend.pipeline.config import get_pipeline_config
from backend.pipeline.topics import active_topic, source_query
from backend.scoring.ranker import load_scoring_config, score_event
from backend.scoring.selection import assess_selection
from backend.scoring.signals import calibrated_virality, information_gap, momentum, timeliness
from .cluster import choose_event

ROOT = Path(__file__).resolve().parents[2]


def _hash_content(article: ArticleInput) -> str:
    content = re.sub(r"\s+", " ", (article.content or article.title)).strip().lower()
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _material_content_change(old_title: str, old_content: str, new_title: str, new_content: str) -> bool:
    """Ignore minor text changes such as counters when determining event revisions."""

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
    """Initialize sources only from the repository allowlist, never arbitrary collection URLs supplied by the browser."""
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
                # enabled/interval_seconds are browser-managed state; seeding must not overwrite user settings.
                for key, value in values.items():
                    if key in {"enabled", "interval_seconds"}:
                        continue
                    setattr(source, key, value)


async def _candidate_events() -> list[dict[str, Any]]:
    """Limit events before choosing representative articles so multiple reports of one event do not exhaust the 400-item window."""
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
    """Return existing articles and events by URL/hash so exact deduplication precedes any model call."""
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
    """Extract actual current engagement observations from source metrics; views are not engagement counts."""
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
    """Read only saved, timestamped observations from Article.metrics."""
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
    """Merge source metrics and append a timestamped sample only when actual engagement counts exist."""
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
    # This is a report-count percentile in monitored material, not measured popularity across the web.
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
            "method": "monitored_article_count_percentile", "scope": "Configured, healthy sources only; not web-wide popularity"}
    return heat, coverage


async def _semantic_score_status(
    article: ArticleInput, options: dict[str, Any]
) -> tuple[dict[str, float], str | None]:
    """The optional model assesses only three editorial judgments without fabricating distribution data."""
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
            "Assess only relevance, importance, and producibility as editorial judgments from 0 to 100. Never return or infer momentum, information_gap, or virality.",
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
    """Attempt semantic matching; missing configuration or budget remains unknown without blocking collection."""
    try:
        # New instances configure only a text-chat route by default; only an explicit embedding route may
        # call embed_text, preventing misuse of a chat model for vectors. Legacy deployments retain
        # the settings/config/models.yaml compatibility path.
        from backend.pipeline.config import instance_path, resolve_route
        if instance_path().exists():
            resolve_route("embedding", enforce_billing=False)
        from backend.llm.client import embed_text

        vector, model = await embed_text(article.title + "\n" + article.content[:4000])
        return vector, model, None
    except (ImportError, ModuleNotFoundError, NotConfigured):
        return None, None, "embedding_not_configured"
    except BudgetExceeded:
        return None, None, "embedding_budget_exceeded"
    except Exception as exc:
        # Network or response failures do not block free ingestion; retain the actual, actionable error.
        detail = f"{type(exc).__name__}:{str(exc)[:120]}"
        return None, None, f"embedding_failed:{detail}"


async def _embedding_for(article: ArticleInput) -> tuple[list[float] | None, str | None]:
    """Compatibility embedding wrapper; return null when no call was made."""
    vector, model, _ = await _embedding_for_status(article)
    return vector, model


async def _mark_source_error(source_id: str, error: str) -> None:
    with db_session() as session:
        source = session.get(Source, source_id)
        if source:
            source.last_collected_at = now()
            source.error = error[:2000]


async def collect_and_ingest(source_id: str) -> dict:
    """Separate network collection from database writes; advance successful cursors only after the complete transaction commits."""
    with db_session() as session:
        source = session.get(Source, source_id)
        if source is None:
            raise ValueError(f"Source not found: {source_id}")
        if not source.enabled:
            return {"source_id": source_id, "status": "disabled", "articles": 0}
        kind, url, options, cursor, official = (
            source.kind,
            source.url,
            dict(source.options or {}),
            dict(source.cursor or {}),
            source.official,
        )
    pipeline_config = get_pipeline_config()
    profile = active_topic(pipeline_config)
    notify_enabled = bool(pipeline_config.stages.notify)
    if profile.source_ids is not None and source_id not in profile.source_ids:
        return {
            "source_id": source_id,
            "status": "filtered",
            "skipped": True,
            "reason": "source_not_in_active_topic",
            "skip_reason": "source_not_in_active_topic",
            "topic_id": profile.id,
            "articles": 0,
            "created": 0,
            "updated": 0,
            "deduplicated": 0,
            "notifications": [],
            "filtered": 0,
            "filtered_reasons": {"source_not_in_active_topic": 1},
        }
    adapter = get_adapter(kind)
    configured_query = source_query(profile)
    if configured_query and adapter.supports_query:
        # Inject the active query only into adapters declaring query support; other adapters collect normally,
        # then filter each article by topic eligibility rather than reject an entire mixed-source batch.
        options["query"] = configured_query
    if adapter.kind == "x":
        raise NotConfigured("Paid X API access is not authorized; this system currently uses only free public sources")
    try:
        result = await collect_source(adapter.kind, url, options, cursor)
    except Exception as exc:
        await _mark_source_error(source_id, str(exc))
        raise

    # Exact URL/hash deduplication must precede embedding/LLM calls, preserving observation updates for duplicate articles.
    known = _existing_articles(source_id, result.articles)
    candidates = await _candidate_events()
    # Perform event matching and model calls outside the transaction. Preallocate new event IDs to allow within-batch grouping.
    prepared: list[tuple[ArticleInput, str, list[str], str | None, list[float] | None, str | None]] = []
    semantic_warnings: set[str] = set()
    semantic_scores: dict[str, dict[str, float]] = {}
    selection_config = load_scoring_config()
    from backend.preferences.service import load_tags, classify, evaluate_interest, set_event_tags
    from backend.models import EventTag

    with db_session() as session:
        tags = load_tags(session)
    filtered_reasons: dict[str, int] = {}
    for input_article in result.articles:
        content_hash = _hash_content(input_article)
        known_url = known.get(f"url:{input_article.url}")
        known_hash = known.get(f"hash:{content_hash}")
        admission = assess_selection(input_article.title, input_article.content, config=selection_config)
        # Historical articles retain new observations and deduplication even when outside the active profile;
        # only new candidates with no existing evidence are filtered by topic rules before model calls.
        if not admission["topic_admitted"] and not (known_url or known_hash):
            reason = admission["reason"]
            filtered_reasons[reason] = filtered_reasons.get(reason, 0) + 1
            continue
        tag_ids = classify(input_article.title, input_article.content, tags)
        interest = evaluate_interest(tag_ids, tags, input_article.url, selection_config["preferences"])
        # Saved evidence still receives observation updates; interest changes never delete history. Filter new candidates before inference.
        if not interest["interest_allowed"] and not (known_url or known_hash):
            reason = interest["interest_reason"]
            filtered_reasons[reason] = filtered_reasons.get(reason, 0) + 1
            continue
        article_entities = _entities(input_article, {"entities": options.get("entities", [])})
        article_input = input_article.model_copy(update={"entities": article_entities})
        # Exact URL and content deduplication must precede any billable model call.
        skip_model = (known_url and known_url[0] == content_hash) or known_hash is not None or not interest["interest_allowed"]
        if not skip_model and admission["eligible"]:
            editorial_scores, editorial_warning = await _semantic_score_status(article_input, options)
            if editorial_scores:
                semantic_scores[input_article.url] = editorial_scores
            if editorial_warning:
                semantic_warnings.add(editorial_warning)
        # Exact duplicates incur no embedding cost; the first new article still receives a vector when there are no candidates.
        semantic_warning = None
        if skip_model or not admission["eligible"]:
            embedding, embedding_model = None, None
            event_id = (known_url or known_hash)[1] if skip_model else None
        else:
            embedding, embedding_model, semantic_warning = await _embedding_for_status(article_input)
            if semantic_warning:
                semantic_warnings.add(semantic_warning)
            event_id = await choose_event(
                article_input,
                candidates,
                embedding=embedding,
                embedding_model=embedding_model,
                # Missing embeddings do not imply a missing chat model; the gateway may still review entity candidates.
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
        # Reuse judgments for duplicate URL/hash entries within a collection batch to avoid repeated embedding/LLM calls.
        known.setdefault(f"url:{input_article.url}", (content_hash, event_id))
        known.setdefault(f"hash:{content_hash}", (content_hash, event_id))

    created = updated = deduplicated = 0
    notifications: list[str] = []
    with db_session() as session:
        source = session.scalar(select(Source).where(Source.id == source_id).with_for_update())
        if source is None:
            raise ValueError(f"Source removed during collection: {source_id}")
        collected_cursor = dict(source.cursor or {})
        latest_policy = load_scoring_config()["preferences"]
        latest_tags = load_tags(session)
        for input_article, content_hash, article_entities, event_id, embedding, embedding_model in prepared:
            # Honor feedback received during network/model work; known articles retain original observations.
            tag_ids = classify(input_article.title, input_article.content, latest_tags)
            current_interest = evaluate_interest(tag_ids, latest_tags, input_article.url, latest_policy)
            if not current_interest["interest_allowed"]:
                # The prepared phase adds new entries to known too; use the database to determine whether evidence already exists.
                stored = session.scalar(select(Article.id).where(
                    ((Article.source_id == source_id) & (Article.url == input_article.url)) |
                    (Article.content_hash == content_hash)))
                if stored is None:
                    reason = current_interest["interest_reason"]
                    filtered_reasons[reason] = filtered_reasons.get(reason, 0) + 1
                    continue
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

            # Retain source evidence on the existing event for matching URL/hash or cross-source hashes.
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
            # Ordinary cross-source coverage is not a revision; original-URL content changes or official confirmation are.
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

            saved_tag_ids = list(session.scalars(select(EventTag.tag_id).where(EventTag.event_id == event.id)))
            # Exact duplicate observations do not overwrite manual classification; only new evidence expands event tags.
            if not saved_tag_ids or not exact_duplicate:
                set_event_tags(session, event.id, tag_ids, merge=not is_new_event)
                saved_tag_ids = list(session.scalars(select(EventTag.tag_id).where(EventTag.event_id == event.id)))
            session.flush()
            interest_key = session.scalar(select(func.min(Article.url)).join(
                EventArticle, EventArticle.article_id == Article.id).where(EventArticle.event_id == event.id)) or event.id
            current_interest = evaluate_interest(saved_tag_ids, latest_tags, interest_key, latest_policy)

            factors = dict(options.get("factors", {}))
            for name, value in semantic_scores.get(input_article.url, {}).items():
                factors.setdefault(name, value)
            previous_scored_version = (event.selection or {}).get("scored_version")
            selection = assess_selection(event.title, event.summary, config=selection_config)
            selection["scored_version"] = selection["version"]
            event.selection = selection
            # Rule scores are explainable editorial judgments, not engagement or popularity; configuration and semantic scores cannot bypass topic eligibility.
            factors["relevance"] = 100.0 if selection["topic_admitted"] else None
            factors["importance"] = selection["importance"]
            factors.setdefault("timeliness", timeliness(event.first_seen_at))
            # Use actual samples from the same source article, never engagement from other platforms,
            # and never count an event snapshot from the same observation as a second sample.
            momentum_value, sample_count = momentum(article_samples)
            factors.setdefault("momentum", momentum_value)
            factors.setdefault("momentum_samples", sample_count)
            observed_heat, source_coverage = _regional_observations(session, event.id, source_id)
            # Reject manually configured popularity constants; derive signals from actual healthy-source material and calibration samples.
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
                selection=selection,
            )
            event.score = scored["score"]
            event.score_coverage = scored["coverage"]
            event.factors = scored["factors"]
            # Scoring tiers do not overwrite lifecycle states such as observing/claimed/producing/ready/published.
            if event.status in {"observing", "candidate"} and not scored["notify"]:
                event.status = scored.get("status", "candidate")
            # Only successful notification workers advance notified; an existing notified state is not reversed by a lower score.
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
            # Changing editorial rules is not a news development; do not issue new notifications for unchanged historical content.
            crossed_threshold = previous_scored_version == selection["version"] and ((
                previous_score is None and scored["score"] is not None and scored["score"] >= high_threshold
            ) or (previous_score is not None and previous_score < high_threshold <= (scored["score"] or 0)))
            should_notify = bool(notify_enabled and scored["notify"] and current_interest["interest_allowed"]
                                 and (is_new_event or revision_changed or crossed_threshold))
            if should_notify:
                job_id = _queue_notify(session, event.id, event.revision)
                if job_id:
                    notifications.append(job_id)
        # Do not overwrite a newer cursor committed by concurrent collection during this network request.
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
        "filtered": sum(filtered_reasons.values()),
        "filtered_reasons": filtered_reasons,
    }
    if semantic_warnings:
        response["warnings"] = sorted(semantic_warnings)
        response["semantic_status"] = "unknown"
    else:
        response["semantic_status"] = "executed" if any(item[4] for item in prepared) else "not_needed"
    return response
