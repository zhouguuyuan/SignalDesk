"""Notifications show links only, grant no production permissions, and never label submission receipts as reads."""

from types import SimpleNamespace
import json
import httpx
import pytest
from backend.contracts import NotConfigured
from backend.notifications import ntfy


def config(**kw):
    return SimpleNamespace(**{
        "ntfy_url": "https://push.example.org/team", "ntfy_token": "fixture-token",
        "public_url": "https://desk.example.org", "ntfy_allow_local_links": False,
        "http_proxy": None, **kw,
    })


def event():
    return {"id": "fixed-event", "title": "Synthetic test event, not real news", "summary": "For tests only",
            "score": 91, "score_coverage": .75, "factors": {}, "first_seen_at": "2026-11-27T00:00:00Z"}


def test_actions_only_view_and_unknown_is_not_zero():
    endpoint, payload = ntfy.build_message(event(), ["https://official.example.org/news"], 2, config())
    assert endpoint == "https://push.example.org/"
    assert payload["topic"] == "team" and len(payload["actions"]) == 3
    assert all(a["action"] == "view" for a in payload["actions"])
    assert "Unknown" in payload["message"] and "v2" in payload["message"]
    assert "fixture-token" not in json.dumps(payload)
    assert payload["click"].endswith("/events/fixed-event")


@pytest.mark.parametrize("url", ["http://localhost:3100", "http://127.0.0.1:3100", "https://u:password@example.org", "https://example.org?token=secret"])
def test_reject_unreachable_or_credential_links(url):
    with pytest.raises(NotConfigured):
        ntfy.build_message(event(), [], 1, config(public_url=url))


def test_isolated_local_links_are_explicit():
    endpoint, payload = ntfy.build_message(event(), [], 1, config(
        public_url="http://127.0.0.1:3100", ntfy_url="http://127.0.0.1:9999/team", ntfy_allow_local_links=True))
    assert endpoint == "http://127.0.0.1:9999/"
    assert payload["click"].startswith("http://127.0.0.1:3100/")


async def test_publish_json_and_check_receipt(monkeypatch):
    cfg = config()
    monkeypatch.setattr(ntfy, "get_settings", lambda: cfg)
    requests = []
    def handle(request):
        requests.append(request)
        return httpx.Response(200, json={"id": "test-receipt", "topic": "team"})
    client = httpx.AsyncClient
    monkeypatch.setattr(ntfy.httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(handle)))
    result = await ntfy.notify(event(), [], 1)
    assert result["status"] == "submitted"
    assert json.loads(requests[0].content)["topic"] == "team"
    assert requests[0].headers["Authorization"] == "Bearer fixture-token"


async def test_mismatched_receipt_is_not_success(monkeypatch):
    monkeypatch.setattr(ntfy, "get_settings", config)
    client = httpx.AsyncClient
    monkeypatch.setattr(ntfy.httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"id": "bad", "topic": "another-topic"}))))
    with pytest.raises(ValueError, match="receipt"):
        await ntfy.notify(event(), [], 1)
