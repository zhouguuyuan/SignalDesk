# Deliberate multilingual input coverage; product copy and test descriptions are English.
from datetime import datetime, timezone

import pytest

from backend.contracts import ArticleInput
from backend.events.cluster import choose_event
from backend.events.service import _embedding_for, _material_content_change


@pytest.mark.asyncio
async def test_same_product_event_clusters_by_entities_and_title():
    article = ArticleInput(title="OpenAI releases GPT-4.2", url="https://example.com/a", entities=["OpenAI"])
    candidates = [{"id": "event-1", "title": "OpenAI GPT-4.2 release", "entities": ["OpenAI"], "published_at": datetime.now(timezone.utc)}]
    assert await choose_event(article, candidates) == "event-1"


@pytest.mark.asyncio
async def test_different_product_versions_are_not_merged():
    article = ArticleInput(title="OpenAI announces GPT-5", url="https://example.com/a", entities=["OpenAI"])
    candidates = [{"id": "event-1", "title": "OpenAI announces GPT-4.2", "entities": ["OpenAI"], "published_at": datetime.now(timezone.utc)}]
    assert await choose_event(article, candidates) is None


@pytest.mark.asyncio
async def test_embedding_is_called_and_returned_for_configured_clustering(monkeypatch):
    calls = []

    async def fake_embed(text):
        calls.append(text)
        return [0.25, 0.75], "embedding-v1"

    import backend.llm.client
    monkeypatch.setattr(backend.llm.client, "embed_text", fake_embed)
    vector, model = await _embedding_for(ArticleInput(title="中文标题", url="https://example.com/a"))
    assert vector == [0.25, 0.75]
    assert model == "embedding-v1"
    assert calls


@pytest.mark.asyncio
async def test_bilingual_entity_candidate_can_use_gateway_without_embeddings(monkeypatch):
    from backend.llm import client
    from backend.contracts import NotConfigured
    calls = []
    async def no_embedding(text):
        raise NotConfigured("The local gateway has no embedding endpoint")
    async def semantic(task, system, payload, schema=None):
        calls.append(payload)
        return {"same_event": True, "event_id": "bilingual"}
    monkeypatch.setattr(client, "embed_text", no_embedding)
    monkeypatch.setattr(client, "complete_json", semantic)
    article = ArticleInput(title="北极星正式开放使用", url="https://example.com/zh", entities=["acme"])
    candidates = [{"id": "bilingual", "title": "Polaris is now available", "entities": ["acme"]}]
    assert await choose_event(article, candidates) == "bilingual"
    assert len(calls) == 1


def test_interaction_churn_does_not_count_as_material_revision():
    assert not _material_content_change(
        "Same title",
        "正文内容。Likes 10",
        "Same title",
        "正文内容。Likes 11",
    )
    assert _material_content_change("Same title", "正文内容", "Same title", "新增重大段落")
