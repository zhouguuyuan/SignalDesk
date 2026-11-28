"""确定性研究连接测试；全部使用显式夹具，不调用真实搜索或收费模型。"""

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
                "title": "固定测试来源",
                "content": "搜索摘要不能升级为事实：999",
            },
            {"url": "http://127.0.0.1/private", "title": "不可访问"},
        ]

    async def fetch(url):
        if "127.0.0.1" in url:
            raise ValueError("禁止内网")
        return {"url": url, "content": "固定测试正文数字为 42。"}

    async def model(task, system, data, **kwargs):
        assert task == "research" and data["event_type"] == "product_release"
        assert data["template"] == list(workflows.RESEARCH_TEMPLATES["product_release"])
        assert "999" not in str(data["sources"])
        assert all("127.0.0.1" not in source["url"] for source in data["sources"])
        source = next(source for source in data["sources"] if source["url"] == "https://example.org/new")
        return {
            "summary": "固定测试研究",
            "confirmed_facts": [
                {
                    "id": "f1",
                    "text": "固定测试数字为 42",
                    "status": "confirmed",
                    "source_ids": [source["id"]],
                    "quotes": {source["id"]: "数字为 42"},
                }
            ],
            "technical_analysis": {"_research_scope": "不能覆盖服务器记录"},
        }

    monkeypatch.setattr(workflows, "tavily_search", search)
    monkeypatch.setattr(workflows, "fetch_url", fetch)
    monkeypatch.setattr(workflows, "complete_json", model)
    report = await workflows.build_report(
        "fixture",
        "固定测试产品发布",
        [
            {
                "id": "original",
                "url": "https://example.org/original",
                "title": "固定测试",
                "content": "原始测试正文",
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
        raise httpx.ConnectError("固定测试：搜索不可用")

    monkeypatch.setattr(workflows, "tavily_search", unavailable)
    with pytest.raises(ValueError, match="没有可追溯正文"):
        await workflows.build_report("fixture", "固定测试", [])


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
        with pytest.raises(HttpFetchError, match="大小限制"):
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
    assert await search.free_search("固定测试") == []
    assert captured["proxy"] == "http://127.0.0.1:7890"
