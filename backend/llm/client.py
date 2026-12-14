"""OpenAI-compatible LLM client for configuration, budgets, and invocation billing."""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from sqlalchemy import func, select, text

from backend.contracts import BudgetExceeded, NotConfigured
from backend.db import db_session
from backend.models import ModelCall
from backend.settings import get_settings
from backend.pipeline.config import CURRENT_RUN, get_pipeline_config, instance_path, resolve_route

_ROOT = Path(__file__).resolve().parents[2]
_MAX_RESPONSE_BYTES = 4 * 1024 * 1024


def _model_config(task: str) -> dict[str, Any]:
    return resolve_route(task, legacy_settings=get_settings(), enforce_billing=False)[1]


def _require_model(task: str) -> tuple[Any, dict[str, Any]]:
    if instance_path().exists():
        settings, config = resolve_route(task, legacy_settings=get_settings())
    else:
        settings, config = get_settings(), _model_config(task)
    if not settings.llm_api_key and getattr(settings, "llm_mode", "metered") != "gateway_plan":
        raise NotConfigured("Missing SIGNALDESK_LLM_API_KEY")
    if not config["model"]:
        raise NotConfigured(f"No model configured for task {task} (config/models.yaml or SIGNALDESK_LLM_MODEL)")
    if not settings.llm_base_url.startswith(("http://", "https://")):
        raise NotConfigured("SIGNALDESK_LLM_BASE_URL must be an HTTP(S) URL")
    return settings, config


def _gateway_root(settings: Any) -> str:
    parsed = urlsplit(settings.llm_base_url)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in ("127.0.0.1", "localhost", "::1") or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path.rstrip("/") != "/v1":
        raise NotConfigured("Existing gateway quota mode accepts only loopback /v1 endpoints; use a controlled private tunnel for remote gateways")
    return urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))


async def _gateway_candidates(settings: Any, model: str) -> set[str]:
    """Stop before inference if metadata is unavailable or any candidate may incur usage-based charges."""
    root = _gateway_root(settings)
    try:
        async with httpx.AsyncClient(timeout=8, proxy=None, trust_env=False, follow_redirects=False) as client:
            models = await client.get(root + "/admin/models")
            models.raise_for_status()
            quota = await client.get(root + "/admin/quota")
            quota.raise_for_status()
        aliases = models.json().get("aliases", {})
        providers = quota.json().get("providers", {})
        candidates = aliases.get(model) or []
        if not candidates:
            raise NotConfigured("The gateway has not published candidates for this model alias; inference is blocked")
        accepted = set()
        for candidate in candidates:
            provider = candidate.get("provider")
            if not provider or providers.get(provider, {}).get("billing") not in ("plan", "free"):
                raise NotConfigured("Model candidates include PAYG or unknown billing channels; no inference request was sent")
            accepted.add(provider)
        return accepted
    except NotConfigured:
        raise
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise NotConfigured("Cannot verify a non-PAYG gateway route; no inference request was sent") from exc


def _estimate_tokens(value: Any) -> int:
    return max(1, len(json.dumps(value, ensure_ascii=False, separators=(",", ":"))) // 4)


def _price_known(settings: Any) -> bool:
    prices = (settings.llm_input_per_million_usd, settings.llm_output_per_million_usd)
    return all(value is not None and math.isfinite(float(value)) and float(value) >= 0 for value in prices)


def _require_billing(settings: Any) -> None:
    mode = getattr(settings, "llm_mode", "metered")
    if mode == "gateway_plan":
        _gateway_root(settings)
        return
    if mode != "metered":
        raise NotConfigured("Unknown model quota mode")
    if not math.isfinite(float(settings.llm_daily_budget_usd)) or settings.llm_daily_budget_usd <= 0:
        raise NotConfigured("Configure a positive SIGNALDESK_LLM_DAILY_BUDGET_USD budget before calling external models")
    if not _price_known(settings):
        raise NotConfigured("Configure SIGNALDESK_LLM_INPUT_PER_MILLION_USD and SIGNALDESK_LLM_OUTPUT_PER_MILLION_USD prices before calling external models")


def _estimated_cost(settings: Any, input_tokens: int, output_tokens: int) -> float | None:
    if getattr(settings, "llm_mode", "metered") == "gateway_plan" or not _price_known(settings):
        return None
    return (input_tokens * settings.llm_input_per_million_usd + output_tokens * settings.llm_output_per_million_usd) / 1_000_000


def _advisory_key() -> int:
    # The fixed key is scoped to the shared budget pool; PostgreSQL advisory locks do not hold table locks.
    return 918273645


def _reserve_call(settings: Any, model: str, task: str, input_tokens: int, *, provider: str = "openai_compatible", route_profile: str | None = None, route_revision: int | None = None) -> tuple[str, float, float | None]:
    _require_billing(settings)
    output_tokens = max(1, int(settings.llm_max_output_tokens))
    estimated = _estimated_cost(settings, input_tokens, output_tokens)
    reserved = estimated or 0.0
    with db_session() as session:
        if settings.llm_daily_budget_usd > 0 and estimated is not None:
            session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _advisory_key()})
            start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            used = session.scalar(
                select(func.coalesce(func.sum(ModelCall.reserved_cost), 0.0)).where(
                    ModelCall.created_at >= start,
                    ModelCall.status.in_(["reserved", "running", "succeeded", "failed_unknown"]),
                )
            ) or 0.0
            if float(used) + reserved > settings.llm_daily_budget_usd:
                raise BudgetExceeded("Insufficient daily LLM budget; this call was not sent")
        record = ModelCall(
            provider=provider,
            model=model,
            requested_model=model,
            billing_mode=getattr(settings, "llm_mode", "metered"),
            task=task,
            route_profile=route_profile,
            route_revision=route_revision,
            input_tokens=input_tokens,
            reserved_cost=reserved,
            estimated_cost=estimated,
            status="reserved",
        )
        session.add(record)
        session.flush()
        return record.id, reserved, estimated


def _finish_call(call_id: str, *, status: str, input_tokens: int | None = None,
                 output_tokens: int | None = None, elapsed: float | None = None,
                 estimated_cost: float | None = None, error: str | None = None,
                 provider: str | None = None, model: str | None = None) -> None:
    with db_session() as session:
        record = session.get(ModelCall, call_id)
        if record is None:
            return
        record.status = status
        if provider:
            record.provider = provider
        if model:
            record.model = model
        if estimated_cost is not None:
            # Release reservations only when final cost is known; failures with unknown cost must not allow later calls to exceed the budget.
            record.reserved_cost = estimated_cost
        record.input_tokens = input_tokens
        record.output_tokens = output_tokens
        record.elapsed_seconds = elapsed
        record.estimated_cost = estimated_cost
        record.error = error


def _json_from_text(content: str) -> dict[str, Any]:
    text_value = content.strip()
    if text_value.startswith("```"):
        lines = text_value.splitlines()
        text_value = "\n".join(lines[1:-1]).strip()
    try:
        value = json.loads(text_value)
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        value = None
        for index, char in enumerate(text_value):
            if char not in "{[":
                continue
            try:
                value, _ = decoder.raw_decode(text_value[index:])
                break
            except json.JSONDecodeError:
                continue
        if value is None:
            raise ValueError("The model did not return valid JSON")
    if not isinstance(value, dict):
        raise ValueError("The top-level model JSON value must be an object")
    return value


def _response_payload(response: httpx.Response) -> dict[str, Any]:
    if len(response.content) > _MAX_RESPONSE_BYTES:
        raise ValueError("Model response exceeds the size limit")
    response.raise_for_status()
    payload = response.json()
    choices = payload.get("choices") or []
    if not choices:
        raise ValueError("Model response is missing choices")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Model response is missing text content")
    usage = payload.get("usage") or {}
    return {
        "content": content,
        "input_tokens": usage.get("prompt_tokens"),
        "output_tokens": usage.get("completion_tokens"),
    }


async def complete_json(task: str, system: str, data: dict, schema: dict | None = None) -> dict:
    """Call a Chat Completions-compatible service and return only a JSON object."""
    settings, config = _require_model(task)
    run = CURRENT_RUN.get()
    instruction = (run.get("prompts", {}) if run is not None else get_pipeline_config().prompts).get(task, "")
    if instruction:
        data = {**data, "workflow_instruction": instruction}
    model = config["model"]
    gateway_mode = getattr(settings, "llm_mode", "metered") == "gateway_plan"
    accepted_providers = await _gateway_candidates(settings, model) if gateway_mode else set()
    input_tokens = _estimate_tokens({"system": system, "data": data})
    call_id, _, _ = _reserve_call(settings, model, task, input_tokens, provider=config["provider"],
                                 route_profile=config.get("route_profile"), route_revision=config.get("route_revision"))
    started = time.monotonic()
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ],
        "temperature": 0,
        "max_tokens": settings.llm_max_output_tokens,
        "response_format": {"type": "json_object"},
    }
    if schema and config.get("json_schema", True):
        payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "structured_response", "schema": schema}}
    elif schema:
        payload["messages"][1]["content"] = json.dumps({"input": data, "output_schema": schema}, ensure_ascii=False)
    if config.get("thinking") is not None:
        payload["thinking"] = {"type": "enabled" if config["thinking"] else "disabled"}
    if gateway_mode:
        # The existing channel does not declare structured_output; sending response_format would be rejected by gateway admission.
        # Adjust only the transport capability declaration; responses must pass the same JSON, evidence, and Pydantic validation.
        payload.pop("response_format", None)
        payload["messages"][0]["content"] += "\nOutput exactly one valid JSON object, with no tool calls or other text."
        if schema:
            payload["messages"][1]["content"] = json.dumps({"input": data, "output_schema": schema}, ensure_ascii=False)
    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key and not gateway_mode:
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(getattr(settings, "llm_timeout_seconds", 120.0), connect=10.0),
            proxy=None if gateway_mode else getattr(settings, "http_proxy", None), trust_env=False, follow_redirects=False) as client:
            response = await client.post(
                settings.llm_base_url.rstrip("/") + "/chat/completions", headers=headers, json=payload,
            )
        response.raise_for_status()
        actual_provider = getattr(response, "headers", {}).get("x-gateway-provider")
        actual_model = getattr(response, "headers", {}).get("x-gateway-model")
        if gateway_mode and (actual_provider not in accepted_providers or not actual_model):
            raise ValueError(f"Gateway response did not confirm the preflight channel and actual model: HTTP {response.status_code}, provider={actual_provider!r}, model={actual_model!r}; the result is not recorded as successful")
        parsed = _response_payload(response)
        input_tokens_actual = parsed["input_tokens"]
        output_tokens = parsed["output_tokens"]
        cost = None
        if isinstance(input_tokens_actual, int) and isinstance(output_tokens, int):
            cost = _estimated_cost(settings, input_tokens_actual, output_tokens)
        value = _json_from_text(parsed["content"])
        _finish_call(call_id, status="succeeded", input_tokens=input_tokens_actual,
                     output_tokens=output_tokens, elapsed=time.monotonic() - started, estimated_cost=cost,
                     provider=actual_provider, model=actual_model)
        return value
    except Exception as exc:
        # API timeouts, connection failures, and invalid responses retain unknown billing status; never fabricate zero cost.
        try:
            _finish_call(call_id, status="failed_unknown", input_tokens=input_tokens,
                         elapsed=time.monotonic() - started, estimated_cost=None, error=str(exc)[:2000])
        except Exception:
            pass
        raise


async def embed_text(text_value: str) -> tuple[list[float], str]:
    """Request embeddings and return the vectors and actual model name."""
    settings, config = _require_model("embedding")
    if getattr(settings, "llm_mode", "metered") == "gateway_plan":
        raise NotConfigured("The local gateway does not provide embeddings; no paid embedding endpoint was called")
    model = config["embedding_model"] or config["model"]
    if not settings.llm_api_key:
        raise NotConfigured("Missing SIGNALDESK_LLM_API_KEY")
    if not model:
        raise NotConfigured("No embedding model configured")
    input_tokens = _estimate_tokens(text_value)
    call_id, _, _ = _reserve_call(settings, model, "embedding", input_tokens, provider=config["provider"],
                                 route_profile=config.get("route_profile"), route_revision=config.get("route_revision"))
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0), follow_redirects=False) as client:
            response = await client.post(
                settings.llm_base_url.rstrip("/") + "/embeddings",
                headers={"Authorization": f"Bearer {settings.llm_api_key}", "Content-Type": "application/json"},
                json={"model": model, "input": text_value},
            )
        if len(response.content) > _MAX_RESPONSE_BYTES:
            raise ValueError("Embedding response exceeds the size limit")
        response.raise_for_status()
        payload = response.json()
        vector = ((payload.get("data") or [{}])[0]).get("embedding")
        if not isinstance(vector, list) or not vector or not all(isinstance(v, (int, float)) for v in vector):
            raise ValueError("Invalid embedding response format")
        usage = payload.get("usage") or {}
        actual_input = usage.get("prompt_tokens") or usage.get("total_tokens")
        known_usage = isinstance(actual_input, int)
        actual_input = actual_input or input_tokens
        _finish_call(call_id, status="succeeded", input_tokens=actual_input, output_tokens=0,
                     elapsed=time.monotonic() - started,
                     estimated_cost=_estimated_cost(settings, actual_input, 0) if known_usage else None)
        return [float(v) for v in vector], model
    except Exception as exc:
        try:
            _finish_call(call_id, status="failed_unknown", input_tokens=input_tokens,
                         elapsed=time.monotonic() - started, estimated_cost=None, error=str(exc)[:2000])
        except Exception:
            pass
        raise
