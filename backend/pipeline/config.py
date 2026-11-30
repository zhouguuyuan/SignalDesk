"""实例配置的唯一读取入口；服务端秘密和公开配置一次原子保存。"""
from __future__ import annotations

import json
import math
import os
import re
import tempfile
from pathlib import Path
from threading import RLock
from contextvars import ContextVar
from types import SimpleNamespace
from typing import Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.settings import ROOT, get_settings

_LOCK = RLock()
CURRENT_RUN: ContextVar[dict | None] = ContextVar("signaldesk_run_spec", default=None)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelRoute(StrictModel):
    provider: str = "openai_compatible"
    base_url: str | None = None
    model: str | None = None
    key_ref: str | None = None
    mode: Literal["metered", "gateway_plan"] | None = None
    input_price: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    output_price: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    json_schema: bool | None = None
    thinking: bool | None = None

    @field_validator("base_url")
    @classmethod
    def valid_url(cls, value):
        if value:
            parsed = urlsplit(value)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise ValueError("模型地址须为不含凭据/查询参数的 HTTP(S) 地址")
            return value.rstrip("/")
        return value

    @field_validator("key_ref")
    @classmethod
    def valid_ref(cls, value):
        if value and not re.fullmatch(r"[a-z0-9_-]{1,80}", value):
            raise ValueError("密钥引用只能含小写字母、数字、下划线和连字符")
        return value


# 2026-11-30 核对官方价格；用峰时、缓存未命中价格预留，不伪造缓存优惠。
# https://api-docs.deepseek.com/quick_start/pricing/
PRESETS = [
    {"id": "deepseek", "name": "DeepSeek Flash", "verified_at": "2026-11-30",
     "pricing_url": "https://api-docs.deepseek.com/quick_start/pricing/",
     "route": {"base_url": "https://api.deepseek.com", "model": "deepseek-flash", "mode": "metered",
               "input_price": .3, "output_price": 1.2, "json_schema": False, "thinking": False}},
    {"id": "custom", "name": "自定义 OpenAI-compatible", "verified_at": None,
     "route": {"base_url": "", "model": "", "mode": "metered", "json_schema": False}},
    {"id": "gateway", "name": "已有本机计划网关", "verified_at": None,
     "route": {"base_url": "http://127.0.0.1:8000/v1", "model": "", "mode": "gateway_plan", "json_schema": False}},
]


AI_MAJOR_CATEGORIES = (
    "model_release",
    "major_capability",
    "research_breakthrough",
    "major_industry",
    "major_product",
)


class TopicConfig(StrictModel):
    id: str = Field(default="ai", pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")
    name: str = Field(default="AI 科技", min_length=1, max_length=100)
    selection_strategy: Literal["ai_major", "keywords"] = "ai_major"
    include: list[str] = Field(default_factory=list, max_length=100)
    exclude: list[str] = Field(default_factory=list, max_length=100)
    categories: list[str] = Field(default_factory=list, max_length=100)
    query: str = Field(default="", max_length=1000)
    source_ids: list[str] | None = None
    tags: list[str] = Field(default_factory=list, max_length=100)
    minimum_importance: float = Field(default=80, ge=0, le=100, allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def infer_legacy_strategy(cls, value):
        if isinstance(value, dict) and "selection_strategy" not in value:
            # Only omitted legacy values use id compatibility. Explicit strategies
            # remain stable when a topic id is renamed.
            value = dict(value)
            value["selection_strategy"] = "ai_major" if value.get("id", "ai") == "ai" else "keywords"
        return value

    @field_validator("include", "exclude", "categories", "tags")
    @classmethod
    def valid_terms(cls, values):
        if any(not isinstance(v, str) or not v.strip() or len(v) > 100 for v in values):
            raise ValueError("主题词/类别/标签必须为 1–100 字符")
        return list(dict.fromkeys(v.strip() for v in values))

    @model_validator(mode="after")
    def valid_categories(self):
        if self.selection_strategy == "ai_major" and any(category not in AI_MAJOR_CATEGORIES for category in self.categories):
            raise ValueError("AI 重大事件类别不受支持")
        return self


class StageOptions(StrictModel):
    research: bool = True
    plan: bool = True
    narration: bool = False
    ppt: bool = True
    scripts: bool = True
    subtitles: bool = True
    preview: bool = True
    bundle: bool = True
    tts: bool = False
    video: bool = False
    notify: bool = True


class PipelineConfig(StrictModel):
    schema_version: Literal[1] = 1
    revision: int = Field(default=1, ge=1)
    default_route: ModelRoute = Field(default_factory=lambda: ModelRoute(**PRESETS[0]["route"], key_ref="default"))
    routes: dict[str, ModelRoute] = Field(default_factory=dict)
    daily_budget_usd: float = Field(default=1, gt=0, le=10000, allow_inf_nan=False)
    billing_consent: bool = False
    topic: TopicConfig = Field(default_factory=TopicConfig)
    stages: StageOptions = Field(default_factory=StageOptions)
    plugins: dict[str, str] = Field(default_factory=lambda: {"ppt": "builtin", "narration": "builtin", "tts": "none", "video": "ffmpeg"})
    installed_plugins: list[Literal["video-compose"]] = Field(default_factory=list)
    prompts: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def valid_dependencies(self):
        if self.stages.video and "video-compose" not in self.installed_plugins:
            raise ValueError("请先安装视频合成插件")
        if self.stages.preview and not self.stages.ppt:
            raise ValueError("PPT 预览需要启用 PPT 输出")
        if self.stages.video and (not self.stages.ppt or not self.stages.preview):
            raise ValueError("视频需要 PPT 页面与预览输出")
        if any(len(v) > 8000 for v in self.prompts.values()):
            raise ValueError("附加提示词不能超过 8000 字")
        return self


class RunSpec(StrictModel):
    revision: int = 1
    topic_id: str = "ai"
    stages: StageOptions = Field(default_factory=StageOptions)
    plugins: dict[str, str] = Field(default_factory=dict)
    prompts: dict[str, str] = Field(default_factory=dict)
    installed_plugins: list[str] = Field(default_factory=list)
    audio_media_id: str | None = None
    routing: dict = Field(default_factory=dict)


def instance_path(legacy_settings=None) -> Path:
    cfg = legacy_settings or get_settings()
    return (getattr(cfg, "instance_dir", None) or cfg.storage_dir / "instance") / "instance.json"


def _read_store(legacy_settings=None) -> dict | None:
    path = instance_path(legacy_settings)
    if not path.exists():
        return None
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError("实例配置须为仅所有者可读写的普通文件（0600）")
    if path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("实例配置超过大小限制")
    data = json.loads(path.read_text(encoding="utf-8"))
    PipelineConfig.model_validate(data["config"])
    return data


def _write_store(store: dict, *, exclusive: bool = False) -> None:
    path = instance_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(prefix=".instance-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(store, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        if exclusive:
            os.link(tmp, path)
        else:
            os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def initialize_instance_config() -> bool:
    with _LOCK:
        if instance_path().exists():
            _read_store()
            return False
        config = PipelineConfig(stages=StageOptions(notify=False))
        try:
            _write_store({"config": config.model_dump(), "secrets": {}}, exclusive=True)
        except FileExistsError:
            _read_store()
            return False
        return True


def _legacy_price(value) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) and num >= 0 else None


def get_pipeline_config(legacy_settings=None) -> PipelineConfig:
    with _LOCK:
        store = _read_store(legacy_settings)
        if store:
            return PipelineConfig.model_validate(store["config"])
    settings = legacy_settings or get_settings()
    # 旧部署只做读取映射，不创建实例文件或改变已有调度/计费模式。
    return PipelineConfig(default_route=ModelRoute(base_url=settings.llm_base_url, model=settings.llm_model,
        mode=settings.llm_mode, input_price=_legacy_price(settings.llm_input_per_million_usd),
        output_price=_legacy_price(settings.llm_output_per_million_usd), json_schema=True),
        daily_budget_usd=settings.llm_daily_budget_usd or 1,
        billing_consent=settings.llm_mode == "gateway_plan" or settings.llm_daily_budget_usd > 0)


def public_config() -> dict:
    with _LOCK:
        store = _read_store()
        config = get_pipeline_config()
        secrets = {name: bool(value) for name, value in (store or {}).get("secrets", {}).items()}
    return {"config": config.model_dump(), "secrets": secrets, "presets": PRESETS,
            "initialized": store is not None}


def save_pipeline_config(config: PipelineConfig, secrets: dict[str, str | None], expected_revision: int) -> PipelineConfig:
    with _LOCK:
        store = _read_store()
        current = get_pipeline_config()
        if current.revision != expected_revision:
            raise FileExistsError("配置已被其他管理员更新，请刷新后合并")
        stored_secrets = dict((store or {}).get("secrets", {}))
        for name, value in secrets.items():
            if not re.fullmatch(r"[a-z0-9_-]{1,80}", name) or (value is not None and len(value) > 8192):
                raise ValueError("密钥引用或长度无效")
            if value is None:
                stored_secrets.pop(name, None)
            elif value:
                stored_secrets[name] = value
        updated = config.model_copy(update={"revision": current.revision + 1})
        _write_store({"config": updated.model_dump(), "secrets": stored_secrets})
        return updated


def snapshot_run_spec() -> dict:
    cfg = get_pipeline_config()
    return RunSpec(revision=cfg.revision, topic_id=cfg.topic.id, stages=cfg.stages, plugins=cfg.plugins,
                   prompts=cfg.prompts, installed_plugins=cfg.installed_plugins,
                   routing={"default_route": cfg.default_route.model_dump(),
                            "routes": {k: v.model_dump() for k, v in cfg.routes.items()}} if instance_path().exists() else {}).model_dump()


def resolve_route(task: str, *, legacy_settings=None, enforce_billing: bool = True) -> tuple[SimpleNamespace, dict]:
    """选中路由后仍交给原 LLM 客户端预留预算和记录未知账单。"""
    settings = legacy_settings or get_settings()
    with _LOCK:
        store = _read_store(settings)
        config = PipelineConfig.model_validate(store["config"]) if store else get_pipeline_config(settings)
    values = settings.model_dump() if hasattr(settings, "model_dump") else vars(settings).copy()
    if store:
        if task == "embedding" and "embedding" not in config.routes:
            from backend.contracts import NotConfigured
            raise NotConfigured("Embedding 为可选能力，请单独配置 embedding 路由")
        run = CURRENT_RUN.get() or {}
        routing = run.get("routing") or {}
        if routing:
            config = config.model_copy(update={"default_route": ModelRoute.model_validate(routing["default_route"]),
                "routes": {k: ModelRoute.model_validate(v) for k, v in routing.get("routes", {}).items()}})
        group = "intelligence" if task in ("research", "scoring", "embedding") else "production"
        route = config.default_route.model_dump(exclude_none=True)
        name = "default"
        for scope in (group, task):
            if scope in config.routes:
                override = config.routes[scope].model_dump(exclude_none=True)
                if any(override.get(k) and override[k] != route.get(k) for k in ("base_url", "model")):
                    route["input_price"] = override.get("input_price")
                    route["output_price"] = override.get("output_price")
                route.update(override)
                name = scope
        values.update(llm_base_url=route.get("base_url", ""), llm_model=route.get("model", ""),
                      llm_mode=route.get("mode", "metered"), llm_daily_budget_usd=config.daily_budget_usd,
                      llm_input_per_million_usd=route.get("input_price"), llm_output_per_million_usd=route.get("output_price"),
                      llm_api_key=store.get("secrets", {}).get(route["key_ref"], "") if route.get("key_ref") else settings.llm_api_key)
        if enforce_billing and not config.billing_consent:
            from backend.contracts import NotConfigured
            raise NotConfigured("请先在流水线设置确认 API 日预算；尚未发送请求")
        details = {"provider": route.get("provider", "openai_compatible"), "model": route.get("model", ""),
                   "embedding_model": route.get("model", "") if task == "embedding" else "",
                   "json_schema": route.get("json_schema", False), "thinking": route.get("thinking"),
                   "route_profile": name, "route_revision": run.get("revision", config.revision)}
    else:
        try:
            data = yaml.safe_load((ROOT / "config/models.yaml").read_text()) or {}
        except (OSError, yaml.YAMLError):
            data = {}
        default, override = data.get("default") or {}, (data.get("tasks") or {}).get(task) or {}
        model = os.getenv(f"SIGNALDESK_{task.upper()}_MODEL") or override.get("model") or default.get("model") or settings.llm_model
        details = {"provider": override.get("provider") or default.get("provider") or "openai_compatible",
                   "model": model, "embedding_model": override.get("model") or default.get("embedding_model") or settings.embedding_model,
                   "json_schema": True, "route_profile": "legacy", "route_revision": 0}
    return SimpleNamespace(**values), details
