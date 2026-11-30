"""自定义主题的真实入库路径；网络、模型和通知均为本地替身。"""
import asyncio
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.api.auth import current_user
from backend.api import main
from backend.contracts import ArticleInput, CollectionResult
from backend.db import db_session
from backend.events import service
from backend.models import Event, EventTag, Source, Tag
from backend.pipeline.config import PipelineConfig, TopicConfig
from backend.pipeline import topics


def test_generic_topic_ingests_classifies_and_skips_unlisted_source(postgres, monkeypatch):
    config = PipelineConfig(topic=TopicConfig(
        id="climate", name="气候变化", include=["climate"], tags=["climate"],
        query="climate change", source_ids=["climate-source"], minimum_importance=80,
    ))
    monkeypatch.setattr(topics, "get_pipeline_config", lambda: config)
    monkeypatch.setattr(service, "get_pipeline_config", lambda: config)
    # main.py may import the config accessor directly; keep API and ingestion on one profile.
    monkeypatch.setattr(main, "get_pipeline_config", lambda: config, raising=False)
    with db_session() as session:
        session.add_all([
            Source(id="climate-source", name="climate", kind="rss", url="https://example.test/climate"),
            Source(id="other-source", name="other", kind="rss", url="https://example.test/other"),
        ])

    calls = []

    async def collect(kind, url, options, cursor):
        calls.append(dict(options))
        return CollectionResult(articles=[ArticleInput(
            url="https://example.test/climate-story",
            title="Climate policy update",
            content="New climate targets were announced.",
        )], cursor={})

    async def embedding(*args, **kwargs):
        return None, None, "embedding_not_configured"

    async def cluster(*args, **kwargs):
        return None

    monkeypatch.setattr(service, "collect_source", collect)
    monkeypatch.setattr(service, "_embedding_for_status", embedding)
    monkeypatch.setattr(service, "choose_event", cluster)

    skipped = asyncio.run(service.collect_and_ingest("other-source"))
    assert skipped["status"] == "filtered"
    assert skipped["skipped"] and skipped["reason"] == "source_not_in_active_topic"
    assert calls == []

    result = asyncio.run(service.collect_and_ingest("climate-source"))
    assert result["status"] == "ok" and result["created"] == 1
    assert calls[0]["query"] == "climate change"
    with db_session() as session:
        event = session.scalar(select(Event).where(Event.title == "Climate policy update"))
        assert event.selection["topic_id"] == "climate"
        assert event.selection["recommended"] is True
        assert event.selection["importance"] is None
        assert event.selection["ai_relevant"] is False
        assert event.score is not None
        assert session.scalar(select(EventTag).where(EventTag.event_id == event.id)) is not None
        tag = session.scalar(select(Tag).where(Tag.slug == "topic-climate"))
        assert tag is not None
        assert event.selection["topic_id"] == "climate"

    main.app.dependency_overrides[current_user] = lambda: SimpleNamespace(id="topic-fixture", role="admin")
    try:
        response = TestClient(main.app).get("/api/events")
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["total"] == 1
        assert payload["items"][0]["title"] == "Climate policy update"
        assert payload["items"][0]["selection"]["topic_id"] == "climate"
    finally:
        main.app.dependency_overrides.pop(current_user, None)
