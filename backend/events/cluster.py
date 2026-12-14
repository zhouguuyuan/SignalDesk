"""Cross-source event grouping; without model configuration, semantic grouping is not claimed."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from backend.contracts import ArticleInput, BudgetExceeded, NotConfigured


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9][a-z0-9._-]{1,}|[一-鿿]{2,}", text.lower())
    return {word for word in words if word not in {"the", "and", "with", "from", "官方", "发布"}}


def _versions(text: str) -> set[str]:
    """Extract product-qualified versions, including major-only releases."""
    matches = re.findall(
        r"\b([a-z][a-z0-9_-]{1,24})[- ]v?(\d+(?:\.\d+){0,3}(?:[-+][a-z0-9.-]+)?)\b",
        text.lower(),
    )
    return {f"{prefix}-{version}" for prefix, version in matches}


def _date(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return None


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = sum(a * a for a in left) ** 0.5
    right_norm = sum(b * b for b in right) ** 0.5
    return dot / (left_norm * right_norm) if left_norm and right_norm else 0.0


def _candidate_score(article: ArticleInput, candidate: dict[str, Any]) -> float:
    left = _tokens(article.title)
    right = _tokens(str(candidate.get("title", "")))
    jaccard = len(left & right) / len(left | right) if left | right else 0.0
    entities = {x.lower() for x in article.entities} & {str(x).lower() for x in candidate.get("entities", [])}
    return min(1.0, jaccard * 0.65 + (0.35 if entities else 0.0))


async def choose_event(
    article: ArticleInput,
    candidates: list[dict],
    *,
    embedding: list[float] | None = None,
    embedding_model: str | None = None,
    allow_semantic: bool = True,
) -> str | None:
    """Return an existing event ID or None; the caller supplies candidates from an unlocked query."""
    article_versions = _versions(article.title + " " + article.content[:1000])
    article_time = article.published_at
    ranked: list[tuple[float, dict[str, Any]]] = []
    for candidate in candidates:
        candidate_versions = _versions(str(candidate.get("title", "")))
        if article_versions and candidate_versions and article_versions != candidate_versions:
            continue
        candidate_time = _date(candidate.get("published_at"))
        if article_time and candidate_time and abs((article_time - candidate_time).total_seconds()) > 14 * 86400:
            continue
        score = _candidate_score(article, candidate)
        if score >= 0.35:
            # Cross-language headlines may share only an entity; this permits review, never an automatic same-event verdict.
            ranked.append((score, candidate))
    ranked.sort(key=lambda item: item[0], reverse=True)
    if ranked and ranked[0][0] >= 0.62:
        return str(ranked[0][1]["id"])

    # Compare vectors only when candidates use the same embedding model to avoid cross-space errors.
    try:
        from backend.llm.client import embed_text
    except (ImportError, ModuleNotFoundError):
        embed_text = None
    if candidates and allow_semantic:
        vector = embedding or []
        model = embedding_model or ""
        if not vector and embed_text:
            try:
                vector, model = await embed_text(article.title + "\n" + article.content[:4000])
            except (NotConfigured, BudgetExceeded):
                # Unknown semantic matching must not block free collection; the caller retains the ungrouped state.
                vector = []
                model = ""
            except Exception:
                # Actual API or response failures do not trigger paid fallback or block collection.
                vector = []
                model = ""
        if vector:
            for candidate in candidates:
                candidate_vector = candidate.get("embedding") or []
                if candidate_vector and candidate.get("model") == model and _cosine(vector, candidate_vector) >= 0.86:
                    return str(candidate["id"])

    # Allow the configured LLM to review borderline cases; without configuration, leave them ungrouped rather than fabricate certainty.
    try:
        from backend.llm.client import complete_json
    except (ImportError, ModuleNotFoundError):
        complete_json = None
    if allow_semantic and complete_json and ranked and 0.35 <= ranked[0][0] < 0.62:
        try:
            decision = await complete_json(
                "event_clustering",
                "Determine whether these are the same event using only the supplied material. Do not merge different versions merely because their topics are similar. Return {same_event:boolean,event_id:string|null}.",
                {"article": article.model_dump(mode="json"), "candidates": [item[1] for item in ranked[:5]]},
                {"type": "object", "properties": {"same_event": {"type": "boolean"}, "event_id": {"type": ["string", "null"]}}, "required": ["same_event", "event_id"]},
            )
            event_id = decision.get("event_id") if decision.get("same_event") else None
            if event_id and any(str(item[1].get("id")) == str(event_id) for item in ranked):
                return str(event_id)
        except (NotConfigured, BudgetExceeded):
            # When the optional LLM is unconfigured or over budget, retain the ungrouped state rather than claim a completed semantic judgment.
            pass
        except Exception:
            # Actual API failures also remain unknown, without unauthorized paid fallback.
            pass
    return None
