"""Notification sign-in page and fixed adapter routes; real account sessions are checked by registration integration tests."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api import key_portal


@pytest.fixture
def portal(monkeypatch):
    cfg = SimpleNamespace(shared_key_only=False, registration_enabled=True,
                          registration_key_hash="fixture-hash-never-in-html", public_url="https://work.example.test")
    monkeypatch.setattr(key_portal.auth, "get_settings", lambda: cfg)
    app = FastAPI()
    app.include_router(key_portal.router)
    return cfg, TestClient(app)


def test_account_page_and_registration_link(portal):
    cfg, client = portal
    response = client.get("/api/auth/ntfy/page")
    assert response.status_code == 200
    assert 'id="username"' in response.text and 'id="password"' in response.text
    assert 'href="https://work.example.test/login?register=1"' in response.text
    assert cfg.registration_key_hash not in response.text
    assert 'id="key"' not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-frame-options"] == "DENY"
    cfg.registration_enabled = False
    assert "register=1" not in client.get("/api/auth/ntfy/page").text
    cfg.registration_enabled = True
    cfg.registration_key_hash = ""
    assert "register=1" not in client.get("/api/auth/ntfy/page").text


def test_legacy_page_has_one_key_input(portal):
    cfg, client = portal
    cfg.shared_key_only = True
    response = client.get("/api/auth/ntfy/page")
    assert response.text.count("<input ") == 1
    assert 'id="key"' in response.text
    assert 'id="username"' not in response.text


@pytest.mark.parametrize("key_mode", [False, True])
def test_adapter_dispatches_only_current_mode(portal, monkeypatch, key_mode):
    cfg, client = portal
    cfg.shared_key_only = key_mode
    calls = []

    def account(data, request, response):
        calls.append(("account", data.username, data.password))
        response.set_cookie("signaldesk_session", "fixture-account")
        return {"ok": True}

    def key(data, request, response):
        calls.append(("key", data.key))
        return {"ok": True}

    monkeypatch.setattr(key_portal, "login", account)
    monkeypatch.setattr(key_portal, "key_login", key)
    body = {"key": "fixture-key"} if key_mode else {"username": "member", "password": "fixture-password"}
    response = client.post("/api/auth/ntfy/login", json=body)
    assert response.status_code == 200
    assert calls == ([("key", "fixture-key")] if key_mode else [("account", "member", "fixture-password")])
    if not key_mode:
        assert client.cookies.get("signaldesk_session") == "fixture-account"
    wrong_body = {"username": "member", "password": "fixture-password"} if key_mode else {"key": "fixture-key"}
    assert client.post("/api/auth/ntfy/login", json=wrong_body).status_code == 422
    assert len(calls) == 1
