"""Rewrite only narration; style instructions must not alter sources, facts, or other scene fields."""
import copy

from backend.contracts import ContentPlan, ResearchReport
from backend.content.planner import validate_plan_against_report
from backend.llm.client import complete_json


def validate_narration_change(previous: ContentPlan, updated: ContentPlan, report: ResearchReport) -> ContentPlan:
    expected = previous.model_dump(mode="json")
    actual = updated.model_dump(mode="json")
    for variant, data in expected["variants"].items():
        by_id = {scene["id"]: scene for scene in actual.get("variants", {}).get(variant, {}).get("scenes", [])}
        for scene in data["scenes"]:
            candidate = by_id.get(scene["id"])
            if candidate is not None:
                scene["narration"] = candidate.get("narration")
    if expected != actual:
        raise ValueError("Narration plugins may change only narration, not scenes, durations, or fact references")
    validate_plan_against_report(updated, report)
    return updated


async def rewrite_narration(plan: ContentPlan, report: ResearchReport, instruction: str,
                            variant: str | None = None, scene_id: str | None = None) -> ContentPlan:
    selected = {key: [s for s in value.scenes if scene_id is None or s.id == scene_id]
                for key, value in plan.variants.items() if variant is None or key == variant}
    if not any(selected.values()):
        raise ValueError("No narration scenes are available to rewrite")
    result = await complete_json("narration", "You are a narration editor. Rewrite the specified narration in English using only sources and confirmed facts; never add facts, numbers, or citations. Output JSON:{\"narrations\":{\"variant\":{\"scene_id\":\"narration text\"}}}.",
        {"instruction": instruction, "report": report.model_dump(mode="json"),
         "scenes": {key: [s.model_dump(mode="json") for s in scenes] for key, scenes in selected.items()}})
    narrations = result.get("narrations")
    if not isinstance(narrations, dict):
        raise ValueError("Narration result is missing narrations")
    updated = copy.deepcopy(plan)
    for key, scenes in selected.items():
        values = narrations.get(key, {})
        for scene in scenes:
            text = values.get(scene.id)
            if not isinstance(text, str) or not text.strip():
                raise ValueError("Narration result is missing nonempty text for a selected scene")
            next(s for s in updated.variants[key].scenes if s.id == scene.id).narration = text
    return validate_narration_change(plan, updated, report)
