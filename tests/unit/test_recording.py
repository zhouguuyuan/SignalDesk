"""Deterministic recording-version association tests; not a substitute for real ASR or PostgreSQL acceptance."""

import io
import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi import UploadFile

from backend import worker
from backend.api import main
from backend.media import processing
from backend.models import ContentPlanVersion, ContentProject


async def test_upload_freezes_plan_version(tmp_path, monkeypatch):
    values = iter([SimpleNamespace(id="project", current_version=1), "plan-old"])
    session = SimpleNamespace(scalar=lambda query: next(values))

    @contextmanager
    def database():
        yield session

    monkeypatch.setattr(main, "db_session", database)
    monkeypatch.setattr(main, "get_event", lambda *args: SimpleNamespace(id="event"))
    monkeypatch.setattr(main, "get_settings", lambda: SimpleNamespace(storage_dir=tmp_path))
    result = await main.upload_media(
        "event",
        UploadFile(filename="fixture.wav", file=io.BytesIO(b"fixture-only")),
        user=SimpleNamespace(id="editor", role="editor"),
    )
    metadata = json.loads((tmp_path / "media" / result["id"] / "metadata.json").read_text())
    assert metadata["plan_version_id"] == "plan-old"
    assert metadata["event_id"] == "event"


async def test_align_binds_recorded_version_not_latest(tmp_path, monkeypatch):
    root = tmp_path / "media" / "fixture"
    root.mkdir(parents=True)
    source = root / "fixture.wav"
    source.write_bytes(b"fixture-only")
    (root / "metadata.json").write_text(
        json.dumps({"event_id": "event", "plan_version_id": "plan-old", "path": str(source)})
    )
    snapshot = SimpleNamespace(id="plan-old", project_id="project")
    project = SimpleNamespace(id="project", event_id="event", current_version=99)
    captured = []
    session = SimpleNamespace(
        get=lambda model, key: (
            snapshot if model is ContentPlanVersion else project if model is ContentProject else None
        ),
        add=captured.append,
    )

    @contextmanager
    def database():
        yield session

    async def align(path, output_dir):
        output = output_dir / "fixture.srt"
        output.write_text("1\n00:00:00,000 --> 00:00:01,000\nTest fixture\n")
        return {"path": str(output)}

    monkeypatch.setattr(worker, "db_session", database)
    monkeypatch.setattr(worker, "get_settings", lambda: SimpleNamespace(storage_dir=tmp_path))
    monkeypatch.setattr(processing, "align_recording", align)
    _, apply, _ = await worker.perform(
        {
            "kind": "align",
            "event_id": "event",
            "payload": {"media_id": "fixture", "plan_version_id": "plan-old"},
        }
    )
    apply(session, None)
    assert captured[0].plan_version_id == "plan-old"
    assert captured[0].kind == "aligned_subtitles:fixture"


async def test_mismatched_version_rejected_before_asr(tmp_path, monkeypatch):
    root = tmp_path / "media" / "fixture"
    root.mkdir(parents=True)
    (root / "metadata.json").write_text(
        json.dumps({"event_id": "event", "plan_version_id": "plan-old", "path": str(root / "fixture.wav")})
    )
    monkeypatch.setattr(worker, "get_settings", lambda: SimpleNamespace(storage_dir=tmp_path))

    async def forbidden(*args):
        pytest.fail("Do not call ASR when versions do not match")

    monkeypatch.setattr(processing, "align_recording", forbidden)
    with pytest.raises(ValueError, match="ASR will not be called"):
        await worker.perform(
            {
                "kind": "align",
                "event_id": "event",
                "payload": {"media_id": "fixture", "plan_version_id": "plan-new"},
            }
        )
