"""Configuration stays in the instance directory; routing and secret masking need no external services."""
import json

import pytest
from pydantic import ValidationError

from backend.contracts import NotConfigured
from backend.pipeline import config as runtime
from backend.settings import Settings


@pytest.fixture
def instance(tmp_path, monkeypatch):
    settings = Settings(_env_file=None, storage_dir=tmp_path, instance_dir=tmp_path / "instance",
        llm_mode="metered", llm_api_key="legacy-fixture-secret", llm_model="legacy-fixture",
        llm_daily_budget_usd=2, llm_input_per_million_usd=1, llm_output_per_million_usd=2)
    monkeypatch.setattr(runtime, "get_settings", lambda: settings)
    runtime.CURRENT_RUN.set(None)
    yield settings
    runtime.CURRENT_RUN.set(None)


def test_initialization_is_private_idempotent_and_public_view_hides_secrets(instance):
    assert runtime.initialize_instance_config()
    assert not runtime.initialize_instance_config()
    path = runtime.instance_path()
    assert path.stat().st_mode & 0o077 == 0
    cfg = runtime.get_pipeline_config()
    cfg.billing_consent = True
    runtime.save_pipeline_config(cfg, {"default": "private-fixture-key"}, cfg.revision)
    assert "private-fixture-key" not in json.dumps(runtime.public_config())
    assert runtime.public_config()["secrets"] == {"default": True}
    with pytest.raises(FileExistsError):
        runtime.save_pipeline_config(cfg, {}, cfg.revision)


def test_stage_routes_inherit_and_snapshot_does_not_change_in_flight(instance):
    runtime.initialize_instance_config()
    cfg = runtime.get_pipeline_config()
    cfg.billing_consent = True
    cfg.routes["production"] = runtime.ModelRoute(base_url="http://127.0.0.1:9902/v1", model="production-model",
        key_ref="production", input_price=1, output_price=2)
    runtime.save_pipeline_config(cfg, {"default": "information-key", "production": "production-key"}, cfg.revision)
    info, _ = runtime.resolve_route("research")
    produce, meta = runtime.resolve_route("content_plan")
    assert info.llm_api_key == "information-key"
    assert produce.llm_api_key == "production-key"
    assert produce.llm_base_url == "http://127.0.0.1:9902/v1"
    assert meta["route_profile"] == "production"
    snapshot = runtime.snapshot_run_spec()
    cfg = runtime.get_pipeline_config()
    cfg.routes["production"].model = "new-model"
    runtime.save_pipeline_config(cfg, {}, cfg.revision)
    token = runtime.CURRENT_RUN.set(snapshot)
    try:
        assert runtime.resolve_route("content_plan")[1]["model"] == "production-model"
    finally:
        runtime.CURRENT_RUN.reset(token)
    assert runtime.resolve_route("content_plan")[1]["model"] == "new-model"


def test_unknown_custom_price_is_not_inherited_and_billing_consent_is_required(instance):
    runtime.initialize_instance_config()
    cfg = runtime.get_pipeline_config()
    runtime.save_pipeline_config(cfg, {"default": "fixture-key"}, cfg.revision)
    with pytest.raises(NotConfigured, match="daily API budget"):
        runtime.resolve_route("research")
    cfg = runtime.get_pipeline_config()
    cfg.billing_consent = True
    cfg.routes["production"] = runtime.ModelRoute(base_url="https://other.example/v1", model="custom")
    runtime.save_pipeline_config(cfg, {}, cfg.revision)
    resolved, _ = runtime.resolve_route("content_plan")
    from backend.llm.client import _require_billing
    with pytest.raises(NotConfigured, match="prices"):
        _require_billing(resolved)
    with pytest.raises(NotConfigured, match="Embedding"):
        runtime.resolve_route("embedding")


def test_legacy_mapping_is_non_mutating_and_invalid_dependencies_are_rejected(instance):
    assert not runtime.instance_path().exists()
    cfg = runtime.get_pipeline_config()
    assert cfg.topic.id == "ai" and cfg.stages.notify
    settings, route = runtime.resolve_route("research")
    assert settings.llm_api_key == "legacy-fixture-secret" and route["route_profile"] == "legacy"
    assert not runtime.instance_path().exists()
    with pytest.raises(ValidationError, match="Install the video composition plugin first"):
        runtime.PipelineConfig(stages=runtime.StageOptions(video=True))
    with pytest.raises(ValidationError, match="HTTP\\(S\\) URLs"):
        runtime.ModelRoute(base_url="https://user:secret@example.test/v1")
