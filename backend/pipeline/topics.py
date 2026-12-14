"""Deterministic helpers for the active topic profile.

The sole source of topic configuration is ``get_pipeline_config().topic``. This module
converts it to stable collection queries, article eligibility rules, and tag seeds without reading a second configuration.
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
    """Return the active profile, using the sole instance configuration entry point when no argument is given."""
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
    """Resolve the importance threshold from instance configuration, falling back to scoring configuration for legacy deployments."""
    if instance_path().exists():
        return active_topic().minimum_importance
    return float(fallback)


def _normalise(value: str) -> str:
    value = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"\s+", " ", value).strip().casefold()


def _terms(values: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    result: list[str] = []
    for value in values:
        # Split comma/OR query expressions, retaining literal matching rather than introducing regex semantics.
        pieces = re.split(r"\s+(?:OR|or)\s+|[,，]", value)
        for piece in pieces:
            term = _normalise(piece)
            if term and term not in result:
                result.append(term)
    return tuple(result)


def topic_terms(profile: TopicProfile) -> tuple[str, ...]:
    """Return inclusion terms for article eligibility, falling back to the topic name when none are configured."""
    terms = _terms(profile.include)
    if terms:
        return terms
    # query is a collector expression; use it for article eligibility only when no explicit include terms exist.
    query_terms = _terms((profile.query,))
    return query_terms or _terms((profile.name,))


def match_topic(title: str, content: str, profile: TopicProfile | None = None) -> dict[str, Any]:
    """Apply explainable literal rules to non-AI profiles without generating quality or popularity scores."""
    profile = profile or active_topic()
    if profile.is_ai:
        return {"matched": None, "reason": "The AI profile uses established editorial selection rules", "term": None}
    text = _normalise(f"{title}\n{content}")[:10000]
    excluded = _terms(profile.exclude)
    excluded_hit = next((term for term in excluded if term in text), None)
    if excluded_hit:
        return {"matched": False, "reason": f"Matched excluded term: {excluded_hit}", "term": excluded_hit}
    terms = topic_terms(profile)
    included_hit = next((term for term in terms if term in text), None)
    if included_hit:
        return {"matched": True, "reason": f"Matched topic term: {included_hit}", "term": included_hit}
    return {"matched": False, "reason": "The title and lead do not match active topic terms", "term": None}


def source_query(profile: TopicProfile | None = None) -> str | None:
    """Return the active query for query-capable adapters; preserve the legacy default for an unconfigured AI query."""
    profile = profile or active_topic()
    if profile.query:
        return profile.query
    if profile.is_ai:
        return None
    terms = topic_terms(profile)
    return " OR ".join(terms) if terms else profile.name


def topic_tag_slugs(profile: TopicProfile | None = None) -> tuple[tuple[str, str], ...]:
    """Return stable custom tag slug/name pairs for the active topic."""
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
        # Prefix custom tags with topic- to avoid overwriting historical AI tags or manually created tags.
        if not slug.startswith("topic-"):
            slug = "topic-" + slug
        pair = (slug[:80], label[:100])
        if pair not in result:
            result.append(pair)
    return tuple(result)


def topic_version(profile: TopicProfile | None = None) -> str:
    profile = profile or active_topic()
    return f"{profile.id}-r{profile.revision}"
