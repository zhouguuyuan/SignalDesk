"""Shared-tag feedback loop: isolated PostgreSQL only; external collection, models, and notifications use test doubles."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from backend.api.main import app
from backend.contracts import ArticleInput, CollectionResult
from backend.db import db_session
from backend.events import service
from backend.events.tagging import backfill_tags
from backend.jobs import queue
from backend.models import Event, EventFeedback, EventTag, Job, Session, Source, Tag, User, now
from backend.preferences.service import event_interest_query, event_summaries, load_tags, seed_tags, set_event_tags
from backend.scoring.selection import assess_selection
from backend.worker import run_one


@pytest.fixture
def policy(postgres, monkeypatch, tmp_path):
    from backend.api import main
    from backend.scoring import ranker
    (tmp_path / "config").mkdir()
    path = tmp_path / "config/scoring.yaml"
    path.write_text(yaml.safe_dump({"preferences": {"enabled": True, "threshold": .85, "exploration_rate": 0}}))
    monkeypatch.setattr(main, "ROOT", tmp_path)
    monkeypatch.setattr(ranker, "ROOT", tmp_path)
    with db_session() as session:
        seed_tags(session)
    return path


def member(role="editor"):
    token = uuid4().hex
    csrf = uuid4().hex
    with db_session() as session:
        user = User(username=token, password_hash="fixture-not-a-password", role=role)
        session.add(user)
        session.flush()
        session.add(Session(id=token, user_id=user.id, csrf_token=csrf, expires_at=now() + timedelta(hours=1)))
        user_id = user.id
    client = TestClient(app)
    client.cookies.set("signaldesk_session", token)
    client.headers["X-CSRF-Token"] = csrf
    return user_id, client


def fixture_event(tag_id, *, title="OpenAI introduces GPT-7", owner_id=None, score=95):
    with db_session() as session:
        event = Event(title=title, summary="Synthetic test material, not real news", selection=assess_selection(title),
                      score=score, score_coverage=.75, credibility="official", owner_id=owner_id,
                      status="producing" if owner_id else "candidate")
        session.add(event)
        session.flush()
        set_event_tags(session, event.id, [tag_id])
        return event.id


def test_seed_preserves_edits_feedback_is_shared_and_reversible(policy):
    ids_clients = [member() for _ in range(3)]
    with db_session() as session:
        tags = load_tags(session)
        assert len(tags) == 21
        tag_id = next(t["id"] for t in tags if not t["is_system"])
        session.get(Tag, tag_id).description = "Manually maintained description"
        seed_tags(session)
        assert session.get(Tag, tag_id).description == "Manually maintained description"
    eid = fixture_event(tag_id)
    for _, client in ids_clients:
        result = client.put(f"/api/events/{eid}/feedback", json={"value": 1})
        assert result.status_code == 200, result.text
    # Repeated requests do not add votes; each of three people keeps one valid vote.
    result = ids_clients[0][1].put(f"/api/events/{eid}/feedback", json={"value": 1}).json()
    assert result["feedback"] == {"likes": 3, "dislikes": 0}
    with db_session() as session:
        tag = next(t for t in load_tags(session) if t["id"] == tag_id)
        assert tag["weight"] == pytest.approx(10 / 7)
        assert session.scalar(select(func.count()).select_from(EventFeedback)) == 3
    result = ids_clients[0][1].put(f"/api/events/{eid}/feedback", json={"value": -1}).json()
    assert result["feedback"] == {"likes": 2, "dislikes": 1}
    assert result["my_feedback"] == -1
    for _, client in ids_clients:
        assert client.put(f"/api/events/{eid}/feedback", json={"value": 0}).status_code == 200
    with db_session() as session:
        assert next(t for t in load_tags(session) if t["id"] == tag_id)["weight"] == 1


def test_concurrent_same_member_vote_and_permissions(policy):
    _, client = member()
    with db_session() as session:
        tag_id = next(t["id"] for t in load_tags(session) if not t["is_system"])
    eid = fixture_event(tag_id)
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = list(pool.map(lambda _: client.put(f"/api/events/{eid}/feedback", json={"value": 1}), range(3)))
    assert all(response.status_code == 200 for response in responses)
    with db_session() as session:
        assert session.scalar(select(func.count()).select_from(EventFeedback)) == 1
    assert TestClient(app).get("/api/tags").status_code == 401
    assert TestClient(app).put(f"/api/events/{eid}/feedback", json={"value": 1}).status_code == 401
    _, viewer = member("viewer")
    assert viewer.put(f"/api/events/{eid}/feedback", json={"value": -1}).status_code == 403
    assert client.patch(f"/api/tags/{tag_id}", json={"base_weight": 2}).status_code == 403
    client.headers.pop("X-CSRF-Token")
    assert client.put(f"/api/events/{eid}/feedback", json={"value": 1}).status_code == 403


def test_admin_labels_pagination_and_feedback_reattribution(policy):
    _, admin = member("admin")
    created = admin.post("/api/tags", json={"slug": "fixture-topic", "name": "Fixture topic", "aliases": ["fixture"],
                                         "base_weight": 1, "blocked": False})
    assert created.status_code in (200, 201), created.text
    tag_id = created.json()["id"]
    low = admin.post("/api/tags", json={"slug": "fixture-low", "name": "Low-preference test", "aliases": ["fixturelow"],
                                     "base_weight": .2, "blocked": False}).json()["id"]
    ids = [fixture_event(tag_id, title=f"OpenAI introduces GPT-{i + 7}", score=91 + i) for i in range(3)]
    low_id = fixture_event(low)
    owner, _ = member()
    protected = fixture_event(low, owner_id=owner)
    response = admin.get("/api/events?limit=2").json()
    assert response["total"] == 4
    assert [i["id"] for i in response["items"]] == [ids[2], ids[1]]
    second = admin.get("/api/events?page=2&limit=2").json()
    assert second["total"] == 4 and {i["id"] for i in second["items"]} == {ids[0], protected}
    assert admin.get("/api/events?include_all=true").json()["total"] == 5
    assert admin.get(f"/api/events?tag_id={tag_id}").json()["total"] == 3
    assert admin.put(f"/api/events/{ids[0]}/feedback", json={"value": 1}).status_code == 200
    assert admin.put(f"/api/events/{ids[0]}/tags", json={"tag_ids": [low]}).status_code == 200
    weights = {t["id"]: t for t in admin.get("/api/tags").json()["items"]}
    assert weights[tag_id]["weight"] == 1 and weights[low]["weight"] > .2
    assert admin.patch(f"/api/tags/{tag_id}", json={"blocked": True}).status_code == 200
    assert admin.get("/api/events").json()["total"] == 1  # Keep only the low-interest project already in production.
    config = {"enabled": False, "threshold": .85, "exploration_rate": 0}
    assert admin.patch("/api/settings/preferences", json=config).json() == config
    assert admin.get("/api/events").json()["total"] == 5
    # The system unknown tag cannot become a universally weighted tag.
    unknown = next(t for t in weights.values() if t["is_system"])
    assert admin.patch(f"/api/tags/{unknown['id']}", json={"base_weight": 2}).status_code == 422
    assert admin.put(f"/api/events/{low_id}/feedback", json={"value": 2}).status_code == 422


def test_feedback_controls_collection_models_and_pending_notifications(policy, monkeypatch):
    clients = [member()[1] for _ in range(3)]
    with db_session() as session:
        session.add(Source(id="feedback-source", name="fixture", kind="rss", url="https://example.test/rss", official=True))
    inputs = [ArticleInput(url="https://example.test/video-one", title="OpenAI introduces GPT-7 video generation",
                           content="A new foundation model for video generation. Test fixture.")]
    calls = []
    async def collect(*args):
        return CollectionResult(articles=inputs, cursor={})
    async def embedding(article):
        calls.append("model")
        return None, None, None
    async def score(*args):
        return {}, None
    async def cluster(*args, **kwargs):
        return None
    async def notify(*args):
        calls.append("notify")
        return {"status": "submitted", "channel": "ntfy", "message_id": "fixture"}
    monkeypatch.setattr(service, "collect_source", collect)
    monkeypatch.setattr(service, "_semantic_score_status", score)
    monkeypatch.setattr(service, "_embedding_for_status", embedding)
    monkeypatch.setattr(service, "choose_event", cluster)
    monkeypatch.setattr("backend.notifications.ntfy.notify", notify)
    monkeypatch.setenv("SIGNALDESK_NOTIFICATION_CHANNEL", "ntfy")
    from backend.settings import get_settings
    get_settings.cache_clear()
    first = asyncio.run(service.collect_and_ingest("feedback-source"))
    assert first["created"] == 1 and len(first["notifications"]) == 1
    with db_session() as session:
        eid = session.scalar(select(Event.id))
        assert session.scalar(select(func.count()).select_from(EventTag)) >= 1
    for client in clients:
        assert client.put(f"/api/events/{eid}/feedback", json={"value": -1}).status_code == 200
    asyncio.run(run_one(queue.claim("feedback-worker")))
    assert calls == ["model"]  # Feedback blocks the queued message before the actual HTTP notification.
    inputs[:] = [ArticleInput(url="https://example.test/video-two", title="OpenAI introduces GPT-8 video generation",
                             content="A new foundation model for video generation. Second test fixture.")]
    second = asyncio.run(service.collect_and_ingest("feedback-source"))
    assert second["created"] == 0 and second["filtered"] == 1 and calls == ["model"]
    for client in clients:
        assert client.put(f"/api/events/{eid}/feedback", json={"value": 1}).status_code == 200
    third = asyncio.run(service.collect_and_ingest("feedback-source"))
    assert third["created"] == 1 and len(third["notifications"]) == 1
    asyncio.run(run_one(queue.claim("feedback-worker")))
    assert calls.count("notify") == 1
    repeated = asyncio.run(service.collect_and_ingest("feedback-source"))
    assert repeated["notifications"] == [] and repeated["deduplicated"] == 1
    # High interest must not bypass the source-credibility threshold.
    with db_session() as session:
        session.get(Source, "feedback-source").official = False
    inputs[:] = [ArticleInput(url="https://example.test/video-three", title="OpenAI introduces GPT-9 video generation",
                             content="A new foundation model for video generation. Third test fixture.")]
    unconfirmed = asyncio.run(service.collect_and_ingest("feedback-source"))
    assert unconfirmed["created"] == 1 and unconfirmed["notifications"] == []


def test_backfill_dry_run_preserves_event_and_creates_no_jobs(policy):
    with db_session() as session:
        event = Event(title="OpenAI introduces GPT-7", summary="Fixture", revision=3, status="ready")
        session.add(event)
        session.flush()
        eid, timestamp = event.id, event.updated_at
    assert backfill_tags(dry_run=True)["changed"] == 1
    with db_session() as session:
        assert session.scalar(select(func.count()).select_from(EventTag)) == 0
    assert backfill_tags(batch_size=1)["changed"] == 1
    assert backfill_tags()["changed"] == 0
    with db_session() as session:
        event = session.get(Event, eid)
        assert (event.revision, event.status, event.updated_at) == (3, "ready", timestamp)
        assert session.scalar(select(func.count()).select_from(Job)) == 0
        assert event_summaries(session, [eid])[eid]["tags"]


def test_sql_and_worker_decisions_agree_for_unknown_blocks_and_exploration(policy):
    with db_session() as session:
        tags = load_tags(session)
        normal = next(t["id"] for t in tags if not t["is_system"])
        blocked = next(t["id"] for t in tags if not t["is_system"] and t["id"] != normal)
        unknown = next(t["id"] for t in tags if t["is_system"])
        session.get(Tag, blocked).blocked = True
        session.get(Tag, normal).base_weight = 0
    ids = [fixture_event(tag) for tag in (normal, blocked, unknown) for _ in range(4)]
    # Unknown votes store raw feedback only; unclassified content is not treated as one learned topic.
    _, client = member()
    assert client.put(f"/api/events/{ids[-1]}/feedback", json={"value": 1}).status_code == 200
    for enabled, threshold, rate in ((True, 0, 0), (True, 1.5, .5), (True, .85, 1), (False, .85, 0)):
        config = {"enabled": enabled, "threshold": threshold, "exploration_rate": rate}
        with db_session() as session:
            tags = load_tags(session)
            assert next(t for t in tags if t["id"] == unknown)["weight"] == 1
            assert next(t for t in tags if t["id"] == normal)["weight"] == 0
            interest = event_interest_query(tags, config)
            sql_rows = {r["event_id"]: r for r in session.execute(select(interest)).mappings()}
            summaries = event_summaries(session, ids, policy=config)
            assert set(sql_rows) == set(ids)
            for eid in ids:
                assert sql_rows[eid]["interest_score"] == pytest.approx(summaries[eid]["interest_score"])
                assert sql_rows[eid]["interest_allowed"] == summaries[eid]["interest_allowed"]
                assert sql_rows[eid]["exploring"] == summaries[eid]["exploring"]


def test_alembic_upgrade_seeds_and_downgrade_preserves_selection(postgres, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from backend import settings
    schema = "sdprefmig_" + uuid4().hex
    with postgres.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    url = postgres.url.update_query_dict({"options": f"-csearch_path={schema},public"})
    monkeypatch.setattr(settings, "get_settings", lambda: SimpleNamespace(database_url=url.render_as_string(hide_password=False)))
    migration_engine = create_engine(url)
    try:
        config = Config("alembic.ini")
        command.upgrade(config, "head")
        with migration_engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0005_pipeline_routes"
            assert connection.execute(text("SELECT count(*) FROM information_schema.columns WHERE table_schema=:schema "
                                           "AND ((table_name='content_projects' AND column_name='run_spec') OR "
                                           "(table_name='model_calls' AND column_name IN ('route_profile','route_revision')))"),
                                      {"schema": schema}).scalar_one() == 3
            assert connection.execute(text("SELECT count(*) FROM tags")).scalar_one() == 21
        command.downgrade(config, "0003_ai_selection")
        with migration_engine.connect() as connection:
            assert connection.execute(text("SELECT count(*) FROM information_schema.columns WHERE table_schema=:schema "
                                           "AND table_name='events' AND column_name='selection'"), {"schema": schema}).scalar_one() == 1
            assert connection.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema=:schema "
                                           "AND table_name='tags'"), {"schema": schema}).scalar_one() == 0
    finally:
        migration_engine.dispose()
        with postgres.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
