"""Shared tag classification and team interest preferences."""

from .service import (
    classify,
    evaluate_interest,
    event_interest_query,
    event_summaries,
    load_tags,
    seed_tags,
    set_event_tags,
)

__all__ = [
    "classify",
    "evaluate_interest",
    "event_interest_query",
    "event_summaries",
    "load_tags",
    "seed_tags",
    "set_event_tags",
]
