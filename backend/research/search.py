"""基于可选自托管 SearXNG 的免费搜索适配器。

搜索结果是不可信的候选链接；只有后续受控抓取到的正文才能成为研究证据。
"""

from __future__ import annotations

import ipaddress
import json
import socket
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from backend.collectors.http import HttpFetchError, PublicHttpClient
from backend.settings import get_settings


def _configured_endpoint(base_url: str) -> tuple[str, str, bool]:
    """返回搜索地址、严格主机白名单和是否应绕过代理。"""
    parts = urlsplit(base_url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("搜索服务地址无效")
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
                # 最终 DNS 安全校验仍由 PublicHttpClient 执行。
                private = False
    path = parts.path.rstrip("/")
    if not path or path == "/search":
        path = "/search"
    elif not path.endswith("/search"):
        path += "/search"
    endpoint = urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))
    return endpoint, host, private


async def free_search(query: str, *, max_results: int = 5, topic: str = "general") -> list[dict]:
    """查询可选的自托管 SearXNG；未配置时返回空候选而非失败。

    该函数不读取或发送任何供应商 API key。私有搜索服务只有在明确配置
    ``search_base_url`` 时才允许访问，并且不会通过通用外部代理访问。
    """
    query = query.strip()
    if not query:
        raise ValueError("搜索词不能为空")
    if not 1 <= max_results <= 10:
        raise ValueError("max_results 必须在 1 到 10 之间")
    if topic not in {"general", "news", "finance"}:
        raise ValueError("不支持的搜索主题")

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
        raise HttpFetchError("搜索服务返回的 JSON 无法解析") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("results", []), list):
        raise HttpFetchError("搜索服务响应格式错误")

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


# 保留旧调用名的兼容入口，但只指向上面的免费可选实现。
tavily_search = free_search
