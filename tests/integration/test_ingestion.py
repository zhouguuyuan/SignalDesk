# Deliberate multilingual input coverage; product copy and test descriptions are English.
import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy import select

from backend.contracts import ArticleInput, CollectionResult
from backend.db import db_session
from backend.events import service
from backend.models import Article, Event, EventSnapshot, Source


@pytest.mark.asyncio
async def test_ingestion_persists_real_interaction_observations(postgres, monkeypatch):
    with db_session() as session:
        session.add(
            Source(
                id="sample",
                name="sample",
                kind="rss",
                url="https://example.test/feed",
                options={"virality_calibration": {"low": 0, "high": 4}},
            )
        )

    counts = iter((1.0, 2.0, 4.0))

    async def fake_collect(*args, **kwargs):
        return CollectionResult(
            articles=[
                ArticleInput(
                    url="https://example.test/story",
                    title="AI 推理模型研究取得重大突破",
                    content="论文提供可复现基准评测。固定互动夹具。",
                    metrics={"likes": next(counts)},
                )
            ],
            cursor={},
        )

    async def no_external_model(*args, **kwargs):
        return None, None, "embedding_not_configured"

    monkeypatch.setattr(service, "collect_source", fake_collect)
    monkeypatch.setattr(service, "_embedding_for_status", no_external_model)
    for hour in (0, 1, 3):
        observed_at = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(hours=hour)
        monkeypatch.setattr(service, "now", lambda: observed_at)
        result = await service.collect_and_ingest("sample")
        assert result["status"] == "ok"
        if hour < 3:
            with db_session() as session:
                assert session.scalar(select(Event)).factors["momentum"] is None

    with db_session() as session:
        article = session.scalar(select(Article).where(Article.url == "https://example.test/story"))
        event = session.scalar(select(Event))
        snapshots = session.scalars(
            select(EventSnapshot).where(EventSnapshot.event_id == event.id).order_by(EventSnapshot.created_at)
        ).all()
        assert len(article.metrics["_interaction_samples"]) == 3
        assert [sample["value"] for sample in article.metrics["_interaction_samples"]] == [1.0, 2.0, 4.0]
        assert len(snapshots) == 3
        assert all(snapshot.factors["interaction_count"] in (1.0, 2.0, 4.0) for snapshot in snapshots)
        assert event.factors["momentum"] == 50
        assert event.factors["virality"] == 100
