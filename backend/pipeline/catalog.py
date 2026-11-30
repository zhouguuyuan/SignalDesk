"""Safe, read-only catalog shared by the frontend and backend configuration flows."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from backend.collectors.registry import list_adapters
from backend.pipeline.config import TopicConfig
from backend.settings import ROOT


_STRATEGIES = (
    {
        "id": "ai_major",
        "name": "AI 重大事件",
        "description": "只收录已有编辑规则识别的 AI 模型、能力、研究、行业或产品重大事件。",
        "categories": (
            {"id": "model_release", "name": "模型发布"},
            {"id": "major_capability", "name": "重大能力"},
            {"id": "research_breakthrough", "name": "研究突破"},
            {"id": "major_industry", "name": "重大行业"},
            {"id": "major_product", "name": "重大产品"},
        ),
    },
    {
        "id": "keywords",
        "name": "关键词主题",
        "description": "按包含词与排除词筛选主题，不推断重大性或通知资格。",
        "categories": ({"id": "topic_match", "name": "主题匹配"},),
    },
)


def _preset_path() -> Path:
    return ROOT / "config" / "topic-presets.yaml"


def load_topic_presets(path: Path | None = None) -> list[dict[str, Any]]:
    """Load and validate repository presets; this is not runtime instance state."""
    path = path or _preset_path()
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError("主题预设文件无法读取") from exc
    entries = payload.get("presets") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        raise ValueError("主题预设必须是 presets 数组")
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("主题预设条目必须是对象")
        preset_id = str(entry.get("id") or "").strip()
        name = str(entry.get("name") or "").strip()
        description = str(entry.get("description") or "").strip()
        if not preset_id or preset_id in seen or not name or not description:
            raise ValueError("主题预设 id、名称和描述必须唯一且非空")
        topic = TopicConfig.model_validate(entry.get("topic"))
        seen.add(preset_id)
        result.append({
            "id": preset_id,
            "name": name,
            "description": description,
            "topic": topic.model_dump(mode="json"),
        })
    return result


def load_catalog(path: Path | None = None) -> dict[str, Any]:
    strategies = []
    for strategy in _STRATEGIES:
        strategies.append({
            "id": strategy["id"],
            "name": strategy["name"],
            "description": strategy["description"],
            "categories": list(strategy["categories"]),
        })
    adapters = [
        {
            "kind": spec.kind,
            "name": spec.name,
            "aliases": list(spec.aliases),
            "supports_query": spec.supports_query,
            "can_create": spec.can_create,
        }
        for spec in list_adapters()
    ]
    return {"strategies": strategies, "topic_presets": load_topic_presets(path), "adapters": adapters}
