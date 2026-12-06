import socket

import httpx
import pytest

from backend.collectors.adapters import parse_feed
from backend.collectors import service as collector_service
from backend.collectors.http import HttpFetchError, PublicHttpClient, UnsafeUrl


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


@pytest.fixture
def hn_api(monkeypatch):
    responses = {}
    requested_paths = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        requested_paths.append(path)
        if path in responses:
            return responses[path]
        assert path.startswith("/v0/item/")
        item_id = int(path.rsplit("/", 1)[1].removesuffix(".json"))
        return httpx.Response(200, json={
            "id": item_id,
            "type": "story",
            "title": f"Story {item_id}",
            "url": f"https://example.com/{item_id}",
        })

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        collector_service, "PublicHttpClient",
        lambda **kwargs: PublicHttpClient(transport=transport, **kwargs),
    )
    return responses, requested_paths


def _assert_hn_collection(result, requested_paths, expected_ids):
    assert requested_paths == ["/v0/newstories.json"] + [
        f"/v0/item/{item_id}.json" for item_id in expected_ids
    ]
    assert [article.external_id for article in result.articles] == [str(item_id) for item_id in expected_ids]
    assert result.cursor == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["hackernews", "hn"])
@pytest.mark.parametrize("initial_cursor", [{}, {"offset": 1000, "total": 5}, {"offset": "obsolete"}])
@pytest.mark.parametrize("reuse_initial_cursor", [False, True], ids=["saved-cursor", "stale-cursor"])
@pytest.mark.parametrize("rounds", [
    [([105, 104, 103, 102, 101], [105, 104]),
     ([106, 105, 104, 103, 102], [106, 105]),
     ([107, 106, 105, 104, 103], [107, 106])],
    [([105, 104, 103], [105, 104]), ([105, 104, 103], [105, 104])],
    [([], []), ([106, 105, 104], [106, 105])],
])
async def test_hackernews_tracks_head_across_rounds(hn_api, kind, initial_cursor, reuse_initial_cursor, rounds):
    responses, requested_paths = hn_api
    cursor = dict(initial_cursor)
    for ids, expected_ids in rounds:
        responses["/v0/newstories.json"] = httpx.Response(200, json=ids)
        requested_paths.clear()
        original_cursor = dict(cursor)
        result = await collector_service.collect_source(kind, "", {"limit": 2}, cursor)
        _assert_hn_collection(result, requested_paths, expected_ids)
        assert cursor == original_cursor
        # A concurrent cursor update may leave the legacy cursor in place.
        cursor = dict(initial_cursor) if reuse_initial_cursor else result.cursor


@pytest.mark.asyncio
@pytest.mark.parametrize("options, expected_count", [({}, 20), ({"limit": 3}, 3), ({"limit": 75}, 50)])
async def test_hackernews_preserves_request_limit(hn_api, options, expected_count):
    responses, requested_paths = hn_api
    responses["/v0/newstories.json"] = httpx.Response(200, json=list(range(100, 160)))
    result = await collector_service.collect_source("hn", "", options, {})
    _assert_hn_collection(result, requested_paths, list(range(100, 100 + expected_count)))


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["item_http", "invalid_list", "invalid_json"])
async def test_hackernews_failure_does_not_return_success_cursor(hn_api, failure):
    responses, requested_paths = hn_api
    responses["/v0/newstories.json"] = httpx.Response(200, json=[105, 104])
    expected_paths = ["/v0/newstories.json"]
    if failure == "item_http":
        responses["/v0/item/104.json"] = httpx.Response(503)
        expected_paths += ["/v0/item/105.json", "/v0/item/104.json"]
    elif failure == "invalid_list":
        responses["/v0/newstories.json"] = httpx.Response(200, json={"error": "not a list"})
    else:
        responses["/v0/newstories.json"] = httpx.Response(200, content=b"not JSON")
    cursor = {"offset": 1000, "total": 5}
    with pytest.raises(HttpFetchError):
        await collector_service.collect_source("hackernews", "", {"limit": 2, "retries": 0}, cursor)
    assert requested_paths == expected_paths
    assert cursor == {"offset": 1000, "total": 5}
