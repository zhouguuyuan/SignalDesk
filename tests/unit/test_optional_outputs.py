import pytest

from backend.content import audio as audio_module
from backend.content.exporter import export_bundle
from backend.contracts import ContentPlan, ContentVariant, Scene


def _plan() -> ContentPlan:
    variants = {}
    for key, seconds in (("60s", 60), ("90s", 90), ("5min", 300)):
        variants[key] = ContentVariant(duration_seconds=seconds, scenes=[Scene(
            id=f"scene-{key}", duration_seconds=seconds, layout="overview", headline="Headline", narration="Narration",
        )])
    return ContentPlan(event_id="event", report_id="report", title="Headline", hook="Opening", variants=variants)


async def test_scripts_only_does_not_require_renderer(tmp_path):
    files = await export_bundle(_plan(), object(), tmp_path / "out", {"outputs": ["scripts"], "variant": "90s"})
    assert [item["kind"] for item in files] == ["script:90s"]
    assert (tmp_path / "out" / "script" / "90s.md").is_file()


async def test_scripts_default_keeps_all_three_variants(tmp_path):
    files = await export_bundle(_plan(), object(), tmp_path / "out", {"outputs": ["scripts", "subtitles"]})
    assert {item["kind"] for item in files} == {
        "script:60s", "script:90s", "script:5min", "subtitle:60s", "subtitle:90s", "subtitle:5min",
    }
    assert (tmp_path / "out" / "variants" / "60s" / "script" / "60s.md").is_file()
    assert (tmp_path / "out" / "variants" / "5min" / "captions" / "5min.srt").is_file()


def test_render_audio_rejects_text_disguised_as_audio(tmp_path, monkeypatch):
    fake_audio = tmp_path / "fake.wav"
    fake_audio.write_text("not an audio stream", encoding="utf-8")
    monkeypatch.setattr(audio_module, "synthesize_audio", lambda *args, **kwargs: {"path": str(fake_audio)})
    monkeypatch.setattr(audio_module.shutil, "which", lambda name: "/bin/false" if name == "ffprobe" else None)
    with pytest.raises(RuntimeError, match="ffprobe audio verification failed"):
        audio_module.render_audio("tts", _plan(), object(), tmp_path)
