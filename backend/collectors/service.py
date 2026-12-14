"""Unified collection entry point."""
from __future__ import annotations

import asyncio
import time
from urllib.parse import urlsplit

from backend.contracts import CollectionResult
from backend.settings import get_settings

from .http import PublicHttpClient
from .registry import get_adapter

_last_request: dict[str, float] = {}
_rate_lock = asyncio.Lock()


async def _wait_for_rate_limit(host: str, seconds: float) -> None:
    if seconds <= 0:
        return
    async with _rate_lock:
        now = time.monotonic()
        delay = seconds - (now - _last_request.get(host, 0.0))
        if delay > 0:
            await asyncio.sleep(delay)
        _last_request[host] = time.monotonic()


async def collect_source(kind: str, url: str, options: dict, cursor: dict) -> CollectionResult:
    """Collect one batch; raise on failure rather than presenting a failed request as an empty list."""
    settings = get_settings()
    adapter = get_adapter(kind)
    canonical_kind = adapter.kind
    effective = dict(options or {})
    secret_map = {
        "github": settings.github_token,
        "reddit": settings.reddit_access_token,
        "x": settings.x_bearer_token,
        "changedetection": effective.get("token", ""),
    }
    if canonical_kind in secret_map and secret_map[canonical_kind] and "token" not in effective:
        effective["token"] = secret_map[canonical_kind]
    host = (urlsplit(url).hostname or canonical_kind).lower()
    await _wait_for_rate_limit(host, float(effective.get("rate_limit_seconds", 0)))
    async with PublicHttpClient(
        timeout=float(effective.get("timeout_seconds", 15)),
        max_bytes=int(effective.get("max_bytes", 4 * 1024 * 1024)),
        max_redirects=int(effective.get("max_redirects", 3)),
        retries=int(effective.get("retries", 2)),
        proxy=settings.http_proxy,
    ) as client:
        return await adapter.handler(client, url, effective, cursor or {})
