"""Real DB, queue, and artifact connections for the fixed workflow; external sources and models use explicit fixtures."""
import asyncio
import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.api.main import app
from backend.contracts import ArticleInput, CollectionResult, ContentPlan, ContentVariant, ResearchReport, Scene
from backend.db import db_session
from backend.models import Artifact, ContentPlanVersion, ContentProject, Event, Job, ModelCall, Session, Source, User, now
from backend.pipeline import config as runtime
from backend.settings import ROOT, get_settings


@pytest.fixture
def configured(postgres, monkeypatch, tmp_path):
    monkeypatch.setenv("SIGNALDESK_INSTANCE_DIR", str(tmp_path / "instance"))
    monkeypatch.setenv("SIGNALDESK_STORAGE_DIR", str(tmp_path / "storage"))
    get_settings.cache_clear()
    runtime.CURRENT_RUN.set(None)
    runtime.initialize_instance_config()
    cfg = runtime.get_pipeline_config()
    cfg.billing_consent = True
    cfg.default_route = runtime.ModelRoute(base_url="https://information.example/v1", model="information-model",
        key_ref="default", mode="metered", input_price=1, output_price=2, json_schema=False)
    cfg.routes["production"] = runtime.ModelRoute(base_url="https://production.example/v1", model="production-model",
        key_ref="production", input_price=1, output_price=2)
    runtime.save_pipeline_config(cfg, {"default": "fixture-information-secret", "production": "fixture-production-secret"}, cfg.revision)
    yield tmp_path
    runtime.CURRENT_RUN.set(None)
    get_settings.cache_clear()


def client_for(role="admin"):
    token, csrf = uuid4().hex, uuid4().hex
    with db_session() as session:
        member = User(username=token, password_hash="fixture-no-login", role=role)
        session.add(member)
        session.flush()
        session.add(Session(id=token, user_id=member.id, csrf_token=csrf, expires_at=now() + timedelta(hours=1)))
    client = TestClient(app)
    client.cookies.set("signaldesk_session", token)
    client.headers["X-CSRF-Token"] = csrf
    return client


def plan_fixture(report, report_id):
    return ContentPlan(event_id=report.event_id, report_id=report_id, title="Synthetic test material", hook="For tests only, not real news",
        variants={key: ContentVariant(duration_seconds=duration, scenes=[Scene(id="scene-one", duration_seconds=duration,
            layout="overview", headline="Synthetic test material", narration="The test number is 42", bullets=[],
            fact_ids=[report.confirmed_facts[0].id], source_ids=[report.sources[0].id])])
            for key, duration in (("60s", 60), ("90s", 90), ("5min", 300))})


def test_routes_use_real_request_headers_and_record_selected_profile(configured, monkeypatch):
    from backend.llm import client as llm
    requests = []
    original = httpx.AsyncClient
    def handle(request):
        requests.append((str(request.url), request.headers["authorization"], json.loads(request.content)["model"]))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok":true}'}}],
                                        "usage": {"prompt_tokens": 10, "completion_tokens": 5}})
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handle)))
    assert asyncio.run(llm.complete_json("research", "Fixture JSON", {})) == {"ok": True}
    assert asyncio.run(llm.complete_json("content_plan", "Fixture JSON", {})) == {"ok": True}
    assert requests == [("https://information.example/v1/chat/completions", "Bearer fixture-information-secret", "information-model"),
                        ("https://production.example/v1/chat/completions", "Bearer fixture-production-secret", "production-model")]
    with db_session() as session:
        calls = session.scalars(select(ModelCall).order_by(ModelCall.created_at)).all()
        assert [c.route_profile for c in calls] == ["default", "production"]
        assert all(c.status == "succeeded" and c.route_revision == runtime.get_pipeline_config().revision for c in calls)


def test_config_permissions_masking_and_video_market_appends_only_installed_node(configured):
    admin, editor = client_for(), client_for("editor")
    assert admin.get("/api/settings").status_code == 200
    public = admin.get("/api/pipeline/config").json()
    assert "fixture-information-secret" not in json.dumps(public)
    assert public["secrets"]["default"]
    body = {"config": public["config"], "expected_revision": public["config"]["revision"], "secrets": {}}
    assert editor.put("/api/pipeline/config", json=body).status_code == 403
    assert editor.post("/api/sources", json={"name": "Public RSS", "url": "https://example.test/feed"}).status_code == 403
    assert admin.post("/api/sources", json={"name": "Unsafe address", "url": "https://127.0.0.1/feed"}).status_code == 422
    created_source = admin.post("/api/sources", json={"name": "Public RSS", "url": "https://example.test/feed"})
    assert created_source.status_code == 201
    assert admin.post("/api/sources", json={"name": "Duplicate source", "url": "https://example.test/feed"}).status_code == 409
    no_csrf = client_for()
    no_csrf.headers.pop("X-CSRF-Token")
    assert no_csrf.put("/api/pipeline/config", json=body).status_code == 403
    assert "video" not in [n["id"] for n in admin.get("/api/pipeline/graph").json()["nodes"]]
    assert editor.post("/api/plugins/video-compose/install").status_code == 403
    assert admin.post("/api/plugins/untrusted-code/install").status_code == 404
    installed = admin.post("/api/plugins/video-compose/install")
    assert installed.status_code == 200 and installed.json()["items"][0]["installed"]
    graph = admin.get("/api/pipeline/graph").json()
    assert graph["nodes"][-1]["id"] == "video"
    assert graph["nodes"][-1]["status"] == "blocked"
    assert graph["edges"][-1] == {"source": "export", "target": "video"}
    assert admin.put("/api/pipeline/config", json=body).status_code == 409
    assert not admin.post("/api/plugins/video-compose/uninstall").json()["items"][0]["installed"]
    assert "video" not in [n["id"] for n in admin.get("/api/pipeline/graph").json()["nodes"]]


def test_disabled_research_claims_without_producing_jobs(configured):
    cfg = runtime.get_pipeline_config()
    cfg.stages.research = False
    runtime.save_pipeline_config(cfg, {}, cfg.revision)
    with db_session() as session:
        event = Event(title="Research-disabled test")
        session.add(event)
        session.flush()
        eid = event.id
    response = client_for("editor").post(f"/api/events/{eid}/claim")
    assert response.status_code == 200 and response.json()["job_id"] is None
    graph = client_for("editor").get("/api/pipeline/graph").json()
    assert next(n for n in graph["nodes"] if n["id"] == "research")["status"] == "skipped"
    with db_session() as session:
        assert session.scalar(select(func.count()).select_from(Job)) == 0
        assert session.get(Event, eid).owner_id is not None


def test_collection_to_scripts_then_independent_narration_keeps_old_artifacts(configured, monkeypatch):
    from backend.events import service
    from backend.jobs import queue
    from backend.worker import run_one
    from backend.research import workflows
    from backend.content import planner
    cfg = runtime.get_pipeline_config()
    cfg.stages.ppt = False
    cfg.stages.preview = False
    cfg.stages.notify = False
    runtime.save_pipeline_config(cfg, {}, cfg.revision)
    with db_session() as session:
        session.add(Source(id="pipeline-fixture", name="Test fixture", kind="rss", url="https://example.test/feed", official=True))
    async def collect(*args, **kwargs):
        return CollectionResult(articles=[ArticleInput(url="https://example.test/model", title="OpenAI introduces GPT-7",
            content="Synthetic test material, not real news. A new foundation model release.")], cursor={})
    async def no_embedding(*args, **kwargs):
        return None, None, None
    async def no_scoring(*args, **kwargs):
        return {}, None
    monkeypatch.setattr(service, "collect_source", collect)
    monkeypatch.setattr(service, "_embedding_for_status", no_embedding)
    monkeypatch.setattr(service, "_semantic_score_status", no_scoring)
    collected = asyncio.run(service.collect_and_ingest("pipeline-fixture"))
    assert collected["created"] == 1
    with db_session() as session:
        eid = session.scalar(select(Event.id))
    calls = []
    async def report(event_id, *args, **kwargs):
        calls.append("research")
        result = ResearchReport.model_validate_json((ROOT / "tests/fixtures/research.json").read_text())
        result.event_id = event_id
        return result
    async def plan(report, report_id):
        calls.append("plan")
        return plan_fixture(report, report_id)
    monkeypatch.setattr(workflows, "build_report", report)
    monkeypatch.setattr(planner, "build_plan", plan)
    editor = client_for("editor")
    assert editor.post(f"/api/events/{eid}/claim").status_code == 200
    for _ in range(5):
        task = queue.claim("pipeline-fixture-worker")
        if not task:
            break
        asyncio.run(run_one(task))
    with db_session() as session:
        jobs = session.scalars(select(Job)).all()
        assert all(j.status in ("succeeded", "obsolete") for j in jobs), [(j.kind, j.status, j.error) for j in jobs]
        project = session.scalar(select(ContentProject))
        project_id = project.id
        artifacts = session.scalars(select(Artifact)).all()
        assert any(a.kind == "script:90s" and Path(a.path).is_file() for a in artifacts)
        assert not any(a.kind.startswith("presentation") for a in artifacts)
        assert project.current_version == 1
        old_files = [a.path for a in artifacts]
    assert calls == ["research", "plan"]
    graph = editor.get(f"/api/pipeline/graph?event_id={eid}").json()
    assert next(n for n in graph["nodes"] if n["id"] == "export")["status"] == "succeeded"
    assert next(n for n in graph["nodes"] if n["id"] == "ppt")["status"] == "skipped"
    from backend.pipeline import narration
    async def narration_model(*args, **kwargs):
        return {"narrations": {"90s": {"scene-one": "This is a test fixture; the test number is 42"}}}
    monkeypatch.setattr(narration, "complete_json", narration_model)
    response = editor.post(f"/api/projects/{project_id}/narration", json={"expected_version": 1,
        "variant": "90s", "scene_id": "scene-one", "instruction": "Make it more suitable for narration"})
    assert response.status_code == 200, response.text
    task = queue.claim("pipeline-fixture-worker")
    assert task["kind"] == "narration"
    asyncio.run(run_one(task))
    assert queue.claim("pipeline-fixture-worker") is None
    with db_session() as session:
        project = session.get(ContentProject, project_id)
        assert project.current_version == 2
        latest = session.scalar(select(ContentPlanVersion).where(ContentPlanVersion.project_id == project_id,
                                                                 ContentPlanVersion.version == 2))
        assert latest.data["variants"]["90s"]["scenes"][0]["narration"].startswith("This is a test fixture")
    assert all(Path(path).is_file() for path in old_files)
    assert calls == ["research", "plan"]


def test_explicit_research_after_reconfiguration_uses_new_snapshot(configured):
    editor = client_for("editor")
    with db_session() as session:
        event = Event(title="Fixture material retried after configuration repair")
        session.add(event)
        session.flush()
        event_id = event.id
    first = editor.post(f"/api/events/{event_id}/claim").json()
    with db_session() as session:
        task = session.get(Job, first["job_id"])
        task.status = "blocked"
        old_revision = task.payload["run_spec"]["revision"]
    cfg = runtime.get_pipeline_config()
    cfg.default_route.model = "reconfigured-model"
    runtime.save_pipeline_config(cfg, {}, cfg.revision)
    repeated = editor.post(f"/api/events/{event_id}/research")
    assert repeated.status_code == 200
    assert repeated.json()["job_id"] != first["job_id"]
    with db_session() as session:
        task = session.get(Job, repeated.json()["job_id"])
        assert task.status == "queued"
        assert task.payload["run_spec"]["revision"] > old_revision
        assert task.payload["run_spec"]["routing"]["default_route"]["model"] == "reconfigured-model"
        assert session.get(Job, first["job_id"]).status == "blocked"


def test_uploaded_audio_and_server_owned_routes_reach_render(configured, monkeypatch):
    import io
    import wave
    from backend.models import ResearchReportRecord
    from backend.jobs import queue
    from backend.worker import run_one
    from backend.content import exporter

    cfg = runtime.get_pipeline_config()
    cfg.installed_plugins = ["video-compose"]
    cfg.stages.video = True
    runtime.save_pipeline_config(cfg, {}, cfg.revision)
    editor = client_for("editor")
    user_id = editor.get("/api/auth/me").json()["user"]["id"]
    report = ResearchReport.model_validate_json((ROOT / "tests/fixtures/research.json").read_text())
    with db_session() as session:
        event = Event(title="Explicit uploaded audio test", owner_id=user_id, status="producing")
        session.add(event)
        session.flush()
        eid = report.event_id = event.id
        record = ResearchReportRecord(event_id=eid, event_revision=event.revision, data=report.model_dump(mode="json"))
        session.add(record)
        session.flush()
        project = ContentProject(event_id=eid, report_id=record.id, current_version=1)
        session.add(project)
        session.flush()
        project_id = project.id
        session.add(ContentPlanVersion(project_id=project_id, version=1,
            data=plan_fixture(report, record.id).model_dump(mode="json")))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        audio.writeframes(b"\0\0" * 800)
    uploaded = editor.post(f"/api/events/{eid}/media", files={"file": ("fixture.wav", buffer.getvalue(), "audio/wav")})
    assert uploaded.status_code == 200, uploaded.text
    media_id = uploaded.json()["id"]
    injected = runtime.snapshot_run_spec()
    injected["routing"] = {"default_route": {"base_url": "https://untrusted.example", "model": "injected"}}
    rendered = editor.post(f"/api/projects/{project_id}/render", json={"expected_version": 1,
        "audio_media_id": media_id, "run_spec": injected})
    assert rendered.status_code == 200, rendered.text
    task = queue.claim("audio-boundary-fixture")
    assert task["payload"]["run_spec"]["routing"] == runtime.snapshot_run_spec()["routing"]
    captured = []
    async def fixture_export(plan, report, root, options):
        # This test checks only the upload-to-queue-to-export boundary; real FFmpeg output is verified separately locally.
        captured.append(options)
        assert Path(options["audio_path"]).read_bytes() == buffer.getvalue()
        target = root / "boundary-fixture.txt"
        target.write_text("Explicit export-boundary fixture, not a video")
        return [{"kind": "boundary_fixture", "path": str(target), "media_type": "text/plain"}]
    monkeypatch.setattr(exporter, "export_bundle", fixture_export)
    asyncio.run(run_one(task))
    assert captured and "video" in captured[0]["outputs"]
    with db_session() as session:
        assert session.get(Job, task["id"]).status == "succeeded"
        artifact = session.scalar(select(Artifact))
        assert Path(artifact.path).is_file()
    cfg = runtime.get_pipeline_config()
    cfg.stages.scripts = False
    runtime.save_pipeline_config(cfg, {}, cfg.revision)
    repeated = editor.post(f"/api/projects/{project_id}/render", json={"expected_version": 1, "audio_media_id": media_id})
    assert repeated.status_code == 200 and repeated.json()["version"] == 2
    assert Path(artifact.path).is_file()
    # Changing one-off audio under the same config version must not reuse an old queued payload; a new content version makes old jobs stale.
    without_audio = editor.post(f"/api/projects/{project_id}/render", json={"expected_version": 2})
    assert without_audio.status_code == 200 and without_audio.json()["version"] == 3
    assert without_audio.json()["job_id"] != repeated.json()["job_id"]
    old_task = queue.claim("audio-boundary-fixture")
    asyncio.run(run_one(old_task))
    missing_audio_task = queue.claim("audio-boundary-fixture")
    asyncio.run(run_one(missing_audio_task))
    with db_session() as session:
        stale = session.get(Job, old_task["id"])
        assert stale.status == "failed" and "The plan was updated" in stale.error
        blocked = session.get(Job, missing_audio_task["id"])
        assert blocked.status == "blocked" and "TTS" in blocked.error
    assert len(captured) == 1  # Disabled TTS is never invoked implicitly by video output, and the renderer is not called unnecessarily.
