import time
from pathlib import Path
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from backend.api.main import app, safe_storage_path
from backend.notifications.feishu import action_value, validate_action
from backend.settings import get_settings


@pytest.fixture
def signing(monkeypatch):
    monkeypatch.setenv("SIGNALDESK_FEISHU_APP_SECRET", "fixture-signing-key-not-a-real-secret")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_private_endpoints_reject_without_cookie():
    client = TestClient(app)
    for url in [
        "/api/events",
        "/api/sources",
        "/api/jobs",
        "/api/settings",
        "/api/analytics",
        "/api/artifacts/anything/download",
        "/api/artifacts/anything/preview",
    ]:
        assert client.get(url).status_code == 401


def test_signed_actions_reject_tamper_and_expiry(signing):
    value = action_value("fixture-event", 1, "claim")
    assert validate_action(value)["event_id"] == "fixture-event"
    with pytest.raises(HTTPException):
        validate_action(value | {"event_id": "another"})
    with pytest.raises(HTTPException):
        validate_action(value | {"issued_at": int(time.time()) - 90000})
    with pytest.raises(HTTPException):
        validate_action(value | {"issued_at": int(time.time()) + 500})


def test_path_escape_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNALDESK_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        for raw in ["/etc/passwd", tmp_path / ".." / "outside", tmp_path]:
            with pytest.raises(HTTPException):
                safe_storage_path(raw)
        (tmp_path / "escape").symlink_to(Path("/etc"))
        with pytest.raises(HTTPException):
            safe_storage_path(tmp_path / "escape" / "passwd")
        assert safe_storage_path(tmp_path / "valid") == tmp_path / "valid"
    finally:
        get_settings.cache_clear()


def test_unconfigured_webhook_is_not_public_control_endpoint():
    assert TestClient(app).post("/api/notifications/feishu/callback", json={"event": {}}).status_code == 404
