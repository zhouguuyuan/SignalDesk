"""Deterministic research connection tests; explicit fixtures only, no real search or paid models."""

from types import SimpleNamespace

import httpx
import pytest
from backend.collectors.http import HttpFetchError, PublicHttpClient
from backend.research import workflows


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(workflows, "_require_model", lambda task: (SimpleNamespace(), {}))
    monkeypatch.setattr(workflows, "_require_billing", lambda settings: None)


async def test_search_fetch_and_template_are_consumed(configured, monkeypatch):
    queries = []

    async def search(query, **kwargs):
        queries.append(query)
        return [
            {
                "url": "https://example.org/new",
                "title": "Fixture source",
                "content": "A search snippet must not become a fact: 999",
            },
            {"url": "http://127.0.0.1/private", "title": "Inaccessible"},
        ]

    async def fetch(url):
        if "127.0.0.1" in url:
            raise ValueError("Private networks are forbidden")
        return {"url": url, "content": "The fixture body number is 42."}

    async def model(task, system, data, **kwargs):
        assert task == "research" and data["event_type"] == "product_release"
        assert data["template"] == list(workflows.RESEARCH_TEMPLATES["product_release"])
        assert "999" not in str(data["sources"])
        assert all("127.0.0.1" not in source["url"] for source in data["sources"])
        source = next(source for source in data["sources"] if source["url"] == "https://example.org/new")
        return {
            "summary": "Fixture research",
            "confirmed_facts": [
                {
                    "id": "f1",
                    "text": "The fixture number is 42",
                    "status": "confirmed",
                    "source_ids": [source["id"]],
                    "quotes": {source["id"]: "number is 42"},
                }
            ],
            "technical_analysis": {"_research_scope": "Must not overwrite server records"},
        }

    monkeypatch.setattr(workflows, "tavily_search", search)
    monkeypatch.setattr(workflows, "fetch_url", fetch)
    monkeypatch.setattr(workflows, "complete_json", model)
    report = await workflows.build_report(
        "fixture",
        "Fixture product release",
        [
            {
                "id": "original",
                "url": "https://example.org/original",
                "title": "Test fixture",
                "content": "Original fixture body",
            }
        ],
    )
    assert len(queries) == 2 and len(report.sources) == 2
    assert report.confirmed_facts[0].quotes
    assert report.technical_analysis["_research_scope"]["failed_fetches"] == 0
    assert report.technical_analysis["_research_scope"]["rejected_candidates"] == 1
    assert report.technical_analysis["_research_scope"]["fetched_pages"] == 2


async def test_all_failed_searches_do_not_become_success(configured, monkeypatch):
    async def unavailable(*args, **kwargs):
        raise httpx.ConnectError("Fixture: search unavailable")

    monkeypatch.setattr(workflows, "tavily_search", unavailable)
    with pytest.raises(ValueError, match="No traceable source text"):
        await workflows.build_report("fixture", "Test fixture", [])


async def test_download_stops_when_stream_exceeds_limit():
    yielded = []

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for index in range(10):
                yielded.append(index)
                yield b"0123456789"

    async def handler(request):
        return httpx.Response(200, stream=Stream())

    async with PublicHttpClient(max_bytes=15, retries=0, transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(HttpFetchError, match="size limit"):
            await client.get("https://example.org/fixture")
    assert yielded == [0, 1]


async def test_search_uses_explicit_proxy(monkeypatch):
    from backend.research import search

    captured = {}

    class Client:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get(self, url, **kwargs):
            return SimpleNamespace(text='{"results": []}', url=url)

    monkeypatch.setattr(
        search,
        "get_settings",
        lambda: SimpleNamespace(search_base_url="https://search.example/search", http_proxy="http://127.0.0.1:7890"),
    )
    monkeypatch.setattr(search, "PublicHttpClient", Client)
    assert await search.free_search("Test fixture") == []
    assert captured["proxy"] == "http://127.0.0.1:7890"
