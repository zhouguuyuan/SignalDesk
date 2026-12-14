import pytest

from backend.contracts import NotConfigured
from backend.media.service import _segments_to_srt, safe_media_path


def test_media_path_must_stay_in_storage(tmp_path):
    media = tmp_path / "media.mp4"
    media.write_bytes(b"fixture")
    assert safe_media_path(media, tmp_path) == media.resolve()
    with pytest.raises((ValueError, FileNotFoundError)):
        safe_media_path(tmp_path.parent / "outside.mp4", tmp_path)


def test_asr_segments_must_be_nonempty_and_monotonic():
    with pytest.raises(ValueError, match="nonempty"):
        _segments_to_srt([])
    with pytest.raises(ValueError, match="increasing"):
        _segments_to_srt([
            {"text": "one", "start": 0, "end": 1},
            {"text": "two", "start": 0.5, "end": 1.5},
        ])
    assert "00:00:00,000 --> 00:00:01,000" in _segments_to_srt([
        {"text": "one", "start": 0, "end": 1},
        {"text": "two", "start": 1, "end": 2},
    ])


def test_asr_configuration_is_explicit(tmp_path, monkeypatch):
    from backend.media import service
    media = tmp_path / "media.mp4"
    media.write_bytes(b"fixture")
    monkeypatch.setattr(service, "get_settings", lambda: type("Settings", (), {"asr_base_url": "", "asr_api_key": "", "asr_model": ""})())
    with pytest.raises(NotConfigured):
        import asyncio
        asyncio.run(service.align_media(media, storage_dir=tmp_path))


def test_asr_uses_configured_proxy(tmp_path, monkeypatch):
    from backend.media import service
    media = tmp_path / "media.mp4"
    media.write_bytes(b"fixture")
    captured = {}

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"segments": [{"text": "ok", "start": 0, "end": 1}]}

    class Client:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, *args, **kwargs):
            return Response()

    monkeypatch.setattr(service.httpx, "AsyncClient", Client)
    monkeypatch.setattr(
        service,
        "get_settings",
        lambda: type("Settings", (), {
            "asr_base_url": "http://127.0.0.1:9099/v1",
            "asr_api_key": "token",
            "asr_model": "model",
            "http_proxy": "http://proxy.example:8080",
        })(),
    )
    import asyncio
    asyncio.run(service.align_media(media, storage_dir=tmp_path))
    assert captured["proxy"] is None
