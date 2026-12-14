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
        "name": "Major AI events",
        "description": "Includes major AI model, capability, research, industry, or product events identified by the established editorial rules.",
        "categories": (
            {"id": "model_release", "name": "Model releases"},
            {"id": "major_capability", "name": "Major capabilities"},
            {"id": "research_breakthrough", "name": "Research breakthroughs"},
            {"id": "major_industry", "name": "Major industry developments"},
            {"id": "major_product", "name": "Major products"},
        ),
    },
    {
        "id": "keywords",
        "name": "Keyword topics",
        "description": "Filters topics by included and excluded terms without inferring significance or notification eligibility.",
        "categories": ({"id": "topic_match", "name": "Topic match"},),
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
        raise ValueError("Cannot read the topic preset file") from exc
    entries = payload.get("presets") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        raise ValueError("Topic presets must be provided as a presets array")
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Each topic preset must be an object")
        preset_id = str(entry.get("id") or "").strip()
        name = str(entry.get("name") or "").strip()
        description = str(entry.get("description") or "").strip()
        if not preset_id or preset_id in seen or not name or not description:
            raise ValueError("Topic presets require unique, nonempty IDs and nonempty names and descriptions")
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
