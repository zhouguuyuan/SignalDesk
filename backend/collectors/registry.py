"""Typed registry for the built-in public-source adapters."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Awaitable, Callable

from backend.contracts import CollectionResult

from .adapters import (
    collect_changedetection,
    collect_github,
    collect_hackernews,
    collect_huggingface,
    collect_newsnow,
    collect_page,
    collect_reddit,
    collect_rss,
    collect_sitemap,
    collect_x,
)

AdapterHandler = Callable[[object, str, dict, dict], Awaitable[CollectionResult]]


@dataclass(frozen=True)
class AdapterSpec:
    """Public capabilities and implementation for one source adapter."""

    kind: str
    aliases: tuple[str, ...]
    name: str
    supports_query: bool
    can_create: bool
    handler: AdapterHandler


_ADAPTERS: tuple[AdapterSpec, ...] = (
    AdapterSpec("rss", ("atom",), "RSS / Atom", True, True, collect_rss),
    AdapterSpec("sitemap", (), "Sitemap", False, True, collect_sitemap),
    AdapterSpec("page", (), "Web page", False, True, collect_page),
    AdapterSpec("hackernews", ("hn",), "Hacker News API", False, False, collect_hackernews),
    AdapterSpec("github", (), "GitHub API", False, False, collect_github),
    AdapterSpec("huggingface", ("hf",), "Hugging Face API", False, False, collect_huggingface),
    AdapterSpec("newsnow", (), "NewsNow API", False, False, collect_newsnow),
    AdapterSpec("reddit", (), "Reddit API", False, False, collect_reddit),
    AdapterSpec("x", (), "X API", True, False, collect_x),
    AdapterSpec("changedetection", (), "changedetection.io API", False, False, collect_changedetection),
)

_BY_ALIAS = {
    alias: spec
    for spec in _ADAPTERS
    for alias in (spec.kind, *spec.aliases)
}


def list_adapters() -> tuple[AdapterSpec, ...]:
    return _ADAPTERS


def get_adapter(kind: str) -> AdapterSpec:
    """Resolve a case-insensitive adapter alias to its canonical specification."""
    key = str(kind or "").strip().casefold()
    try:
        return _BY_ALIAS[key]
    except KeyError:
        raise ValueError(f"Unsupported collector type: {kind}") from None
