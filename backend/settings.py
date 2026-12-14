import os
from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator, model_validator

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", extra="ignore", env_prefix="SIGNALDESK_", env_ignore_empty=True
    )
    database_url: str = "postgresql+psycopg://signaldesk:signaldesk@127.0.0.1:55432/signaldesk"
    storage_dir: Path = ROOT / "storage"
    instance_dir: Path | None = None
    public_url: str = "http://localhost:3100"
    api_url: str = "http://127.0.0.1:8188"
    secure_cookies: bool = False
    session_hours: int = 72
    shared_key_only: bool = False
    shared_key_username: str = "owner"
    registration_enabled: bool = False
    registration_key_hash: str = Field(default="", repr=False)
    job_lease_seconds: int = 120
    job_timeout_seconds: int = 900
    max_job_attempts: int = 3
    http_proxy: str | None = "http://127.0.0.1:7890"
    llm_mode: str = "gateway_plan"
    llm_base_url: str = "http://127.0.0.1:8000/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt6"
    llm_timeout_seconds: float = 120
    search_base_url: str = ""
    notification_channel: str = "ntfy"
    ntfy_allow_local_links: bool = False
    embedding_model: str = ""
    embedding_dimensions: int = 1024
    llm_daily_budget_usd: float = 0
    llm_input_per_million_usd: float | None = None
    llm_output_per_million_usd: float | None = None
    llm_max_output_tokens: int = 6000
    tavily_api_key: str = ""
    x_bearer_token: str = ""
    x_daily_requests: int = 0
    github_token: str = ""
    reddit_access_token: str = ""
    feishu_app_id: str = ""
    feishu_app_secret: str = ""
    feishu_chat_id: str = ""
    feishu_encrypt_key: str = ""
    feishu_verification_token: str = ""
    feishu_tenant_key: str = ""
    feishu_mode: str = "long_connection"
    ntfy_url: str = ""
    ntfy_public_url: str = ""
    ntfy_token: str = ""
    asr_base_url: str = ""
    asr_api_key: str = ""
    asr_model: str = ""

    @model_validator(mode="after")
    def valid_auth_modes(self):
        if self.registration_enabled and self.shared_key_only:
            raise ValueError("registration_enabled and shared_key_only cannot both be enabled")
        return self

    @field_validator("llm_mode")
    @classmethod
    def valid_llm_mode(cls, value):
        if value not in ("gateway_plan", "metered"):
            raise ValueError("llm_mode supports only gateway_plan or metered")
        return value

    @field_validator("notification_channel")
    @classmethod
    def valid_notification_channel(cls, value):
        if value not in ("ntfy", "feishu"):
            raise ValueError("notification_channel supports only ntfy or feishu")
        return value

    @field_validator("ntfy_public_url")
    @classmethod
    def private_notification_site(cls, value):
        if not value:
            return ""
        from urllib.parse import urlsplit
        url = urlsplit(value)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.query or url.fragment):
            raise ValueError("ntfy_public_url must be an HTTPS web URL without credentials or query parameters")
        return value.rstrip("/")

    @field_validator("http_proxy", mode="before")
    @classmethod
    def direct_proxy(cls, value):
        return None if value == "direct" else value


@lru_cache
def get_settings() -> Settings:
    return Settings(_env_file=os.getenv("SIGNALDESK_ENV_FILE", str(ROOT / ".env")))
