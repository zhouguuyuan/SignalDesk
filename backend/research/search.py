"""Free search adapter for optional self-hosted SearXNG.

Search results are untrusted candidate links; only text obtained through a subsequent controlled fetch can become research evidence.
"""

from __future__ import annotations

import ipaddress
import json
import socket
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.collectors.http import HttpFetchError, PublicHttpClient
from backend.settings import get_settings


def _configured_endpoint(base_url: str) -> tuple[str, str, bool]:
    """Return the search endpoint, strict host allowlist, and whether the proxy should be bypassed."""
    parts = urlsplit(base_url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("Invalid search service URL")
    host = parts.hostname.rstrip(".").lower()
    private = False
    try:
        address = ipaddress.ip_address(host)
        private = not PublicHttpClient._is_public_ip(address)
    except ValueError:
        if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
            private = True
        else:
            try:
                addresses = {
                    ipaddress.ip_address(item[4][0])
                    for item in socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM)
                }
                private = bool(addresses) and any(not PublicHttpClient._is_public_ip(address) for address in addresses)
            except (OSError, ValueError):
                # PublicHttpClient still performs the final DNS safety check.
                private = False
    path = parts.path.rstrip("/")
    if not path or path == "/search":
        path = "/search"
    elif not path.endswith("/search"):
        path += "/search"
    endpoint = urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))
    return endpoint, host, private


async def free_search(query: str, *, max_results: int = 5, topic: str = "general") -> list[dict]:
    """Query optional self-hosted SearXNG; without configuration, return no candidates rather than an error.

    This function never reads or sends provider API keys. Access a private search service only when
    ``search_base_url`` is explicitly configured, and never route it through a general external proxy.
    """
    query = query.strip()
    if not query:
        raise ValueError("Search terms must not be empty")
    if not 1 <= max_results <= 10:
        raise ValueError("max_results must be between 1 and 10")
    if topic not in {"general", "news", "finance"}:
        raise ValueError("Unsupported search topic")

    settings = get_settings()
    base_url = str(getattr(settings, "search_base_url", "") or "").strip()
    if not base_url:
        return []

    endpoint, host, private = _configured_endpoint(base_url)
    parts = urlsplit(endpoint)
    params = dict(parse_qsl(parts.query, keep_blank_values=True))
    params.update({"q": query[:500], "format": "json", "language": "all", "safesearch": "1"})
    endpoint = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), ""))

    async with PublicHttpClient(
        timeout=15.0,
        max_bytes=2 * 1024 * 1024,
        retries=1,
        proxy=None if private else getattr(settings, "http_proxy", None),
    ) as client:
        response = await client.get(
            endpoint,
            allow_http=True,
            allowed_hosts=[host],
            allow_private_host=private,
            headers={"Accept": "application/json"},
        )
    try:
        payload = json.loads(response.text)
    except json.JSONDecodeError as exc:
        raise HttpFetchError("Cannot parse JSON returned by the search service") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("results", []), list):
        raise HttpFetchError("Invalid search service response format")

    results: list[dict] = []
    for item in payload.get("results", [])[:max_results]:
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            continue
        url = item["url"].strip()
        if not url:
            continue
        results.append(
            {
                "title": str(item.get("title") or ""),
                "url": url,
                "content": str(item.get("content") or item.get("snippet") or ""),
                "published_date": item.get("publishedDate") or item.get("published_date"),
            }
        )
    return results


# Retain the legacy call name as a compatibility entry point to the free optional implementation above.
tavily_search = free_search
