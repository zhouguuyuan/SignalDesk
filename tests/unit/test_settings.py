"""Settings uses runtime task models and cost prerequisites without exposing secret values."""

from contextlib import contextmanager
from types import SimpleNamespace

from backend.api import main


def test_provider_status_uses_task_models_and_billing(tmp_path, monkeypatch):
    from backend.llm import client

    cfg = SimpleNamespace(
        storage_dir=tmp_path,
        instance_dir=tmp_path / "instance",
        llm_mode="metered",
        llm_api_key="fixture-secret-not-real",
        llm_model="",
        embedding_model="",
        llm_base_url="https://example.org/v1",
        llm_daily_budget_usd=1,
        llm_input_per_million_usd=1,
        llm_output_per_million_usd=1,
        tavily_api_key="",
        feishu_app_id="",
        feishu_app_secret="",
        feishu_chat_id="",
        x_bearer_token="",
        x_daily_requests=0,
        asr_base_url="",
        asr_api_key="",
        asr_model="",
    )
    monkeypatch.setattr(main, "get_settings", lambda: cfg)
    monkeypatch.setattr(
        client, "_model_config", lambda task: {"model": "task-" + task, "embedding_model": "task-embedding"}
    )

    @contextmanager
    def database():
        yield SimpleNamespace(scalar=lambda query: 0)

    monkeypatch.setattr(main, "db_session", database)
    result = main.settings(user=SimpleNamespace(role="admin"))
    assert result["providers"]["llm"]["configured"] is True
    assert result["providers"]["llm"]["tasks"]["research"] == "task-research"
    assert result["providers"]["embedding"]["model"] == "task-embedding"
    assert "fixture-secret" not in str(result)
    cfg.llm_daily_budget_usd = 0
    assert main.settings(user=SimpleNamespace(role="admin"))["providers"]["embedding"]["configured"] is False
    cfg.llm_daily_budget_usd = 1
    cfg.llm_input_per_million_usd = float("nan")
    assert main.settings(user=SimpleNamespace(role="admin"))["providers"]["llm"]["configured"] is False
    cfg.ntfy_public_url = "https://notify.example.org/signaldesk"
    cfg.ntfy_token = "fixture-publisher-token-not-for-browser"
    result = main.settings(user=SimpleNamespace(role="admin"))
    assert result["providers"]["ntfy"]["web_url"] == cfg.ntfy_public_url
    assert cfg.ntfy_token not in str(result)


def test_notification_site_requires_https_without_embedded_secrets():
    import pytest
    from backend.settings import Settings

    assert Settings.private_notification_site("") == ""
    assert Settings.private_notification_site("https://example.org/") == "https://example.org"
    for value in ("http://example.org", "https://user:secret@example.org", "https://example.org/?token=secret", "javascript:alert(1)"):
        with pytest.raises(ValueError):
            Settings.private_notification_site(value)
