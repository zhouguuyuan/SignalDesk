from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from backend.contracts import NotConfigured
from backend.llm import client


def _settings(**overrides):
    values = {
        "llm_daily_budget_usd": 10.0,
        "llm_input_per_million_usd": 1.0,
        "llm_output_per_million_usd": 2.0,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_gateway_plan_needs_no_fake_dollar_budget():
    settings = _settings(llm_mode="gateway_plan", llm_base_url="http://127.0.0.1:8000/v1", llm_daily_budget_usd=0,
                         llm_input_per_million_usd=None, llm_output_per_million_usd=None)
    client._require_billing(settings)
    assert client._estimated_cost(settings, 123, 45) is None
    settings.llm_base_url = "https://external.example/v1"
    with pytest.raises(NotConfigured, match="loopback"):
        client._require_billing(settings)


@pytest.mark.asyncio
async def test_gateway_rejects_payg_before_chat(monkeypatch):
    import httpx
    settings = _settings(llm_mode="gateway_plan", llm_base_url="http://127.0.0.1:8000/v1")
    seen = []
    def handle(request):
        seen.append(request.method)
        if request.url.path == "/admin/models":
            return httpx.Response(200, json={"aliases": {"smart": [{"provider": "plan"}, {"provider": "paid"}]}})
        return httpx.Response(200, json={"providers": {"plan": {"billing": "plan"}, "paid": {"billing": "payg"}}})
    original = httpx.AsyncClient
    monkeypatch.setattr(client.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handle)))
    with pytest.raises(NotConfigured, match="PAYG"):
        await client._gateway_candidates(settings, "smart")
    assert seen == ["GET", "GET"]


@pytest.mark.asyncio
async def test_gateway_without_key_records_actual_route_and_unknown_cost(monkeypatch):
    import httpx
    settings = _settings(llm_mode="gateway_plan", llm_base_url="http://127.0.0.1:8000/v1", llm_api_key="", llm_max_output_tokens=100)
    monkeypatch.setattr(client, "get_settings", lambda: settings)
    monkeypatch.setattr(client, "_model_config", lambda task: {"model": "gpt6", "provider": "gateway", "embedding_model": ""})
    monkeypatch.setattr(client, "_reserve_call", lambda *a, **kw: ("call", 0, None))
    finished = {}
    monkeypatch.setattr(client, "_finish_call", lambda *a, **kw: finished.update(kw))
    def handle(request):
        if request.url.path == "/admin/models":
            return httpx.Response(200, json={"aliases": {"gpt6": [{"provider": "plan"}]}})
        if request.url.path == "/admin/quota":
            return httpx.Response(200, json={"providers": {"plan": {"billing": "plan"}}})
        import json
        assert "authorization" not in request.headers
        assert "response_format" not in json.loads(request.content)
        return httpx.Response(200, headers={"x-gateway-provider": "plan", "x-gateway-model": "actual-model"}, json={"choices": [{"message": {"content": '{"ok":true}'}}]})
    original = httpx.AsyncClient
    monkeypatch.setattr(client.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handle)))
    assert await client.complete_json("task", "Output JSON only", {}) == {"ok": True}
    assert finished["provider"] == "plan" and finished["model"] == "actual-model"
    assert finished["input_tokens"] is None and finished["estimated_cost"] is None
    with pytest.raises(NotConfigured, match="does not provide embeddings"):
        await client.embed_text("Fixed test fixture")


def test_external_calls_require_budget_and_prices():
    with pytest.raises(NotConfigured, match="budget"):
        client._require_billing(_settings(llm_daily_budget_usd=0))
    with pytest.raises(NotConfigured, match="prices"):
        client._require_billing(_settings(llm_output_per_million_usd=None))


def test_unknown_final_bill_keeps_reservation(monkeypatch):
    record = SimpleNamespace(reserved_cost=0.12)
    session = SimpleNamespace(get=lambda model, call_id: record)

    @contextmanager
    def fake_db_session():
        yield session

    monkeypatch.setattr(client, "db_session", fake_db_session)
    client._finish_call("call", status="failed_unknown", estimated_cost=None)
    assert record.reserved_cost == 0.12
    client._finish_call("call", status="succeeded", estimated_cost=0.03)
    assert record.reserved_cost == 0.03


def test_success_without_usage_does_not_report_zero_cost(monkeypatch):
    import asyncio

    settings = _settings(
        llm_api_key="token",
        llm_base_url="https://llm.example/v1",
        llm_max_output_tokens=100,
    )
    monkeypatch.setattr(client, "get_settings", lambda: settings)
    monkeypatch.setattr(
        client,
        "_model_config",
        lambda task: {"model": "model", "embedding_model": "embedding", "provider": "provider"},
    )
    monkeypatch.setattr(client, "_reserve_call", lambda *args, **kwargs: ("call", 0.12, 0.12))
    finished = {}
    monkeypatch.setattr(client, "_finish_call", lambda *args, **kwargs: finished.update(kwargs))

    class Response:
        content = b'{"choices":[{"message":{"content":"{\\"ok\\":true}"}}]}'

        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": '{"ok": true}'}}]}

    class Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, *args, **kwargs):
            return Response()

    monkeypatch.setattr(client.httpx, "AsyncClient", Client)
    assert asyncio.run(client.complete_json("task", "system", {"data": 1})) == {"ok": True}
    assert finished["status"] == "succeeded"
    assert finished["output_tokens"] is None
    assert finished["estimated_cost"] is None
