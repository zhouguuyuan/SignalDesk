"""Real ingestion for a custom topic; network, models, and notifications use local test doubles."""
import asyncio
from types import SimpleNamespace

import yaml

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.api.auth import current_user
from backend.api import main
from backend.contracts import ArticleInput, CollectionResult
from backend.db import db_session
from backend.events import service
from backend.models import Event, EventTag, Source, Tag
from backend.pipeline.config import PipelineConfig, TopicConfig
from backend.pipeline.catalog import load_topic_presets
from backend.pipeline import topics


def test_keyword_topic_preset_source_scope_filters_and_lists(postgres, monkeypatch):
    preset = next(item["topic"] for item in load_topic_presets() if item["id"] == "climate-keywords")
    config = PipelineConfig(topic=TopicConfig.model_validate({
        **preset, "include": ["climate"], "exclude": ["sports"], "source_ids": ["climate-page"],
    }))
    monkeypatch.setattr(topics, "get_pipeline_config", lambda: config)
    monkeypatch.setattr(service, "get_pipeline_config", lambda: config)
    # main.py may import the config accessor directly; keep API and ingestion on one profile.
    monkeypatch.setattr(main, "get_pipeline_config", lambda: config, raising=False)
    with db_session() as session:
        session.add_all([
            Source(id="climate-page", name="climate", kind="page", url="https://example.test/climate"),
            Source(id="other-source", name="other", kind="rss", url="https://example.test/other"),
        ])

    calls = []

    async def collect(kind, url, options, cursor):
        calls.append(dict(options))
        return CollectionResult(articles=[
            ArticleInput(
                url="https://example.test/climate-story",
                title="Climate policy update",
                content="New climate targets were announced.",
            ),
            ArticleInput(
                url="https://example.test/climate-sports",
                title="Climate sports update",
                content="A sports event mentions climate.",
            ),
            ArticleInput(
                url="https://example.test/market-story",
                title="Market update",
                content="A general economy report.",
            ),
        ], cursor={})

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

    result = asyncio.run(service.collect_and_ingest("climate-page"))
    assert result["status"] == "ok" and result["created"] == 1
    assert result["filtered"] == 2
    assert result["notifications"] == []
    # page is a non-query adapter: it collects normally and is filtered per article.
    assert "query" not in calls[0]
    with db_session() as session:
        event = session.scalar(select(Event).where(Event.title == "Climate policy update"))
        assert event.selection["topic_id"] == "climate"
        assert event.selection["recommended"] is True
        assert event.selection["importance"] is None
        assert event.selection["selection_strategy"] == "keywords"
        assert event.selection["categories"] == ["topic_match"]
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


def test_seed_sources_preserves_existing_enabled_and_interval(postgres, monkeypatch, tmp_path):
    with db_session() as session:
        session.add(Source(
            id="seed-preserve", name="old", kind="rss", url="https://example.test/old",
            enabled=False, interval_seconds=123,
        ))
    seed = {"sources": [{
        "id": "seed-preserve", "name": "updated", "kind": "rss",
        "url": "https://example.test/new", "enabled": True, "interval_seconds": 9000,
    }, {
        "id": "team-feed", "name": "Team feed", "kind": "rss",
        "url": "https://example.org/feed.xml", "region": "overseas", "official": False,
        "enabled": False, "interval_seconds": 900, "options": {"limit": 20},
    }]}
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "sources.yaml").write_text(yaml.safe_dump(seed), encoding="utf-8")
    monkeypatch.setattr(service, "ROOT", tmp_path)

    service.seed_sources()

    with db_session() as session:
        source = session.get(Source, "seed-preserve")
        assert source.name == "updated"
        assert source.url == "https://example.test/new"
        assert source.enabled is False
        assert source.interval_seconds == 123
        added = session.get(Source, "team-feed")
        assert added.name == "Team feed" and added.kind == "rss"
        assert added.url == "https://example.org/feed.xml"
        assert added.enabled is False and added.interval_seconds == 900
        assert added.options == {"limit": 20}
