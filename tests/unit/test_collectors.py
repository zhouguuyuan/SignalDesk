import socket

import httpx
import pytest

from backend.collectors.adapters import parse_feed
from backend.collectors.http import PublicHttpClient, UnsafeUrl


@pytest.mark.asyncio
async def test_redirect_is_validated_at_each_hop():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "https://example.com/final"})
        return httpx.Response(200, content=b"ok")

    async with PublicHttpClient(transport=httpx.MockTransport(handler), max_redirects=2) as client:
        result = await client.get("https://example.com/start")
    assert result.url == "https://example.com/final"
    assert result.content == b"ok"


def test_private_ip_and_dns_rebinding_are_rejected(monkeypatch):
    with pytest.raises(UnsafeUrl):
        PublicHttpClient.validate_url("https://127.1.2.3/a")
    with pytest.raises(UnsafeUrl):
        PublicHttpClient.validate_url("https://[::1]/a")

    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.2", 443))])
    with pytest.raises(UnsafeUrl):
        PublicHttpClient.validate_url("https://public.example/a")


def test_rss_is_converted_to_contract_articles():
    body = b'''<?xml version="1.0"?><rss><channel><item><title>AI release</title><link>/posts/1</link><description>details</description><guid>x-1</guid></item></channel></rss>'''
    articles = parse_feed(body, "https://example.com/feed.xml")
    assert len(articles) == 1
    assert articles[0].url == "https://example.com/posts/1"
    assert articles[0].external_id == "x-1"
