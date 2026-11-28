"""采集统一入口。"""
from __future__ import annotations

import asyncio
import time
from urllib.parse import urlsplit

from backend.contracts import CollectionResult
from backend.settings import get_settings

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
from .http import PublicHttpClient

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
    """采集一批内容；失败抛出异常，绝不把失败伪装为空列表。"""
    settings = get_settings()
    effective = dict(options or {})
    secret_map = {
        "github": settings.github_token,
        "reddit": settings.reddit_access_token,
        "x": settings.x_bearer_token,
        "changedetection": effective.get("token", ""),
    }
    if kind in secret_map and secret_map[kind] and "token" not in effective:
        effective["token"] = secret_map[kind]
    host = (urlsplit(url).hostname or kind).lower()
    await _wait_for_rate_limit(host, float(effective.get("rate_limit_seconds", 0)))
    handlers = {
        "rss": collect_rss,
        "atom": collect_rss,
        "sitemap": collect_sitemap,
        "page": collect_page,
        "hackernews": collect_hackernews,
        "hn": collect_hackernews,
        "github": collect_github,
        "huggingface": collect_huggingface,
        "hf": collect_huggingface,
        "newsnow": collect_newsnow,
        "reddit": collect_reddit,
        "x": collect_x,
        "changedetection": collect_changedetection,
    }
    handler = handlers.get(kind.lower())
    if handler is None:
        raise ValueError(f"不支持的采集类型: {kind}")
    async with PublicHttpClient(
        timeout=float(effective.get("timeout_seconds", 15)),
        max_bytes=int(effective.get("max_bytes", 4 * 1024 * 1024)),
        max_redirects=int(effective.get("max_redirects", 3)),
        retries=int(effective.get("retries", 2)),
        proxy=settings.http_proxy,
    ) as client:
        return await handler(client, url, effective, cursor or {})
