# Deliberate multilingual input coverage; product copy and test descriptions are English.
"""Real collection-to-selection-to-API-to-notification chain in isolated PostgreSQL; the outbound transport is a local test double."""
import asyncio
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import select, func

from backend.api.auth import current_user
from backend.api.main import app
from backend.contracts import ArticleInput, CollectionResult
from backend.db import db_session
from backend.events import service
from backend.jobs import queue
from backend.models import Article, Event, EventArticle, EventSnapshot, Job, Source, User
from backend.scoring.reassess import reassess_selection
from backend.scoring.selection import assess_selection
from backend.worker import run_one


def test_collector_to_selected_api_and_actual_notify_execution(postgres, monkeypatch):
    with db_session() as session:
        session.add(Source(id="fixture", name="fixture", kind="rss", url="https://example.test/rss", official=True))

    async def collect(*args):
        return CollectionResult(articles=[
            ArticleInput(url="https://example.test/model", title="OpenAI introduces GPT-7",
                         content="A new reasoning model is available. Synthetic test material, not news."),
            ArticleInput(url="https://example.test/noise", title="微信鸿蒙版 App 获 8.0.24.37 邀测升级"),
            ArticleInput(url="https://example.test/guide", title="GPT-7 使用教程"),
        ], cursor={"fixture": "advanced"})

    calls = []

    async def embedding(article):
        assert article.title == "OpenAI introduces GPT-7"
        return None, None, "embedding_not_configured"

    async def no_cluster(*args, **kwargs):
        return None

    async def transport(event, urls, revision):
        calls.append((event["id"], urls, revision))
        return {"id": "fixture-only-receipt"}

    monkeypatch.setattr(service, "collect_source", collect)
    monkeypatch.setattr(service, "_embedding_for_status", embedding)
    monkeypatch.setattr(service, "choose_event", no_cluster)
    monkeypatch.setattr("backend.notifications.ntfy.notify", transport)
    monkeypatch.setenv("SIGNALDESK_NOTIFICATION_CHANNEL", "ntfy")
    from backend.settings import get_settings
    get_settings.cache_clear()
    result = asyncio.run(service.collect_and_ingest("fixture"))
    # The tutorial has no learnable topic and is outside the stable exploration bucket; interest admission does not save it either.
    assert result["created"] == 1 and result["filtered"] == 2
    assert len(result["notifications"]) == 1
    with db_session() as session:
        assert session.scalar(select(func.count()).select_from(Article)) == 1
        assert session.get(Source, "fixture").cursor == {"fixture": "advanced"}
        model = session.scalar(select(Event).where(Event.title == "OpenAI introduces GPT-7"))
        assert model.selection["eligible"] and model.score_coverage == .45
        assert model.factors["virality"] is None
        assert session.scalar(select(func.count()).select_from(Job).where(Job.kind == "research")) == 0
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id="fixture", role="admin")
    try:
        client = TestClient(app)
        selected = client.get("/api/events").json()
        assert selected["total"] == 1
        assert selected["items"][0]["title"] == "OpenAI introduces GPT-7"
        assert client.get("/api/events?include_all=true").json()["total"] == 1
    finally:
        app.dependency_overrides.pop(current_user, None)
    asyncio.run(run_one(queue.claim("fixture-worker")))
    assert len(calls) == 1
    # Exact duplicate collection neither resends notifications nor reruns embeddings.
    async def forbidden(*args, **kwargs):
        raise AssertionError("Duplicate articles must not call external semantic services")
    monkeypatch.setattr(service, "_embedding_for_status", forbidden)
    again = asyncio.run(service.collect_and_ingest("fixture"))
    assert again["notifications"] == [] and again["deduplicated"] == 1


def test_historical_reassessment_preserves_work_and_pagination(postgres):
    from backend.events.tagging import backfill_tags
    with db_session() as session:
        member = User(username="fixture", password_hash="not-a-real-hash")
        session.add(member)
        session.flush()
        noise = Event(title="微信鸿蒙版 App 获 8.0.24.37 邀测升级", score=100,
                      score_coverage=.1, factors={"timeliness": 100}, status="candidate")
        protected = Event(title="Existing manually produced content must not be overwritten by policy", owner_id=member.id, status="producing", revision=4)
        models = [Event(title=f"Acme releases a new foundation model {i}") for i in range(3)]
        session.add_all([noise, protected, *models])
        session.flush()
        noise_id, protected_id = noise.id, protected.id
        before = (noise.updated_at, noise.score, noise.factors, protected.revision)
    preview = reassess_selection(dry_run=True, batch_size=2)
    assert preview["scanned"] == 5 and preview["changed"] == 0
    result = reassess_selection(batch_size=2, limit=2)
    assert result["changed"] == 2
    result2 = reassess_selection(batch_size=2)
    assert result2["changed"] == 3
    assert reassess_selection()["changed"] == 0
    with db_session() as session:
        noise, protected = session.get(Event, noise_id), session.get(Event, protected_id)
        assert (noise.updated_at, noise.score, noise.factors, protected.revision) == before
        assert not noise.selection["eligible"]
        assert protected.status == "producing" and protected.owner_id
        assert session.scalar(select(func.count()).select_from(Job)) == 0
        assert session.scalar(select(func.count()).select_from(EventSnapshot)) == 0
    # Follow the upgrade guide: reassess historical topics, add tags, then enable interest filtering.
    backfill_tags(batch_size=2)
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id="fixture", role="admin")
    try:
        client = TestClient(app)
        pages = [client.get(f"/api/events?page={page}&limit=2").json() for page in (1, 2)]
        assert all(page["total"] == 4 for page in pages)
        ids = [item["id"] for page in pages for item in page["items"]]
        assert len(set(ids)) == 4 and noise_id not in ids and protected_id in ids
        assert client.get("/api/events?include_all=true").json()["total"] == 5
        assert client.get("/api/events?q=微信").json()["total"] == 0
        assert client.get("/api/events?q=微信&include_all=true").json()["total"] == 1
        assert client.get(f"/api/events/{noise_id}").status_code == 200
    finally:
        app.dependency_overrides.pop(current_user, None)


def test_policy_only_score_increase_does_not_backfill_historical_notifications(postgres, monkeypatch):
    item = ArticleInput(url="https://example.test/existing", title="OpenAI introduces GPT-7", content="Existing model release.")
    with db_session() as session:
        session.add(Source(id="existing", name="existing", kind="rss", url="https://example.test/rss", official=True))
        event = Event(title=item.title, summary=item.content, score=42, status="candidate",
                      credibility="official", selection=assess_selection(item.title, item.content))
        session.add(event)
        session.flush()
        article = Article(source_id="existing", url=item.url, title=item.title, content=item.content,
                          content_hash=service._hash_content(item))
        session.add(article)
        session.flush()
        session.add(EventArticle(event_id=event.id, article_id=article.id))
    async def collect(*args):
        return CollectionResult(articles=[item], cursor={})
    async def forbidden(*args, **kwargs):
        raise AssertionError("Historical duplicate articles must not call external services")
    monkeypatch.setattr(service, "collect_source", collect)
    monkeypatch.setattr(service, "_embedding_for_status", forbidden)
    result = asyncio.run(service.collect_and_ingest("existing"))
    assert result["notifications"] == []
    with db_session() as session:
        assert session.scalar(select(Event)).score > 90
        assert session.scalar(select(func.count()).select_from(Job)) == 0


def test_old_queued_notification_is_rejected_before_transport(postgres, monkeypatch):
    with db_session() as session:
        event = Event(title="微信鸿蒙版 App 获 8.0.24.37 邀测升级", score=100, score_coverage=1,
                      credibility="official", selection=assess_selection("OpenAI introduces GPT-7"))
        session.add(event)
        session.flush()
        job = queue.enqueue(session, "notify", {"revision": 1}, f"notify:{event.id}:1", event.id)
        job_id = job.id
    async def forbidden(*args, **kwargs):
        raise AssertionError("Stale low-quality jobs must not trigger external notifications")
    monkeypatch.setattr("backend.notifications.ntfy.notify", forbidden)
    asyncio.run(run_one(queue.claim("fixture-worker")))
    with db_session() as session:
        job = session.get(Job, job_id)
        assert job.status == "failed" and "AI-topic" in job.error
        assert job.attempts == 1
