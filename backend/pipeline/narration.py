"""只重写口播，不让风格指令改变来源、事实和其他分镜字段。"""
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
        raise ValueError("口播插件只能修改 narration，不能改变分镜、时长或事实引用")
    validate_plan_against_report(updated, report)
    return updated


async def rewrite_narration(plan: ContentPlan, report: ResearchReport, instruction: str,
                            variant: str | None = None, scene_id: str | None = None) -> ContentPlan:
    selected = {key: [s for s in value.scenes if scene_id is None or s.id == scene_id]
                for key, value in plan.variants.items() if variant is None or key == variant}
    if not any(selected.values()):
        raise ValueError("没有可重写的口播分镜")
    result = await complete_json("narration", "你是口播编辑。只按来源和已确认事实重写指定口播；不能新增事实、数字或引用。输出 JSON：{\"narrations\":{\"变体\":{\"分镜id\":\"口播文本\"}}}。",
        {"instruction": instruction, "report": report.model_dump(mode="json"),
         "scenes": {key: [s.model_dump(mode="json") for s in scenes] for key, scenes in selected.items()}})
    narrations = result.get("narrations")
    if not isinstance(narrations, dict):
        raise ValueError("口播结果缺少 narrations")
    updated = copy.deepcopy(plan)
    for key, scenes in selected.items():
        values = narrations.get(key, {})
        for scene in scenes:
            text = values.get(scene.id)
            if not isinstance(text, str) or not text.strip():
                raise ValueError("口播结果缺少所选分镜的非空文本")
            next(s for s in updated.variants[key].scenes if s.id == scene.id).narration = text
    return validate_narration_change(plan, updated, report)
