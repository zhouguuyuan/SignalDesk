"""Reuse public-source downloader protocol, per-hop address checks, timeouts, and size limits."""

from __future__ import annotations

from backend.collectors.http import PublicHttpClient
from backend.contracts import NotConfigured
from backend.settings import get_settings

_MAX_BYTES = 2 * 1024 * 1024


def _assert_public_url(url: str) -> None:
    PublicHttpClient.validate_url(url, allow_http=True)


async def fetch_url(
    url: str, *, timeout_seconds: float = 15.0, max_bytes: int = _MAX_BYTES
) -> dict[str, str]:
    """Extract text after a controlled download; never execute instructions, scripts, or tools from a page."""
    if not 1 <= max_bytes <= _MAX_BYTES:
        raise ValueError("Invalid response size limit")
    try:
        import trafilatura
    except ImportError as exc:
        raise NotConfigured("Trafilatura is not installed; cannot extract article text") from exc
    async with PublicHttpClient(
        timeout=timeout_seconds, max_bytes=max_bytes, retries=1, proxy=get_settings().http_proxy
    ) as client:
        response = await client.get(url, allow_http=True)
    content_type = response.headers.get("content-type", "")
    if content_type and not any(kind in content_type.lower() for kind in ("text/", "xml", "html")):
        raise ValueError("Unsupported page content type")
    extracted = trafilatura.extract(response.text, include_comments=False, include_tables=True) or ""
    return {"url": response.url, "title": "", "content": extracted[:max_bytes]}
