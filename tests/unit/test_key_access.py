"""Key-only entry: deterministic test values, no production secrets or databases."""
from contextlib import contextmanager
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend.api import auth, key_portal


@pytest.fixture
def client(monkeypatch):
    settings = SimpleNamespace(shared_key_only=True, shared_key_username="owner", session_hours=72, secure_cookies=True, public_url="https://private.example")
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    app = FastAPI()
    app.include_router(auth.router)
    app.include_router(key_portal.router)
    return TestClient(app, base_url="https://private.example")


def test_key_login_requires_no_username_and_legacy_login_is_closed(client, monkeypatch):
    calls = []
    def internal(data, request, response):
        calls.append((data.username, data.password))
        return {"ok": True}
    monkeypatch.setattr(auth, "_login", internal)
    assert client.post("/api/auth/key", json={"key": "fixture-key"}).status_code == 200
    assert calls == [("owner", "fixture-key")]
    assert client.post("/api/auth/login", json={"username": "owner", "password": "fixture-key"}).status_code == 404
    assert client.post("/api/auth/key", json={"key": "fixture-key"}, headers={"origin": "https://elsewhere.example"}).status_code == 403
    assert len(calls) == 1


def test_bad_key_does_not_issue_cookie(client, monkeypatch):
    @contextmanager
    def session():
        yield SimpleNamespace(scalar=lambda query: SimpleNamespace(password_hash="fixture-hash"))
    monkeypatch.setattr(auth, "db_session", session)
    monkeypatch.setattr(auth, "passwords", SimpleNamespace(verify=lambda *args: False))
    auth._failures.clear()
    try:
        response = client.post("/api/auth/key", json={"key": "wrong-fixture"})
        assert response.status_code == 401
        assert "set-cookie" not in response.headers
    finally:
        auth._failures.clear()


def test_ntfy_portal_has_only_key_field_and_no_secret(client):
    response = client.get("/api/auth/ntfy/page")
    assert response.status_code == 200
    assert response.text.count('<input ') == 1
    assert 'name="key"' in response.text
    assert 'name="username"' not in response.text
    assert "no-store" in response.headers["cache-control"]


def test_ntfy_check_fails_closed_without_valid_session(client, monkeypatch):
    response = client.get("/api/auth/ntfy/check", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/_key"
    monkeypatch.setattr(key_portal, "current_user", lambda request: SimpleNamespace(id="fixture"))
    response = client.get("/api/auth/ntfy/check")
    assert response.status_code == 204
    assert "authorization" not in response.headers
